"""창 관리자 호환 층 — Hyprland IPC 를 쓰는 셸 코드가 labwc 등 wlroots 합성기에서도 돌게 (labwc 시제품).

sekai-panel 의 Hypr 클래스·wm.X11Hypr 와 같은 모양(query / dispatch / subscribe).
표준 웨이랜드 규약으로 창을 본다:
  · 창 목록·제목·앱 ID·상태·활성화·최소화·최대화·닫기 = wlr-foreign-toplevel-management-unstable-v1
  · 모니터 = GDK (wl_output)
  · 데스크톱(ext-workspace-v1)은 아직 — 모두 1번으로 보인다 (docs/design/labwc-prototype.md §5)
돌려주는 값은 hyprctl -j 의 JSON 과 같은 모양의 사전이다.
  · 주소(address)  = 창마다 붙인 번호를 "0x…" 로
  · 최소화된 창     = workspace {"id": -99, "name": "special:min"} (Hyprland 쪽 약속과 같게)
"""
import hashlib
import os
import struct
import subprocess
import sys

import gi
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib  # noqa: E402

from pywayland.client import Display  # noqa: E402
from pywayland.protocol.wayland import WlSeat  # noqa: E402

MIN_WS = {"id": -99, "name": "special:min"}
_HERE = os.path.dirname(os.path.abspath(__file__))
_FTM_XML = os.path.join(_HERE, "protocols", "wlr-foreign-toplevel-management-unstable-v1.xml")

# zwlr_foreign_toplevel_handle_v1.state
ST_MAXIMIZED, ST_MINIMIZED, ST_ACTIVATED, ST_FULLSCREEN = 0, 1, 2, 3


def _protocol_modules():
    """규약 XML 로 파이썬 바인딩을 만들어 둔다 (XML 이 바뀌면 다시) — ~/.cache/sekai/pywl/<해시>"""
    with open(_FTM_XML, "rb") as f:
        tag = hashlib.sha1(f.read()).hexdigest()[:12]
    #   생성된 코드는 다른 규약의 인터페이스를 "from ..<규약> import" 로 가져온다 → 꾸러미(sekaipywl) 안에
    #   기본 규약 이름 wayland 로 pywayland 것을 다시 내보내는 모듈을 함께 둔다
    out = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "sekai", "pywl", tag)
    pkg = os.path.join(out, "sekaipywl")
    mod = "wlr_foreign_toplevel_management_unstable_v1"
    if not os.path.isfile(os.path.join(pkg, mod, "zwlr_foreign_toplevel_handle_v1.py")):
        import shutil
        import tempfile
        from pywayland.scanner import Protocol
        os.makedirs(out, exist_ok=True)
        tmp = tempfile.mkdtemp(dir=out)                 # 여러 프로세스가 동시에 만들어도 반쪽짜리가 안 보이게
        try:
            os.makedirs(os.path.join(tmp, "wayland"))
            open(os.path.join(tmp, "__init__.py"), "w").close()
            with open(os.path.join(tmp, "wayland", "__init__.py"), "w") as f:
                f.write("from pywayland.protocol.wayland import *  # noqa: F401,F403\n")
            p = Protocol.parse_file(_FTM_XML)
            names = {i.name: p.name for i in p.interface}
            names.update({n: "wayland" for n in ("wl_seat", "wl_output", "wl_surface")})
            p.output(tmp, names)
            shutil.rmtree(pkg, ignore_errors=True)
            os.rename(tmp, pkg)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    if out not in sys.path:
        sys.path.insert(0, out)
    from sekaipywl.wlr_foreign_toplevel_management_unstable_v1 import ZwlrForeignToplevelManagerV1
    return ZwlrForeignToplevelManagerV1


def _states(raw):
    if isinstance(raw, (bytes, bytearray)):
        return set(struct.unpack(f"={len(raw) // 4}I", raw))
    return set(raw or [])


