"""끌어서 순서 바꾸기 — 작업 표시줄 · 시작 메뉴의 고정 앱 (윈도우처럼 끄는 동안 다른 단추가 비켜 선다).

단추를 상자에서 떼었다 붙이지 않는다 — 떼면 누르고 있던 단추가 포인터 잡기(grab)를 잃어 끌기가 끊긴다.
그래서 자리 옮기기는 부르는 쪽이 준 move(위젯, 자리) 가 한다 (Gtk.Box.reorder_child · FlowBox 정렬 함수).
끌기가 끝난 뒤 따라오는 "clicked" 는 swallow() 로 걸러 낸다 — 놓는 순간 앱이 실행되지 않게.
"""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib  # noqa: E402

THRESHOLD = 8          # 이만큼 움직여야 끌기 — 손떨림으로 클릭이 끌기가 되지 않게


class Reorder:
    def __init__(self, container, children, move, done, can_drag=None, on_start=None):
        """container: 좌표 기준 위젯
        children(): 지금 화면 순서의 [(위젯, 키)] — 끌어서 놓을 수 있는 범위
        move(위젯, 자리): 그 위젯을 범위 안 그 자리로 (떼지 않고)
        done(키 목록): 끝난 순서 (바뀌었을 때만)
        can_drag(위젯): 이 위젯을 끌 수 있나 (없으면 모두)
        on_start(): 끌기를 시작할 때 (미리보기 숨기기 등)"""
        self.container = container
        self.children = children
        self.move = move
        self.done = done
        self.can_drag = can_drag
        self.on_start = on_start
        self._start = None             # (위젯, x_root, y_root)
        self._dragging = False
        self._before = None
        self._swallow_until = 0

    def attach(self, widget):
        widget.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                          | Gdk.EventMask.BUTTON1_MOTION_MASK)
        widget.connect("button-press-event", self._press)
        widget.connect("motion-notify-event", self._motion)
        widget.connect("button-release-event", self._release)

    def swallow(self):
        """방금 끌기를 끝냈나 — 그 뒤에 오는 clicked 는 무시한다"""
        return GLib.get_monotonic_time() < self._swallow_until

    def dragging(self):
        return self._dragging

    def _press(self, w, ev):
        if ev.button == 1 and ev.type == Gdk.EventType.BUTTON_PRESS and \
                (self.can_drag is None or self.can_drag(w)):
            self._start = (w, ev.x_root, ev.y_root)
            self._dragging = False
        else:
            self._start = None
        return False

    def _center(self, w):
        ok = w.translate_coordinates(self.container, 0, 0)
        if not ok:
            return None
        a = w.get_allocation()
        return ok[0] + a.width / 2, ok[1] + a.height / 2

    def _motion(self, w, ev):
        if not self._start or self._start[0] is not w:
            return False
        if not ev.state & Gdk.ModifierType.BUTTON1_MASK:
            self._start = None
            return False
        if not self._dragging:
            if abs(ev.x_root - self._start[1]) < THRESHOLD and abs(ev.y_root - self._start[2]) < THRESHOLD:
                return False
            self._dragging = True
            self._before = [k for _w, k in self.children()]
            w.get_style_context().add_class("reorder-drag")
            if self.on_start:
                self.on_start()
        ok = w.translate_coordinates(self.container, int(ev.x), int(ev.y))
        if not ok:
            return True
        px, py = ok
        items = self.children()
        cur, best, best_d = None, None, None
        for i, (cw, _k) in enumerate(items):
            if cw is w:
                cur = i
            c = self._center(cw)
            if c is None:
                continue
            d = (c[0] - px) ** 2 + (c[1] - py) ** 2
            if best_d is None or d < best_d:
                best, best_d = i, d
        if cur is not None and best is not None and best != cur:
            self.move(w, best)
        return True

    def _release(self, w, ev):
        if ev.button != 1:
            return False
        was = self._dragging and self._start is not None and self._start[0] is w
        self._start = None
        self._dragging = False
        if not was:
            return False
        w.get_style_context().remove_class("reorder-drag")
        self._swallow_until = GLib.get_monotonic_time() + 400_000
        keys = [k for _w, k in self.children()]
        if keys != self._before:
            GLib.idle_add(lambda: (self.done(keys), False)[1])
        return False
