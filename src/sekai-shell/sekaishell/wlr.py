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
import re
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

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROTOS = ["wlr-foreign-toplevel-management-unstable-v1.xml", "sekai-shell-unstable-v1.xml", "ext-workspace-v1.xml"]

# wlr: zwlr_foreign_toplevel_handle_v1.state
W_MAXIMIZED, W_MINIMIZED, W_ACTIVATED, W_FULLSCREEN = 0, 1, 2, 3
# sekai_window_v1.state (비트)
S_MAXIMIZED, S_MINIMIZED, S_ACTIVATED, S_FULLSCREEN, S_ONTOP, S_STICKY, S_TILED = 1, 2, 4, 8, 16, 32, 64
S_FIXED = 128                     # 6판: 앱이 크기를 못 박았다 (최소 = 최대) — WorldLink 의 sekaiFixed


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
        self.outs, self._outs_pending = [], []   # 우리 규약이 알린 출력 (이름·상자·쓸 수 있는 상자)
        self.sekai_ver = 0
        self._layers = None                      # query_layers 답을 모으는 중이면 목록
        self._cursor = None                      # query_cursor 답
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
            # 2판: 창의 pid · 3판: 터치패드 제스처 · 4판: 셸 화면 목록 · 5판: 커서 자리
            #   6판: 커서 옮기기 · 돋보기 초점 · 주의 끌기(urgent) · 크기 고정 (옛 labwc 는 그 아래 — 아는 만큼만)
            #   7판: 접근성 알림 (고정 키 상태 · Shift 다섯 번 · 오른쪽 Shift 8초)
            #   8판: 앱의 첫 창 크기 (셸이 기억한 크기로 처음부터 연다 — set_app_size)
            self.sekai_ver = min(found["sekai_shell_v1"][1], 8)
            self.sekai = reg.bind(found["sekai_shell_v1"][0], SekaiMgr, self.sekai_ver)
            self.sekai.dispatcher["window"] = self._s_new
            self.sekai.dispatcher["drag_begin"] = self._s_drag_begin
            self.sekai.dispatcher["drag_motion"] = lambda _m, x, y: self._emit("sekaidrag", f"move,{x},{y}")
            self.sekai.dispatcher["drag_end"] = self._s_drag_end
            self.sekai.dispatcher["window_menu"] = self._s_menu
            # 출력마다 상자와 쓸 수 있는 상자(작업 표시줄 등 뺀 것) — monitors 의 이름·reserved 로 (스냅이 패널을 덮지 않게)
            self.sekai.dispatcher["output"] = lambda _m, *o: self._outs_pending.append(o)
            self.sekai.dispatcher["outputs_done"] = self._s_outputs_done
            self.sekai.dispatcher["layer"] = lambda _m, *l: self._layers is not None and self._layers.append(l)
            self.sekai.dispatcher["layers_done"] = lambda _m: setattr(self, "_layers_done", True)
            self.sekai.dispatcher["cursor"] = lambda _m, x, y: setattr(self, "_cursor", (x, y))
            # 세 손가락 이상 쓸기 — WorldLink 의 sekaigesture 와 같은 꼴로 (패널의 on_gesture 가 받는다)
            self.sekai.dispatcher["gesture"] = lambda _m, kind, fingers, direction: self._emit(
                "sekaigesture", f"{kind},{fingers},{direction}")
            # 접근성 — WorldLink 의 sekaisticky·sekaia11y 와 같은 이름으로 (A11y.on_event 가 받는다)
            self.sekai.dispatcher["a11y"] = lambda _m, name, arg: self._emit(name, arg)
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
                "desktop": 1, "done": False, "box": None, "extid": "", "pid": 0}

    def _s_outputs_done(self, _m):
        old = {o[0] for o in self.outs}
        self.outs, self._outs_pending = self._outs_pending, []
        new = {o[0] for o in self.outs}
        # Hyprland 처럼 모니터를 꽂고 빼면 알린다 — 다른 모니터의 작업 표시줄·창 자리 기억이 다시 본다
        for name in sorted(new - old):
            if old:
                self._emit("monitoradded", name)
        for name in sorted(old - new):
            self._emit("monitorremoved", name)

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
        # 창 캡처(미리보기·작업 보기)용 — ext-foreign-toplevel-list 핸들의 identifier (옛 labwc 는 안 보낸다)
        h.dispatcher["toplevel_identifier"] = lambda _h, ident: w.__setitem__("extid", ident)
        h.dispatcher["pid"] = lambda _h, pid: w.__setitem__("pid", pid)          # 작업 관리자·접근성 (옛 labwc 는 안 보낸다)
        # 6판: 주의를 끈다 — 합성기가 초점을 주지 않은 활성화 요청·X11 긴급 힌트 (작업 표시줄이 깜빡인다)
        h.dispatcher["urgent"] = lambda _h: holder.get("n") is not None and self._emit("urgent", format(holder["n"], "x"))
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
        """Hyprland 의 창 지정 — address:0x… · 0x… · class:정규식 · initialclass: · title: · initialtitle: · pid: ·
        activewindow (정규식은 hyprctl 처럼 부분 일치). 여럿이면 최근에 초점을 받은 창"""
        addr = (addr or "").strip()
        if addr in ("activewindow", ""):
            return self._active()
        key, sep, val = addr.partition(":")
        if sep and key in ("class", "initialclass", "title", "initialtitle", "pid"):
            field = {"class": "app_id", "initialclass": "app_id", "title": "title", "initialtitle": "title"}.get(key)
            try:
                rx = re.compile(val) if field else None
            except re.error:
                return None, None
            cands = [(n, w) for n, w in self.wins.items() if w["done"] and (
                rx.search(w[field] or "") if field else str(w.get("pid") or "") == val.strip())]
            if not cands:
                return None, None
            cands.sort(key=lambda nw: self.order.index(nw[0]) if nw[0] in self.order else len(self.order))
            return cands[0]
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
        # 최소화는 창의 상태 (WorldLink sekai34 와 같게) — 창은 제 데스크톱에 그대로, 최소화는 sekaiMinimized 로
        ws = {"id": w["desktop"], "name": str(w["desktop"])}
        # Hyprland 와 같은 뜻 — at/size 는 내용 상자(제목줄·테두리 뺀 것), 제목줄은 그 위 sekaiTop 만큼.
        #   셸(windows.py)·시험 하네스가 다 이 뜻으로 계산한다. 장식까지의 바깥 상자는 sekaiFrame
        c = {"address": "0x" + format(n, "x"), "mapped": True, "hidden": False,
             "at": [x, y], "size": [cw, ch], "sekaiTop": et,
             "sekaiFrame": [x - el, y - et, cw + el + er, ch + et + eb],
             "workspace": ws, "floating": True, "monitor": self._out_of(x + cw / 2, y + ch / 2),
             "class": w["app_id"], "title": w["title"],
             "initialClass": w["app_id"], "initialTitle": w["title"], "pid": w.get("pid") or 0, "xwayland": False,
             "pinned": bool(st & S_STICKY), "sekaiOnTop": bool(st & S_ONTOP),
             "fullscreen": 2 if st & S_FULLSCREEN else 0, "fullscreenClient": 0,
             "sekaiMaximized": bool(st & S_MAXIMIZED), "sekaiMinimized": bool(st & S_MINIMIZED),
             "sekaiFixed": bool(st & S_FIXED),
             "focusHistoryID": self.order.index(n) if n in self.order else len(self.order)}
        if w["parent"]:
            c["sekaiParent"] = "0x" + format(w["parent"], "x")
        if w.get("extid"):
            c["sekaiCaptureId"] = w["extid"]           # sekai-winshot ext:<이것> 으로 찍는다
        c["sekaiContent"] = [x, y, cw, ch]           # = at/size (옛 이름 — 시험 하네스)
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
        if what == "monitors" and self.outs:
            return self._monitors_from_outs()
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
        if what == "layers":
            return self._query_layers()
        if what == "cursorpos":
            return self._query_cursor()
        if what.startswith("getoption"):
            return self._getoption(what.partition(" ")[2].strip())
        return []

    @staticmethod
    def _getoption(name):
        """hyprctl getoption 흉내 — labwc 가 읽는 설정(만든 rc.xml)에서 아는 것만, 나머지는 0"""
        if name == "animations:enabled":
            try:
                from . import labwcconf
                import xml.etree.ElementTree as ET
                el = ET.parse(os.path.join(labwcconf.user_dir(), "rc.xml")).getroot().find("core/sekaiAnimations")
                on = el is None or (el.text or "").strip().lower() not in ("no", "false", "0")
                return {"int": 1 if on else 0, "custom": "1" if on else "0", "set": True}
            except Exception:
                return {"int": 1, "custom": "1", "set": False}
        return {"int": 0, "custom": "0"}

    def _query_cursor(self):
        """hyprctl -j cursorpos 와 같은 모양 {"x", "y"} (5판 labwc) — 모르면 빈 사전"""
        if self.sekai is None or self.sekai_ver < 5:
            return {}
        self._cursor = None
        self.sekai.query_cursor()
        for _ in range(3):
            self.d.roundtrip()
            if self._cursor is not None:
                break
        return {"x": self._cursor[0], "y": self._cursor[1]} if self._cursor else {}

    def _query_layers(self):
        """hyprctl -j layers 와 같은 모양 — {출력: {"levels": {"0".."3": [{namespace, pid, x, y, w, h}]}}} (4판 labwc)"""
        if self.sekai is None or self.sekai_ver < 4:
            return {}
        self._layers, self._layers_done = [], False
        self.sekai.query_layers()
        for _ in range(5):
            self.d.roundtrip()
            if self._layers_done:
                break
        got, self._layers = self._layers, None
        out = {}
        for ns, pid, output, layer, x, y, w, h in got:
            lv = out.setdefault(output, {"levels": {str(i): [] for i in range(4)}})["levels"]
            lv.setdefault(str(layer), []).append({"namespace": ns, "pid": pid, "x": x, "y": y, "w": w, "h": h})
        return out

    def _out_of(self, cx, cy):
        """점(논리 좌표)이 있는 출력 번호 — monitors 의 id 와 같다 (모르면 0)"""
        return next((i for i, o in enumerate(self.outs) if o[1] <= cx < o[1] + o[3] and o[2] <= cy < o[2] + o[4]), 0)

    def _monitors_from_outs(self):
        """우리 규약의 출력(커넥터 이름·논리 상자·쓸 수 있는 상자) → hyprctl -j monitors 와 같은 모양.
        배율은 같은 자리의 GDK 모니터에서 (width·height 는 Hyprland 처럼 픽셀)"""
        disp = Gdk.Display.get_default()
        gdk = []
        for i in range(disp.get_n_monitors() if disp else 0):
            m = disp.get_monitor(i)
            gdk.append((m.get_geometry(), m.get_scale_factor()))
        a = self._active_desktop()
        # 초점 모니터 = 지금 창(가운데)이 있는 출력 — 없으면 첫 출력 (시작 메뉴·작업 보기가 그 모니터에 뜬다)
        focus = 0
        _n, aw = self._active()
        if aw:
            gx, gy, cw, ch = aw["geo"][:4]
            focus = self._out_of(gx + cw / 2, gy + ch / 2)
        # 진짜 모드·배율·주사율은 wlr-randr 에서 — GDK 는 웨이랜드 출력의 정수 배율만 알아 1.6 을 2 로 올려
        #   2560x1600 160% 화면이 3200x2000 200% 로 보였다 (P5405, 설정 › 시스템 정보). 배율은 1/120 단위로
        #   (화면 설정 규약이 1/256 단위로 되읽어 1.6 이 1.6016 으로 온다)
        real = {}
        try:
            import time
            if time.monotonic() - getattr(self, "_randr_at", -99) > 2:
                from . import wlrctl
                self._randr = {m["name"]: m for m in wlrctl.monitors()}
                self._randr_at = time.monotonic()
            real = self._randr
        except Exception as e:
            print("[wlr] wlr-randr 를 못 읽음", e, flush=True)
        res = []
        for i, (name, x, y, w, h, ux, uy, uw, uh) in enumerate(self.outs):
            sc = next((f for g, f in gdk if g.x == x and g.y == y), 1)
            r = real.get(name)
            if r and r.get("width") and r.get("scale"):
                sc = round(float(r["scale"]) * 120) / 120
                pw, ph = int(r["width"]), int(r["height"])
                if r.get("transform", 0) % 2:
                    pw, ph = ph, pw
            else:
                pw, ph = w * sc, h * sc
            res.append({"id": i, "name": name, "description": (r or {}).get("description") or name, "x": x, "y": y,
                        "refreshRate": float((r or {}).get("refreshRate") or 60.0),
                        "make": (r or {}).get("make") or "", "model": (r or {}).get("model") or "",
                        "width": pw, "height": ph, "scale": float(sc), "transform": 0, "focused": i == focus,
                        "activeWorkspace": {"id": a, "name": str(a)},
                        "reserved": [ux - x, uy - y, (x + w) - (ux + uw), (y + h) - (uy + uh)]})
        return res

    def _place(self, w, x=None, y=None, fw=None, fh=None):
        """내용 상자(Hyprland 의 movewindowpixel·resizewindowpixel 과 같은 뜻)로 — 크기 뒤 위치가 오는 순서를 모아서"""
        gx, gy, cw, ch = w["geo"][:4]
        bx, by, bw, bh = w["box"] or (gx, gy, cw, ch)
        bx = bx if x is None else x
        by = by if y is None else y
        bw = bw if fw is None else fw
        bh = bh if fh is None else fh
        w["box"] = (bx, by, bw, bh)
        # 같은 순간에 온 크기·위치(resizewindowpixel 뒤 movewindowpixel)를 한 번에 보낸다 — 따로 보내면 크기 바꾸기에
        #   앱이 답하기 전에 위치만 바꾸는 요청이 와 labwc 가 가끔 옛 크기로 덮었다 (6번에 2번)
        if not w.get("place_idle"):
            w["place_idle"] = GLib.idle_add(self._place_flush, w)
        if w.get("box_timer"):
            GLib.source_remove(w["box_timer"])
        w["box_timer"] = GLib.timeout_add(300, self._place_forget, w)

    def _place_flush(self, w):
        w["place_idle"] = 0
        box = w.get("box")
        if box and self.wins.get(w.get("id")) is w:       # 그사이 닫힌 창이면 보내지 않는다
            bx, by, bw, bh = box
            w["h"].set_geometry(int(bx), int(by), max(1, int(bw)), max(1, int(bh)))
            try:
                self.d.flush()
            except Exception:
                pass
        return False

    def _place_forget(self, w):
        w["box_timer"] = 0
        w["box"] = None
        return False

    def dispatch(self, cmd):
        """hyprctl dispatch 흉내 — 한 것은 "ok", 모르는 명령은 "invalid dispatcher" (hyprctl 과 같은 답)"""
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
                if w and s and arg.strip() == "1":       # Hyprland 의 fullscreen 1 = 최대화
                    w["h"].set_maximized(0 if w["state"] & S_MAXIMIZED else 1)
                elif w and s:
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
            elif verb == "sekaizoomfocus" and s and self.sekai_ver >= 6:
                # 돋보기가 키보드 초점·글자 커서를 따라간다 (a11y.py) — 커서가 움직이면 합성기가 다시 커서를 따른다
                v = arg.split()
                if len(v) == 2:
                    self.sekai.set_magnifier_focus(1, int(float(v[0])), int(float(v[1])))
                else:
                    self.sekai.set_magnifier_focus(0, 0, 0)
            elif verb == "sekaiappsize" and s and self.sekai_ver >= 8:
                # 앱의 첫 창 크기 — 합성기가 첫 configure 에 실어 처음부터 그 크기로 가운데에 연다 (windows.py)
                v = arg.split()
                if len(v) == 3:
                    self.sekai.set_app_size(v[0], int(float(v[1])), int(float(v[2])))
            elif verb == "movecursor" and s and self.sekai_ver >= 6:
                v = arg.split()
                self.sekai.warp_cursor(int(float(v[0])), int(float(v[1])))
            elif verb == "focusmonitor":
                pass                          # labwc 는 초점 모니터가 따로 없다 — 커서가 있는 출력이 그것 (movecursor 로)
            elif verb == "movewindow" and arg.strip().startswith("mon:") and s:
                self._move_to_monitor(arg.strip()[4:5])
            elif verb == "exec":
                subprocess.Popen(["sh", "-c", arg], start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            elif verb == "exit" and shutil.which("labwc"):
                subprocess.Popen(["labwc", "--exit"])
            else:
                return "invalid dispatcher"      # hyprctl 과 같게 — 셸이 다른 길로 간다
            self.d.flush()
        except Exception:
            return "error"
        return "ok"

    def _move_to_monitor(self, d):
        """Win+Shift+← → — 지금 창을 옆 모니터로 (윈도우처럼 끝에서 돌아간다). 자리는 쓸 수 있는 영역 안의
        같은 비율로, 넘치면 줄인다. 최대화한 창은 옮긴 뒤 다시 최대화 (labwc 는 창이 있는 출력에서 최대화한다)"""
        _n, w = self._active()
        if not w or len(self.outs) < 2 or w["state"] & S_FULLSCREEN:
            return
        gx, gy, cw, ch, et, er, eb, el = w["geo"]
        cur = self._out_of(gx + cw / 2, gy + ch / 2)
        order = sorted(range(len(self.outs)), key=lambda i: (self.outs[i][1], self.outs[i][2]))
        k = order.index(cur) if cur in order else 0
        tgt = self.outs[order[(k + (1 if d == "r" else -1)) % len(order)]]
        src = self.outs[cur]
        sx, sy, sw, sh = src[5:9]
        tx, ty, tw, th = tgt[5:9]
        maxed = bool(w["state"] & S_MAXIMIZED)
        if maxed:
            w["h"].set_maximized(0)
        fw = min(cw, tw - el - er)
        fh = min(ch, th - et - eb)
        rx = (gx - el - sx) / max(1, sw - (cw + el + er)) if sw > cw + el + er else 0.5
        ry = (gy - et - sy) / max(1, sh - (ch + et + eb)) if sh > ch + et + eb else 0.5
        nx = tx + el + max(0.0, min(1.0, rx)) * max(0, tw - (fw + el + er))
        ny = ty + et + max(0.0, min(1.0, ry)) * max(0, th - (fh + et + eb))
        self._place(w, x=nx, y=ny, fw=fw, fh=fh)
        if maxed:
            def again():
                if self.wins.get(w.get("id")) is w:
                    w["h"].set_maximized(1)
                    self.d.flush()
                return False
            GLib.timeout_add(120, again)

    def _switch(self, n):
        if self.wsm is not None and 1 <= n <= len(self.ws):
            self.ws[n - 1]["h"].activate()
            self.wsm.commit()
            self.d.flush()

    def subscribe(self, on_event):
        self._on_event = on_event
