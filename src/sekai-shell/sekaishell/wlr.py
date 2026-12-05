"""창 관리자 호환 층 — Hyprland IPC 를 쓰는 셸 코드가 labwc(SekaiOS 포크) 등 wlroots 합성기에서도 돌게.

sekai-panel 의 Hypr 클래스·wm.X11Hypr 와 같은 모양(query / dispatch / subscribe).
  · sekai_shell_v1 (SekaiOS labwc 포크의 규약, protocols/sekai-shell-unstable-v1.xml) 이 있으면 그것으로 창을 본다:
    목록·제목·앱 ID·부모·상태·위치와 크기(장식 포함)·데스크톱, 배치·데스크톱 이동·항상 위, 끌기·창 메뉴 알림
  · 없으면 표준 wlr-foreign-toplevel-management 로 (목록·활성화·최소화·최대화·닫기만)
  · 데스크톱(지금 데스크톱·전환) = 표준 ext-workspace-v1
  · 모니터 = GDK
돌려주는 값은 hyprctl -j 의 JSON 과 같은 모양의 사전이다.
  · 주소(address)  = 창 번호를 "0x…" 로
  · 최소화된 창     = workspace {"id": -99, "name": "special:min"} (Hyprland 쪽 약속과 같게)
  · at / size      = 장식(제목줄·테두리)을 포함한 창 전체 — 셸은 제목줄 높이를 0 으로 보고 이 상자로 스냅한다
"""
import hashlib
import os
import shutil
import struct
import subprocess
import sys

import gi
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib  # noqa: E402

# labwc 세션에서만 쓰는 선택 기능 — python3-pywayland (+ python3-cffi-backend) 가 있어야 한다
try:
    from pywayland.client import Display  # noqa: E402
    from pywayland.protocol.wayland import WlSeat  # noqa: E402
except ImportError as e:                       # Hyprland(WorldLink) 세션은 이 모듈을 안 부른다
    raise RuntimeError(f"pywayland 가 없어 labwc 통신 층을 못 씁니다: {e}") from e

MIN_WS = {"id": -99, "name": "special:min"}
_HERE = os.path.dirname(os.path.abspath(__file__))
_PROTOS = ["wlr-foreign-toplevel-management-unstable-v1.xml", "sekai-shell-unstable-v1.xml", "ext-workspace-v1.xml"]

# wlr: zwlr_foreign_toplevel_handle_v1.state
W_MAXIMIZED, W_MINIMIZED, W_ACTIVATED, W_FULLSCREEN = 0, 1, 2, 3
# sekai_window_v1.state (비트)
S_MAXIMIZED, S_MINIMIZED, S_ACTIVATED, S_FULLSCREEN, S_ONTOP, S_STICKY, S_TILED = 1, 2, 4, 8, 16, 32, 64


def _modules():
    """규약 XML 로 파이썬 바인딩을 만들어 둔다 (XML 이 바뀌면 다시) — ~/.cache/sekai/pywl/<해시>/sekaipywl
    생성된 코드는 다른 규약의 인터페이스를 "from ..<규약> import" 로 가져와서, 기본 규약은 wayland 라는 이름으로 둔다"""
    h = hashlib.sha1()
    for x in _PROTOS:
        with open(os.path.join(_HERE, "protocols", x), "rb") as f:
            h.update(f.read())
    out = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "sekai", "pywl",
                       h.hexdigest()[:12])
    pkg = os.path.join(out, "sekaipywl")
    if not os.path.isfile(os.path.join(pkg, ".done")):
        import shutil
        import tempfile
        try:
            from pywayland.scanner import Protocol
        except ImportError as e:
            raise RuntimeError(f"pywayland 바인딩 생성기가 없습니다: {e}") from e
        os.makedirs(out, exist_ok=True)
        tmp = tempfile.mkdtemp(dir=out)               # 여러 프로세스가 동시에 만들어도 반쪽짜리가 안 보이게
        try:
            os.makedirs(os.path.join(tmp, "wayland"))
            open(os.path.join(tmp, "__init__.py"), "w").close()
            with open(os.path.join(tmp, "wayland", "__init__.py"), "w") as f:
                f.write("from pywayland.protocol.wayland import *  # noqa: F401,F403\n")
            protos = []
            for x in _PROTOS:
                src = os.path.join(_HERE, "protocols", x)
                if x == "ext-workspace-v1.xml":
                    # 데스크톱 ↔ 그룹이 서로를 가리켜 생성된 파이썬이 순환 import 가 된다 — 셸이 안 쓰는
                    #   assign 요청(데스크톱을 다른 그룹에 붙이기)만 빼서 끊는다
                    import re
                    with open(src) as f:
                        text = re.sub(r'<request name="assign">.*?</request>', "", f.read(), flags=re.S)
                    src = os.path.join(tmp, "ext-workspace-v1.xml")
                    with open(src, "w") as f:
                        f.write(text)
                protos.append(Protocol.parse_file(src))
            names = {"wl_seat": "wayland", "wl_output": "wayland", "wl_surface": "wayland"}
            for p in protos:
                names.update({i.name: p.name for i in p.interface})
            for p in protos:
                p.output(tmp, names)
            open(os.path.join(tmp, ".done"), "w").close()
            shutil.rmtree(pkg, ignore_errors=True)
            os.rename(tmp, pkg)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    if out not in sys.path:
        sys.path.insert(0, out)
    try:                                       # 위에서 만든 바인딩 (~/.cache/sekai/pywl)
        from sekaipywl.wlr_foreign_toplevel_management_unstable_v1 import ZwlrForeignToplevelManagerV1
        from sekaipywl.sekai_shell_unstable_v1 import SekaiShellV1
        from sekaipywl.ext_workspace_v1 import ExtWorkspaceManagerV1
    except ImportError as e:
        raise RuntimeError(f"웨이랜드 규약 바인딩을 못 불러옴 ({out}): {e}") from e
    return ZwlrForeignToplevelManagerV1, SekaiShellV1, ExtWorkspaceManagerV1


