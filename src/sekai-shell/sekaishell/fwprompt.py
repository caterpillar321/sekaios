"""방화벽 "허용할까요?" — 윈도우처럼, 앱이 밖에서 들어오는 연결을 처음 기다리면 묻는다.

작업 표시줄(sekai-panel)이 몇 초마다 연결을 기다리는 내 앱(ss)을 보고, 지금 네트워크의 존에서 아직 열리지 않은
포트로 기다리는 앱이 있으면 윈도우의 "보안 경고" 같은 창을 띄운다 — 개인·공용 네트워크 확인란, [액세스 허용] [취소].
허용은 sekai-firewall app add (관리자 인증), 허용 안 함은 실행 파일 경로로 기억해 다시 묻지 않는다
(~/.local/state/sekai/firewall-decisions.json). 방화벽이 꺼져 있으면 묻지 않는다.
"""
import json
import os
import threading

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import dbg  # noqa: E402
from . import firewall  # noqa: E402

STATE = os.path.expanduser("~/.local/state/sekai/firewall-decisions.json")
EVERY = 4                       # 초 — 이때는 /proc/net 만 본다 (firewall.listen_signature)
FULL_EVERY = 15                 # 이만큼에 한 번은 기다리는 포트가 그대로여도 다 살핀다 (방화벽 설정·네트워크가 바뀐 경우)


def _publisher(exe):
    """보안 경고 창의 "게시자" — 데비안 꾸러미(dpkg -S)나 플랫팩 앱 id. 모르면 None"""
    import subprocess
    if not exe:
        return None
    if "/flatpak/" in exe or exe.startswith("/app/"):
        parts = exe.split("/app/", 1)[-1].split("/")
        return f"플랫팩 {parts[0]}" if parts and "." in parts[0] else "플랫팩 앱"
    try:
        out = subprocess.run(["dpkg-query", "-S", os.path.realpath(exe)], capture_output=True, text=True,
                             timeout=3).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    if not out:
        return None
    pkg = out.split(":", 1)[0]
    try:
        m = subprocess.run(["dpkg-query", "-W", "-f=${Maintainer}", pkg], capture_output=True, text=True,
                           timeout=3).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        m = ""
    # 윈도우의 "게시자" 처럼 — 데비안 관리자 개인 이름 대신 배포처로 (데비안 메일이면 Debian, 우리 것은 SekaiOS)
    low = m.lower()
    if "sekaios" in low or "sekai@" in low:
        who = "SekaiOS"
    elif "debian.org" in low or "lists.alioth" in low or "debian" in low:
        who = "Debian"
    else:
        who = m.split("<", 1)[0].strip()
    return f"{who} (꾸러미 {pkg})" if who else f"꾸러미 {pkg}"