class WlrHypr:
    def __init__(self):
        Manager = _protocol_modules()
        self.wins = {}            # 번호 → {"h": 손잡이, "title", "app_id", "states", "done"}
        self.order = []           # 초점 받은 순서 (앞이 최근)
        self._next = 1
        self._on_event = None
        self.mgr = None
        self.seat = None
        self.d = Display()
        self.d.connect()
        reg = self.d.get_registry()

        def on_global(r, name, iface, ver):
            if iface == "zwlr_foreign_toplevel_manager_v1" and self.mgr is None:
                self.mgr = r.bind(name, Manager, min(ver, 3))
                self.mgr.dispatcher["toplevel"] = self._new
            elif iface == "wl_seat" and self.seat is None:
                self.seat = r.bind(name, WlSeat, min(ver, 7))
        reg.dispatcher["global"] = on_global
        self._reg = reg
        self.d.roundtrip()
        self.d.roundtrip()
        if self.mgr is None:
            raise RuntimeError("합성기가 wlr-foreign-toplevel-management 를 안 줍니다")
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

    def _new(self, _mgr, h):
        n = self._next
        self._next += 1
        w = {"h": h, "title": "", "app_id": "", "states": set(), "done": False}
        self.wins[n] = w
        a = format(n, "x")

        def on_title(_h, t):
            w["title"] = t
            if w["done"]:
                self._emit("windowtitle", a)

        def on_app(_h, s):
            w["app_id"] = s

        def on_state(_h, raw):
            old = w["states"]
            w["states"] = _states(raw)
            if w["done"]:
                if ST_ACTIVATED in w["states"] and ST_ACTIVATED not in old:
                    self._touch(n)
                    self._emit("activewindowv2", a)
                if (ST_MINIMIZED in w["states"]) != (ST_MINIMIZED in old):
                    self._emit("movewindow", a)
                if (ST_FULLSCREEN in w["states"]) != (ST_FULLSCREEN in old):
                    self._emit("fullscreen", "1" if ST_FULLSCREEN in w["states"] else "0")

        def on_done(_h):
            if not w["done"]:
                w["done"] = True
                self._emit("openwindow", f"{a},1,{w['app_id']},{w['title']}")
                if ST_ACTIVATED in w["states"]:
                    self._touch(n)
                    self._emit("activewindowv2", a)

        def on_closed(_h):
            self.wins.pop(n, None)
            if n in self.order:
                self.order.remove(n)
            self._emit("closewindow", a)
            try:
                h.destroy()
            except Exception:
                pass

        h.dispatcher["title"] = on_title
        h.dispatcher["app_id"] = on_app
        h.dispatcher["state"] = on_state
        h.dispatcher["done"] = on_done
        h.dispatcher["closed"] = on_closed

    def _touch(self, n):
        if n in self.order:
            self.order.remove(n)
        self.order.insert(0, n)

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
            if ST_ACTIVATED in w["states"]:
                return n, w
        return None, None

    def _client(self, n, w):
        st = w["states"]
        return {"address": "0x" + format(n, "x"), "mapped": True, "hidden": False,
                "at": [0, 0], "size": [0, 0],
                "workspace": MIN_WS if ST_MINIMIZED in st else {"id": 1, "name": "1"},
                "floating": True, "monitor": 0, "class": w["app_id"], "title": w["title"],
                "initialClass": w["app_id"], "initialTitle": w["title"], "pid": 0, "xwayland": False,
                "pinned": False, "fullscreen": 2 if ST_FULLSCREEN in st else 0, "fullscreenClient": 0,
                "sekaiMaximized": ST_MAXIMIZED in st, "sekaiMinimized": ST_MINIMIZED in st,
                "focusHistoryID": self.order.index(n) if n in self.order else len(self.order)}

    # ── Hyprland 모양 ──
    def query(self, what):
        what = what.strip()
        if what == "clients":
            return [self._client(n, w) for n, w in self.wins.items() if w["done"]]
        if what == "activewindow":
            n, w = self._active()
            return self._client(n, w) if w else {}
        if what == "activeworkspace":
            return {"id": 1, "name": "1"}
        if what == "workspaces":
            cnt = sum(1 for w in self.wins.values() if w["done"] and ST_MINIMIZED not in w["states"])
            return [{"id": 1, "name": "1", "windows": cnt}]
        if what == "monitors":
            disp = Gdk.Display.get_default()
            res = []
            for i in range(disp.get_n_monitors()):
                m = disp.get_monitor(i)
                g = m.get_geometry()
                res.append({"id": i, "name": m.get_model() or f"OUT-{i}", "x": g.x, "y": g.y,
                            "width": g.width * m.get_scale_factor(), "height": g.height * m.get_scale_factor(),
                            "scale": float(m.get_scale_factor()), "transform": 0, "focused": i == 0,
                            "activeWorkspace": {"id": 1, "name": "1"}, "reserved": [0, 0, 0, 0]})
            return res
        if what.startswith("getoption"):
            return {"int": 0, "custom": "0"}
        return []

    def dispatch(self, cmd):
        cmd = cmd.strip()
        verb, _, arg = cmd.partition(" ")
        try:
            if verb == "focuswindow":
                _n, w = self._find(arg)
                if w:
                    if ST_MINIMIZED in w["states"]:
                        w["h"].unset_minimized()
                    if self.seat is not None:
                        w["h"].activate(self.seat)
            elif verb in ("movetoworkspace", "movetoworkspacesilent"):
                target, _, addr = arg.partition(",")
                _n, w = self._find(addr)
                if w:
                    if target.startswith("special:"):
                        w["h"].set_minimized()
                    else:
                        if ST_MINIMIZED in w["states"]:
                            w["h"].unset_minimized()
                        if verb == "movetoworkspace" and self.seat is not None:
                            w["h"].activate(self.seat)
            elif verb == "sekaiminimize":
                _n, w = self._find(arg.partition(",")[2] or arg) if arg else self._active()
                if w:
                    w["h"].set_minimized()
            elif verb == "sekaimaximize":
                mode, _, addr = arg.partition(",")
                _n, w = self._find(addr) if addr else self._active()
                if w:
                    on = {"on": True, "off": False}.get(mode.strip(), ST_MAXIMIZED not in w["states"])
                    (w["h"].set_maximized if on else w["h"].unset_maximized)()
            elif verb == "closewindow":
                _n, w = self._find(arg)
                if w:
                    w["h"].close()
            elif verb == "killactive":
                _n, w = self._active()
                if w:
                    w["h"].close()
            elif verb == "alterzorder":
                _n, w = self._find(arg.partition(",")[2])
                if w and self.seat is not None:
                    w["h"].activate(self.seat)
            elif verb == "exec":
                subprocess.Popen(["sh", "-c", arg], start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            elif verb == "exit":
                subprocess.Popen(["labwc", "--exit"])
            # 나머지(데스크톱·커서·창 픽셀 이동 등)는 아직 — 표준 규약이 없거나 시제품 범위 밖
            self.d.flush()
        except Exception:
            pass

    def subscribe(self, on_event):
        self._on_event = on_event