def _states(raw):
    if isinstance(raw, (bytes, bytearray)):
        return set(struct.unpack(f"={len(raw) // 4}I", raw))
    return set(raw or [])


class WlrHypr:
    def __init__(self):
        WlrMgr, SekaiMgr, WsMgr = _modules()
        self.wins = {}             # 번호 → 창 사전 (아래 _blank)
        self.order = []            # 초점 받은 순서 (앞이 최근)
        self._next = 1
        self._on_event = None
        self.wlr = self.sekai = self.wsm = self.seat = None
        self.ws = []               # [{"h", "name", "active", "id"}] — 합성기가 알린 순서 (= labwc 의 데스크톱 순서)
        self.drag_win = None
        self.d = Display()
        self.d.connect()
        reg = self.d.get_registry()
        found = {}

        def on_global(r, name, iface, ver):
            found[iface] = (name, ver)
        reg.dispatcher["global"] = on_global
        self._reg = reg
        self.d.roundtrip()
        if "wl_seat" in found:
            self.seat = reg.bind(found["wl_seat"][0], WlSeat, min(found["wl_seat"][1], 7))
        if "sekai_shell_v1" in found:
            self.sekai = reg.bind(found["sekai_shell_v1"][0], SekaiMgr, 1)
            self.sekai.dispatcher["window"] = self._s_new
            self.sekai.dispatcher["drag_begin"] = self._s_drag_begin
            self.sekai.dispatcher["drag_motion"] = lambda _m, x, y: self._emit("sekaidrag", f"move,{x},{y}")
            self.sekai.dispatcher["drag_end"] = self._s_drag_end
            self.sekai.dispatcher["window_menu"] = self._s_menu
        elif "zwlr_foreign_toplevel_manager_v1" in found:
            n, v = found["zwlr_foreign_toplevel_manager_v1"]
            self.wlr = reg.bind(n, WlrMgr, min(v, 3))
            self.wlr.dispatcher["toplevel"] = self._w_new
        else:
            raise RuntimeError("합성기가 창 목록 규약(sekai_shell_v1 · wlr-foreign-toplevel)을 안 줍니다")
        if "ext_workspace_manager_v1" in found:
            self.wsm = reg.bind(found["ext_workspace_manager_v1"][0], WsMgr, 1)
            self.wsm.dispatcher["workspace"] = self._ws_new
        self.d.roundtrip()
        self.d.roundtrip()
        GLib.io_add_watch(self.d.get_fd(), GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self._io)

    # ── 웨이랜드 ──
    def _io(self, _fd, cond):
        if cond & (GLib.IO_HUP | GLib.IO_ERR):
            return False
        try:
            self.d.dispatch(block=True)
            self.d.flush()
        except Exception:
            return False
        return True

    def _emit(self, name, arg=""):
        if self._on_event:
            GLib.idle_add(lambda: (self._on_event(name, arg), False)[1])

    def _touch(self, n):
        if n in self.order:
            self.order.remove(n)
        self.order.insert(0, n)

    @staticmethod
    def _blank(h):
        return {"h": h, "id": 0, "title": "", "app_id": "", "parent": 0, "state": 0, "geo": (0, 0, 0, 0, 0, 0, 0, 0),
                "desktop": 1, "done": False, "box": None}

    def _closed(self, n):
        w = self.wins.pop(n, None)
        if n in self.order:
            self.order.remove(n)
        self._emit("closewindow", format(n, "x"))
        if w:
            try:
                w["h"].destroy()
            except Exception:
                pass

    # ── sekai_shell_v1 ──
    def _s_new(self, _mgr, h):
        w = self._blank(h)
        holder = {}

        def on_id(_h, i):
            holder["n"] = i
            w["id"] = i
            self.wins[i] = w
        h.dispatcher["id"] = on_id
        h.dispatcher["title"] = lambda _h, t: w.__setitem__("title", t)
        h.dispatcher["app_id"] = lambda _h, s: w.__setitem__("app_id", s)
        h.dispatcher["parent"] = lambda _h, p: w.__setitem__("parent", p)
        h.dispatcher["desktop"] = lambda _h, dk: w.__setitem__("desktop", dk)
        h.dispatcher["geometry"] = lambda _h, *g: w.__setitem__("geo", tuple(g))
        pending = {}

        def on_state(_h, s):
            pending["old"] = w["state"] if "old" not in pending else pending["old"]
            w["state"] = s
        h.dispatcher["state"] = on_state

        def on_done(_h):
            n = holder.get("n")
            if n is None:
                return
            a = format(n, "x")
            old = pending.pop("old", w["state"])
            if not w["done"]:
                w["done"] = True
                self._emit("openwindow", f"{a},{w['desktop']},{w['app_id']},{w['title']}")
                if w["state"] & S_ACTIVATED:
                    self._touch(n)
                    self._emit("activewindowv2", a)
                return
            if (w["state"] & S_ACTIVATED) and not (old & S_ACTIVATED):
                self._touch(n)
                self._emit("activewindowv2", a)
            if (w["state"] ^ old) & (S_MINIMIZED | S_MAXIMIZED):
                self._emit("movewindow", a)
            if (w["state"] ^ old) & S_FULLSCREEN:
                self._emit("fullscreen", "1" if w["state"] & S_FULLSCREEN else "0")
            self._emit("windowtitle", a)
        h.dispatcher["done"] = on_done
        h.dispatcher["closed"] = lambda _h: holder.get("n") is not None and self._closed(holder["n"])

    def _addr_of(self, h):
        for n, w in self.wins.items():
            if w["h"] == h:
                return format(n, "x")
        return None

    def _s_drag_begin(self, _m, h, x, y):
        a = self._addr_of(h)
        if a:
            self._emit("sekaidrag", f"start,{a}")

    def _s_drag_end(self, _m, h, x, y, cancelled):
        a = self._addr_of(h) if h is not None else None
        if cancelled or not a:
            self._emit("sekaidrag", "cancel")
        else:
            self._emit("sekaidrag", f"end,{a},{x},{y}")

    def _s_menu(self, _m, h, x, y):
        a = self._addr_of(h)
        if a:
            self._emit("sekaiwinmenu", f"{a},{x},{y}")

    # ── wlr-foreign-toplevel (우리 규약이 없는 합성기) ──
    def _w_new(self, _mgr, h):
        n = self._next
        self._next += 1
        w = self._blank(h)
        w["id"] = n
        self.wins[n] = w
        a = format(n, "x")

        def on_state(_h, raw):
            st = _states(raw)
            s = (S_MAXIMIZED if W_MAXIMIZED in st else 0) | (S_MINIMIZED if W_MINIMIZED in st else 0) | \
                (S_ACTIVATED if W_ACTIVATED in st else 0) | (S_FULLSCREEN if W_FULLSCREEN in st else 0)
            old = w["state"]
            w["state"] = s
            if w["done"]:
                if (s & S_ACTIVATED) and not (old & S_ACTIVATED):
                    self._touch(n)
                    self._emit("activewindowv2", a)
                if (s ^ old) & S_MINIMIZED:
                    self._emit("movewindow", a)

        def on_done(_h):
            if not w["done"]:
                w["done"] = True
                self._emit("openwindow", f"{a},1,{w['app_id']},{w['title']}")
                if w["state"] & S_ACTIVATED:
                    self._touch(n)
                    self._emit("activewindowv2", a)
        h.dispatcher["title"] = lambda _h, t: w.__setitem__("title", t)
        h.dispatcher["app_id"] = lambda _h, s: w.__setitem__("app_id", s)
        h.dispatcher["state"] = on_state
        h.dispatcher["done"] = on_done
        h.dispatcher["closed"] = lambda _h: self._closed(n)

    # ── ext-workspace ──
    def _ws_new(self, _mgr, h):
        ws = {"h": h, "name": "", "active": False, "id": len(self.ws) + 1}
        self.ws.append(ws)

        def on_state(_h, st):
            was = ws["active"]
            ws["active"] = bool(st & 1)                # ext_workspace_handle_v1.state.active
            if ws["active"] and not was:
                self._emit("workspace", str(self.ws.index(ws) + 1) if ws in self.ws else "1")

        def on_removed(_h):
            if ws in self.ws:
                self.ws.remove(ws)
        h.dispatcher["name"] = lambda _h, nm: ws.__setitem__("name", nm)
        h.dispatcher["state"] = on_state
        h.dispatcher["removed"] = on_removed

    def _active_desktop(self):
        for i, ws in enumerate(self.ws):
            if ws["active"]:
                return i + 1
        return 1

    # ── 찾기 ──
    def _find(self, addr):
        addr = (addr or "").strip()
        if addr.startswith("address:"):
            addr = addr[8:]
        try:
            n = int(addr, 16)
        except ValueError:
            return None, None
        return n, self.wins.get(n)

    def _active(self):
        for n, w in self.wins.items():
            if w["state"] & S_ACTIVATED:
                return n, w
        return None, None

    def _client(self, n, w):
        st = w["state"]
        x, y, cw, ch, et, er, eb, el = w["geo"]
        ws = MIN_WS if st & S_MINIMIZED else {"id": w["desktop"], "name": str(w["desktop"])}
        c = {"address": "0x" + format(n, "x"), "mapped": True, "hidden": False,
             "at": [x - el, y - et], "size": [cw + el + er, ch + et + eb],
             "workspace": ws, "floating": True, "monitor": 0, "class": w["app_id"], "title": w["title"],
             "initialClass": w["app_id"], "initialTitle": w["title"], "pid": 0, "xwayland": False,
             "pinned": bool(st & S_STICKY), "sekaiOnTop": bool(st & S_ONTOP),
             "fullscreen": 2 if st & S_FULLSCREEN else 0, "fullscreenClient": 0,
             "sekaiMaximized": bool(st & S_MAXIMIZED), "sekaiMinimized": bool(st & S_MINIMIZED),
             "focusHistoryID": self.order.index(n) if n in self.order else len(self.order)}
        if w["parent"]:
            c["sekaiParent"] = "0x" + format(w["parent"], "x")
        return c

    # ── Hyprland 모양 ──
    def query(self, what):
        what = what.strip()
        if what == "clients":
            return [self._client(n, w) for n, w in self.wins.items() if w["done"]]
        if what == "activewindow":
            n, w = self._active()
            return self._client(n, w) if w else {}
        if what == "activeworkspace":
            a = self._active_desktop()
            return {"id": a, "name": str(a)}
        if what == "workspaces":
            res = []
            for i, ws in enumerate(self.ws or [{"name": "1"}]):
                cnt = sum(1 for w in self.wins.values() if w["done"] and w["desktop"] == i + 1
                          and not w["state"] & S_MINIMIZED)
                res.append({"id": i + 1, "name": ws.get("name") or str(i + 1), "windows": cnt, "monitorID": 0})
            return res
        if what == "monitors":
            disp = Gdk.Display.get_default()
            a = self._active_desktop()
            res = []
            for i in range(disp.get_n_monitors()):
                m = disp.get_monitor(i)
                g = m.get_geometry()
                res.append({"id": i, "name": m.get_model() or f"OUT-{i}", "x": g.x, "y": g.y,
                            "width": g.width * m.get_scale_factor(), "height": g.height * m.get_scale_factor(),
                            "scale": float(m.get_scale_factor()), "transform": 0, "focused": i == 0,
                            "activeWorkspace": {"id": a, "name": str(a)}, "reserved": [0, 0, 0, 0]})
            return res
        if what.startswith("getoption"):
            return {"int": 0, "custom": "0"}
        return []

    def _place(self, w, x=None, y=None, fw=None, fh=None):
        """셸의 상자(장식 포함)를 우리 규약의 내용 상자로 — resizewindowpixel 뒤 movewindowpixel 이 오는 순서를 모아서"""
        gx, gy, cw, ch, et, er, eb, el = w["geo"]
        bx, by, bw, bh = w["box"] or (gx - el, gy - et, cw + el + er, ch + et + eb)
        bx = bx if x is None else x
        by = by if y is None else y
        bw = bw if fw is None else fw
        bh = bh if fh is None else fh
        w["box"] = (bx, by, bw, bh)
        w["h"].set_geometry(int(bx + el), int(by + et), max(1, int(bw - el - er)), max(1, int(bh - et - eb)))
        GLib.timeout_add(300, lambda: w.__setitem__("box", None) or False)

    def dispatch(self, cmd):
        cmd = cmd.strip()
        verb, _, arg = cmd.partition(" ")
        s = self.sekai is not None
        try:
            if verb == "focuswindow":
                _n, w = self._find(arg)
                if w:
                    if s:
                        w["h"].activate()
                    else:
                        if w["state"] & S_MINIMIZED:
                            w["h"].unset_minimized()
                        if self.seat is not None:
                            w["h"].activate(self.seat)
            elif verb in ("movetoworkspace", "movetoworkspacesilent"):
                target, _, addr = arg.partition(",")
                _n, w = self._find(addr) if addr else self._active()
                if w:
                    if target.startswith("special:"):
                        (w["h"].set_minimized(1) if s else w["h"].set_minimized())
                    elif s and target.strip().isdigit():
                        w["h"].move_to_desktop(int(target))
                        if verb == "movetoworkspace":
                            self._switch(int(target))
                            w["h"].activate()
                    elif s:
                        w["h"].set_minimized(0)
                    elif w["state"] & S_MINIMIZED:
                        w["h"].unset_minimized()
            elif verb == "sekaiminimize":
                mode, _, addr = arg.partition(",")
                _n, w = self._find(addr) if addr else self._active()
                if w:
                    on = mode.strip() != "off"
                    if s:
                        w["h"].set_minimized(1 if on else 0)
                    else:
                        (w["h"].set_minimized if on else w["h"].unset_minimized)()
            elif verb == "sekaimaximize":
                mode, _, addr = arg.partition(",")
                _n, w = self._find(addr) if addr else self._active()
                if w:
                    on = {"on": True, "off": False}.get(mode.strip(), not w["state"] & S_MAXIMIZED)
                    if s:
                        w["h"].set_maximized(1 if on else 0)
                    else:
                        (w["h"].set_maximized if on else w["h"].unset_maximized)()
            elif verb == "fullscreen":
                _n, w = self._active()
                if w and s:
                    w["h"].set_fullscreen(0 if w["state"] & S_FULLSCREEN else 1)
            elif verb in ("closewindow", "killactive"):
                _n, w = self._find(arg) if verb == "closewindow" else self._active()
                if w:
                    w["h"].close()
            elif verb in ("pin", "sekaiontop"):
                mode, _, addr = arg.partition(",")
                _n, w = self._find(addr or mode) if (addr or mode.startswith("address:")) else self._active()
                if w and s:
                    on = {"on": True, "off": False}.get(mode.strip(), not w["state"] & S_ONTOP)
                    w["h"].set_always_on_top(1 if on else 0)
            elif verb in ("resizewindowpixel", "movewindowpixel") and s:
                vals, _, addr = arg.replace("exact", "").strip().partition(",")
                a, b = [int(float(v)) for v in vals.split()[:2]]
                _n, w = self._find(addr) if addr else self._active()
                if w:
                    if verb == "resizewindowpixel":
                        self._place(w, fw=a, fh=b)
                    else:
                        self._place(w, x=a, y=b)
            elif verb == "alterzorder":
                _n, w = self._find(arg.partition(",")[2])
                if w:
                    (w["h"].activate() if s else (self.seat is not None and w["h"].activate(self.seat)))
            elif verb in ("workspace", "focusworkspaceoncurrentmonitor"):
                if arg.strip().isdigit():
                    self._switch(int(arg))
            elif verb == "sekaizoom" and s:
                level = float(arg or 1.0)
                self.sekai.set_magnifier(1 if level > 1.0 else 0, level)
            elif verb == "exec":
                subprocess.Popen(["sh", "-c", arg], start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            elif verb == "exit" and shutil.which("labwc"):
                subprocess.Popen(["labwc", "--exit"])
            self.d.flush()
        except Exception:
            pass

    def _switch(self, n):
        if self.wsm is not None and 1 <= n <= len(self.ws):
            self.ws[n - 1]["h"].activate()
            self.wsm.commit()
            self.d.flush()

    def subscribe(self, on_event):
        self._on_event = on_event