class FirewallPrompt:
    def __init__(self):
        self.asked = set()          # 묻는 중이거나, 고르지 않고 창을 닫은 exe — 이번 세션엔 다시 띄우지 않게 (포트가 바뀌어도).
        #   허용한 앱은 넣어 두지 않는다 — 나중에 허용을 지워(설정 › 방화벽) 포트가 다시 막히면 다시 묻는다
        self.busy = False
        self.dialog = None
        self.decisions = self._load()
        GLib.timeout_add_seconds(EVERY, self._tick)

    def _load(self):
        try:
            with open(STATE, encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def _save(self):
        try:
            os.makedirs(os.path.dirname(STATE), exist_ok=True)
            with open(STATE + ".tmp", "w", encoding="utf-8") as f:
                json.dump(self.decisions, f, ensure_ascii=False, indent=1)
            os.replace(STATE + ".tmp", STATE)
        except OSError as e:
            dbg("[방화벽] 결정 저장 실패", e)

    # ── 살피기 (작업 스레드 — ss·D-Bus 는 수십 ms) ──
    def _tick(self):
        if not self.busy and self.dialog is None:
            self.busy = True
            threading.Thread(target=self._scan, daemon=True).start()
        return True

    def _scan(self):
        found = None
        try:
            # 다른 곳(설정 앱·시험)이 결정 파일을 바꿨으면 다시 읽는다
            try:
                mt = os.path.getmtime(STATE)
            except OSError:
                mt = None
            changed = mt != getattr(self, "_mtime", None)
            if changed:
                if hasattr(self, "_mtime"):
                    self.asked.clear()                     # 결정을 지우거나 바꿨다 — 이번 세션에 물은 것도 다시
                self._mtime = mt
                self.decisions = self._load()
            # 기다리는 포트가 그대로면 건너뛴다 — 예전엔 4초마다 systemctl·ss(때로 앱 목록 전부·nmcli)를 띄웠다
            sig = firewall.listen_signature()
            self._n = getattr(self, "_n", 0) + 1
            if not changed and sig == getattr(self, "_sig", None) and self._n % FULL_EVERY:
                GLib.idle_add(self._found, None)
                return
            self._sig = sig
            if firewall.running():
                listening = firewall.listening_apps()
                # 허용한 앱이 나중에 새 포트로도 기다리면 그 포트만 더할지 묻는다 — 허용할 때 열려 있던 포트만 서비스에
                #   들어가서, 뒤늦게 연 포트(Maya 의 18801)는 허용한 줄 알았는데 막혀 있었다 (2026-10-25).
                #   예전처럼 "허용할까요?"를 처음부터 다시 묻지는 않는다. 거부한 앱은 묻지 않는다
                for a in listening:
                    if self.decisions.get(a["exe"]) != "allow":
                        continue
                    svc = firewall.app_service(a["id"])
                    new = [p for p in a["ports"] if svc and p not in svc[0]]
                    if new and (a["exe"], tuple(new)) not in self.asked:
                        found = dict(a, more=new, have=sorted(svc[0]), where=svc[1])
                        break
                apps = [a for a in listening if a["exe"] not in self.decisions and a["exe"] not in self.asked]
                if apps and not found:
                    zones = firewall.active_zones()
                    opened = set().union(*(firewall.zone_ports(z) for z in zones))
                    for a in apps:
                        closed = [p for p in a["ports"] if p not in opened]
                        if closed:
                            found = dict(a, closed=closed, zones=sorted(zones),
                                         publics=firewall.public_connections() if "public" in zones else [])
                            break
            if found:
                found["publisher"] = _publisher(found["exe"])
        except Exception as e:
            dbg("[방화벽] 살피기 실패", e)
        GLib.idle_add(self._found, found)

    def _found(self, a):
        self.busy = False
        if a and a.get("more"):
            self.asked.add((a["exe"], tuple(a["more"])))
            self._ask_more(a)
        elif a:
            self.asked.add(a["exe"])
            self._ask(a)
        return False

    # ── 창 (윈도우의 "Windows 보안 경고" 처럼) ──
    #   머리 띠(방패 + 큰 제목) · 설명 · 이름/게시자/경로 표 · 어떤 네트워크에서 허용할지 확인란 · 위험 설명 · [액세스 허용] [취소]
    def _window(self):
        d = Gtk.Window(title="SekaiOS 보안 경고")
        d.set_keep_above(True)
        d.set_resizable(False)
        d.set_default_size(560, -1)
        d.set_icon_name("security-medium")
        d.get_style_context().add_class("sekai-fwprompt")
        self.dialog = d
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        d.add(outer)
        return d, outer

    @staticmethod
    def _css():
        if getattr(FirewallPrompt, "_css_done", False):
            return
        FirewallPrompt._css_done = True
        css = b"""
        .sekai-fwprompt .fw-head { padding: 18px 22px 16px 22px; border-bottom: 1px solid alpha(currentColor, 0.10);
                                   background-color: alpha(#e8a33d, 0.10); }
        .sekai-fwprompt .fw-title { font-size: 15pt; font-weight: 600; }
        .sekai-fwprompt .fw-body { padding: 16px 22px 6px 22px; }
        .sekai-fwprompt .fw-key { opacity: 0.70; }
        .sekai-fwprompt .fw-val { font-weight: 600; }
        .sekai-fwprompt .fw-path { font-family: monospace; font-size: 9pt; opacity: 0.85; }
        .sekai-fwprompt .fw-check-sub { font-size: 9pt; opacity: 0.70; }
        .sekai-fwprompt .fw-foot { padding: 12px 22px 16px 22px; border-top: 1px solid alpha(currentColor, 0.08);
                                   background-color: alpha(currentColor, 0.03); }
        .sekai-fwprompt .fw-foot button { min-width: 108px; padding: 5px 14px; }
        """
        prov = Gtk.CssProvider()
        prov.load_from_data(css)
        from gi.repository import Gdk
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def _head(self, outer, text):
        head = Gtk.Box(spacing=14)
        head.get_style_context().add_class("fw-head")
        icon = Gtk.Image.new_from_icon_name("security-medium", Gtk.IconSize.DIALOG)
        icon.set_pixel_size(44)
        icon.set_valign(Gtk.Align.CENTER)
        head.pack_start(icon, False, False, 0)
        title = Gtk.Label(label=text, xalign=0)
        title.set_line_wrap(True)
        title.set_max_width_chars(44)
        title.get_style_context().add_class("fw-title")
        head.pack_start(title, True, True, 0)
        outer.pack_start(head, False, False, 0)

    @staticmethod
    def _label(text, cls=None, wrap=True, chars=62):
        lb = Gtk.Label(label=text, xalign=0)
        lb.set_line_wrap(wrap)
        lb.set_max_width_chars(chars)
        if cls:
            lb.get_style_context().add_class(cls)
        return lb

    def _info_grid(self, a):
        g = Gtk.Grid(column_spacing=16, row_spacing=6)
        rows = [("이름", a["name"], "fw-val"), ("게시자", a.get("publisher") or "알 수 없음", None),
                ("경로", a["exe"], "fw-path")]
        for i, (k, v, cls) in enumerate(rows):
            g.attach(self._label(k, "fw-key", wrap=False), 0, i, 1, 1)
            val = self._label(v, cls, chars=52)
            val.set_selectable(True)
            val.set_can_focus(False)               # 선택 가능한 글이 첫 초점을 가져가 글이 선택돼 보이지 않게
            g.attach(val, 1, i, 1, 1)
        return g

    def _risk(self):
        ex = Gtk.Expander(label="앱이 방화벽을 통과하도록 허용하면 어떤 위험이 있나요?")
        ex.add(self._label(
            "허용하면 다른 기기가 네트워크를 통해 이 앱에 연결할 수 있습니다. 믿을 수 있는 앱이고 집·회사처럼 아는 "
            "네트워크에서만 허용하는 것이 안전합니다. 카페·공항 같은 공용 네트워크에서 허용하면 같은 네트워크의 모르는 "
            "기기도 이 앱에 닿을 수 있습니다. 허용한 앱은 설정 › 방화벽에서 언제든지 바꾸거나 지울 수 있습니다.",
            "fw-check-sub"))
        return ex

    def _foot(self, outer, ok_label, on_ok, on_cancel, shield=True):
        foot = Gtk.Box(spacing=8)
        foot.get_style_context().add_class("fw-foot")
        foot.set_halign(Gtk.Align.FILL)
        spacer = Gtk.Box()
        foot.pack_start(spacer, True, True, 0)
        b_ok = Gtk.Button()
        inner = Gtk.Box(spacing=6)
        if shield:                                 # 관리자 인증이 필요하다는 방패 (윈도우의 UAC 방패처럼)
            inner.pack_start(Gtk.Image.new_from_icon_name("security-high-symbolic", Gtk.IconSize.BUTTON), False, False, 0)
        inner.pack_start(Gtk.Label(label=ok_label), False, False, 0)
        inner.set_halign(Gtk.Align.CENTER)
        b_ok.add(inner)
        b_ok.get_style_context().add_class("suggested-action")
        b_no = Gtk.Button(label="취소")
        foot.pack_start(b_ok, False, False, 0)
        foot.pack_start(b_no, False, False, 0)
        outer.pack_end(foot, False, False, 0)
        b_ok.connect("clicked", lambda *_: on_ok())
        b_no.connect("clicked", lambda *_: on_cancel())
        return b_ok

    def _ask_more(self, a):
        """허용한 앱이 새 포트로도 기다린다 — 그 포트도 열지"""
        self._css()
        d, outer = self._window()
        self._head(outer, "방화벽이 허용한 앱의 새 포트를 차단했습니다")
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        body.get_style_context().add_class("fw-body")
        where = "모든 네트워크" if a["where"] == "all" else "개인 네트워크"
        body.pack_start(self._label(
            f"{a['name']}은(는) {where}에서 허용되어 있지만, 새로 연 포트({', '.join(a['more'])})는 아직 막혀 있습니다."),
            False, False, 0)
        body.pack_start(self._info_grid(a), False, False, 0)
        body.pack_start(self._label("이 포트도 같은 네트워크에서 열까요?"), False, False, 0)
        body.pack_start(self._risk(), False, False, 0)
        outer.pack_start(body, False, False, 0)
        ports = sorted(set(a["have"]) | set(a["ports"]))[:16]
        b_ok = self._foot(outer, "이 포트도 허용",
                          lambda: (self._close(), self._helper(["app", "add", a["id"], a["name"], a["where"], *ports],
                                                               lambda: None)),
                          self._close)
        d.connect("delete-event", lambda *_: (self._close(), False)[1])
        b_ok.grab_focus()
        d.show_all()

    # ── 묻기 ──
    def _ask(self, a):
        self._css()
        d, outer = self._window()
        self._head(outer, "방화벽이 이 앱의 일부 기능을 차단했습니다")
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        body.get_style_context().add_class("fw-body")
        where = "공용 네트워크" if "public" in a["zones"] else "개인 네트워크"
        body.pack_start(self._label(
            f"방화벽이 {where}에서 {a['name']}의 일부 기능을 차단했습니다. "
            f"이 앱은 다른 기기에서 들어오는 연결을 기다리고 있습니다 (포트 {', '.join(a['closed'])})."), False, False, 0)
        body.pack_start(self._info_grid(a), False, False, 0)

        body.pack_start(self._label(f"{a['name']}이(가) 다음 네트워크에서 통신하도록 허용:", "fw-val"), False, False, 0)
        checks = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        checks.set_margin_start(6)

        def check(title, sub):
            c = Gtk.CheckButton()
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            box.pack_start(self._label(title, chars=58), False, False, 0)
            if sub:
                box.pack_start(self._label(sub, "fw-check-sub", chars=58), False, False, 0)
            c.add(box)
            checks.pack_start(c, False, False, 0)
            return c
        c_home = check("개인 네트워크 (예: 집 또는 회사 네트워크)", None)
        c_pub = check("공용 네트워크 (예: 공항, 카페 등의 네트워크)",
                      "이런 네트워크는 보안이 약하거나 없는 경우가 많아 권장하지 않습니다.")
        c_home.set_active(True)
        pub = a.get("publics") or []
        c_make = None
        if pub:
            # 공용 네트워크에서 "개인에서 허용"만 고르면 지금 연결에선 여전히 막힌다 — 그걸 모르고 허용한 줄 알았다 (2026-10-25)
            names = ", ".join(n for _u, n in pub)
            c_make = check(f"지금 연결({names})을 개인 네트워크로 바꾸기",
                           "지금 연결은 공용 네트워크라 ‘개인 네트워크’만 허용하면 이 연결에서는 계속 막힙니다. "
                           "집·회사처럼 믿을 수 있는 네트워크일 때만 고르세요.")
        body.pack_start(checks, False, False, 0)
        body.pack_start(self._risk(), False, False, 0)
        outer.pack_start(body, False, False, 0)

        def ok():
            home, public = c_home.get_active(), c_pub.get_active()
            make = [u for u, _n in pub] if (c_make is not None and c_make.get_active()) else []
            if public:
                self._allow(a, "all", make_private=make)
            elif home:
                self._allow(a, "home", make_private=make)
            else:
                self._deny(a)                      # 둘 다 끄고 허용 = 막아 두기 (윈도우와 같게)
        b_ok = self._foot(outer, "액세스 허용", ok, lambda: self._deny(a))

        def sync(*_):
            any_on = c_home.get_active() or c_pub.get_active()
            # 둘 다 끄면 관리자 인증 없이 막아 두기만 한다 — 단추 글도 그에 맞게
            lbl = [w for w in b_ok.get_child().get_children() if isinstance(w, Gtk.Label)][0]
            lbl.set_text("액세스 허용" if any_on else "차단 유지")
            if c_make is not None:
                c_make.set_sensitive(c_home.get_active() and not c_pub.get_active())
        c_home.connect("toggled", sync)
        c_pub.connect("toggled", sync)
        sync()
        d.connect("delete-event", lambda *_: (self._close(), False)[1])
        b_ok.grab_focus()                 # 띄우기 전에 — 초점이 정해져 있지 않으면 GTK 가 첫 위젯(선택 가능한 글)에 준다
        d.show_all()

    def _close(self):
        if self.dialog is not None:
            self.dialog.destroy()
        self.dialog = None

    def _deny(self, a):
        self.decisions[a["exe"]] = "deny"
        self._save()
        self._close()

    def _allow(self, a, where, make_private=()):
        self._close()

        def done():
            self.decisions[a["exe"]] = "allow"
            self._save()
            self.asked.discard(a["exe"])
            for u in make_private:                # 관리자 인증은 방금 받아 둔 것(auth_admin_keep)으로 이어진다
                self._helper(["profile", u, "home"], lambda: None)
        self._helper(["app", "add", a["id"], a["name"], where, *a["ports"]], done)

    def _helper(self, args, on_ok):
        from gi.repository import Gio
        cmd = ["pkexec", firewall.HELPER, *args]
        try:
            proc = Gio.Subprocess.new(cmd, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE)
        except GLib.Error as e:
            dbg("[방화벽] 도우미를 띄우지 못함", e.message)
            return

        def fin(p, res):
            try:
                _ok, out, _err = p.communicate_utf8_finish(res)
            except GLib.Error:
                out = ""
            if p.get_successful():
                on_ok()
            else:
                dbg("[방화벽] 도우미 실패 (인증 취소?)", args[0], (out or "").strip()[-200:])
        proc.communicate_utf8_async(None, None, fin)
