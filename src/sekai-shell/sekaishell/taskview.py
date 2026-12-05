"""작업 보기 (Win+Tab) — 윈도우 11 처럼 지금 데스크톱의 창들을 그림으로 늘어놓고, 아래에 데스크톱 줄.

Hyprland(WorldLink)는 hyprexpo 플러그인이 하고, 그 밖의 합성기(labwc)에서 이것을 쓴다.
창 그림은 sekai-winshot (sekaishell/winshot.py) — 최소화한 창도 찍힌다.
    창 누르기 · Enter      그 창으로 (최소화했으면 되살린다)
    가운데 단추 · ✕ · Del  창 닫기
    화살표                 고르기
    데스크톱 누르기         그 데스크톱으로 (작업 보기는 그대로)
    빈 곳 · Esc · Win+Tab  닫기
"""
import math

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib, Pango  # noqa: E402

from .layer import GtkLayerShell
from .popup import make_translucent
from .appicon import app_icon
from . import desktops, winshot

E = GtkLayerShell.Edge
MAX_THUMB_W, MAX_THUMB_H = 420, 280
MIN_THUMB_W = 160


class TaskView(Gtk.Window):
    def __init__(self, hypr, monitor_fn=None, on_restore=None):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.hypr = hypr
        self.monitor_fn = monitor_fn          # 띄울 모니터 (초점이 있는 Gdk 모니터)
        self.on_restore = on_restore          # 최소화한 창을 되살리는 함수 (패널이 준다)
        self.items, self.cards = [], []
        self.index = 0
        self.gen = 0                          # 다시 그릴 때마다 — 늦게 온 옛 그림은 버린다

        self.get_style_context().add_class("taskview-window")
        make_translucent(self)
        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_namespace(self, "sekai-taskview")
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.EXCLUSIVE)
        GtkLayerShell.set_exclusive_zone(self, -1)          # 작업 표시줄 위까지 덮는다
        for e in (E.TOP, E.BOTTOM, E.LEFT, E.RIGHT):
            GtkLayerShell.set_anchor(self, e, True)

        bg = Gtk.EventBox()                   # 빈 곳을 누르면 닫는다
        bg.connect("button-release-event", self._bg_click)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.get_style_context().add_class("taskview")
        bg.add(root)
        self.grid = Gtk.Grid()
        self.grid.set_row_spacing(24)
        self.grid.set_column_spacing(24)
        self.grid.set_halign(Gtk.Align.CENTER)
        self.grid.set_valign(Gtk.Align.CENTER)
        self.empty = Gtk.Label(label="열린 창이 없습니다")
        self.empty.get_style_context().add_class("tv-empty")
        center = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        center.set_valign(Gtk.Align.CENTER)
        center.pack_start(self.grid, False, False, 0)
        center.pack_start(self.empty, False, False, 0)
        root.pack_start(center, True, True, 0)
        self.desks = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.desks.get_style_context().add_class("tv-desks")
        self.desks.set_halign(Gtk.Align.CENTER)
        root.pack_end(self.desks, False, False, 0)
        self.add(bg)

        self.connect("key-press-event", self._key)

    # ── 열고 닫기 ──
    def toggle(self):
        if self.get_visible():
            self.close_view()
        else:
            self.open()

    def open(self):
        mon = self.monitor_fn() if self.monitor_fn else None
        if mon is not None:
            GtkLayerShell.set_monitor(self, mon)
            g = mon.get_geometry()
            self.area = (g.width, g.height)
        else:
            self.area = (1920, 1080)
        self.refresh()
        self.show_all()
        self.empty.set_visible(not self.items)
        self.present()

    def close_view(self):
        self.gen += 1
        self.hide()

    def on_event(self, name, _arg):
        """패널의 창 이벤트 — 떠 있을 때 창이 열리고 닫히면 다시 그린다"""
        if self.get_visible() and name in ("openwindow", "closewindow", "workspace"):
            GLib.timeout_add(120, lambda: (self.refresh(), False)[1])

    # ── 목록 ──
    def _collect(self):
        clients = self.hypr.query("clients") or []
        desktops.remember(clients)
        ndesk = max(1, desktops.Live().count(desktops.load()))
        shown = {(m.get("activeWorkspace") or {}).get("id") for m in self.hypr.query("monitors") or []
                 if (m.get("activeWorkspace") or {}).get("id")} or None
        out = []
        for c in clients:
            if not c.get("mapped", True) or (c.get("hidden") and not c.get("sekaiMinimized")):
                continue
            if int(c.get("sekaiParent", "0x0"), 16):
                continue                              # 대화상자는 부모 창과 함께
            if shown is not None and not desktops.visible(c, shown, ndesk):
                continue
            out.append(c)
        out.sort(key=lambda c: c.get("focusHistoryID", 999))
        return out

    def refresh(self):
        self.gen += 1
        self.items = self._collect()
        self.index = min(self.index, max(0, len(self.items) - 1))
        self._build_cards()
        self._build_desks()
        self.empty.set_visible(not self.items)

    def _thumb_size(self, n):
        """창 수에 맞춰 칸 크기 — 화면 80% 너비 · 65% 높이 안에 들어가게"""
        aw, ah = self.area[0] * 0.8, self.area[1] * 0.65
        cols = max(1, min(n, math.ceil(math.sqrt(n * aw / ah / 1.5))))
        rows = max(1, math.ceil(n / cols))
        tw = min(MAX_THUMB_W, (aw - 24 * (cols - 1)) / cols)
        th = min(MAX_THUMB_H, (ah - 24 * (rows - 1)) / rows - 32, tw / 1.5)
        return cols, max(MIN_THUMB_W, int(tw)), max(90, int(th))

    def _build_cards(self):
        for ch in self.grid.get_children():
            self.grid.remove(ch)
        self.cards = []
        if not self.items:
            return
        cols, tw, th = self._thumb_size(len(self.items))
        gen = self.gen
        sf = max(1, self.get_scale_factor())
        for i, c in enumerate(self.items):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            card.get_style_context().add_class("tv-card")
            if desktops.is_minimized(c):
                card.get_style_context().add_class("minimized")
            head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            head.pack_start(app_icon(c.get("class") or c.get("initialClass") or "", 16), False, False, 0)
            lbl = Gtk.Label(label=(c.get("title") or c.get("class") or "?").strip(), xalign=0)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            lbl.set_max_width_chars(1)                # 칸 너비에 맞춰 자른다
            head.pack_start(lbl, True, True, 0)
            close = Gtk.Button(label="✕")
            close.get_style_context().add_class("tv-close")
            close.set_relief(Gtk.ReliefStyle.NONE)
            close.connect("clicked", lambda _b, cc=c: self._close_window(cc))
            head.pack_end(close, False, False, 0)
            card.pack_start(head, False, False, 0)
            frame = Gtk.Box()
            frame.get_style_context().add_class("tv-thumb")
            frame.set_size_request(tw, th)
            img = app_icon(c.get("class") or c.get("initialClass") or "", 64)   # 그림이 오기 전엔 아이콘
            img.set_halign(Gtk.Align.CENTER)
            img.set_valign(Gtk.Align.CENTER)
            frame.pack_start(img, True, True, 0)
            card.pack_start(frame, False, False, 0)
            ev = Gtk.EventBox()
            ev.add(card)
            ev.connect("button-release-event", self._card_click, c)
            ev.connect("enter-notify-event", lambda _w, _e, k=i: self._select(k))
            self.grid.attach(ev, i % cols, i // cols, 1, 1)
            self.cards.append(card)
            winshot.capture(winshot.target(c.get("address"), client=c), tw * sf, th * sf,
                            lambda pb, im=img, g=gen: self._thumb(pb, im, g, sf))
        self.grid.show_all()
        self._paint()

    def _thumb(self, pb, img, gen, sf):
        if pb is None or gen != self.gen:
            return
        winshot.set_image(img, pb, sf)

    def _build_desks(self):
        for ch in self.desks.get_children():
            self.desks.remove(ch)
        live, names = desktops.Live(), desktops.load()
        n = live.count(names)
        cur = live.desk(names)
        for i in range(1, n + 1):
            b = Gtk.Button(label=desktops.display(names, i))
            b.get_style_context().add_class("tv-desk")
            if i == cur:
                b.get_style_context().add_class("current")
            b.connect("clicked", lambda _b, k=i: self._go_desk(k))
            self.desks.pack_start(b, False, False, 0)
        add = Gtk.Button(label="＋ 새 데스크톱")
        add.get_style_context().add_class("tv-desk")
        add.get_style_context().add_class("new")
        add.connect("clicked", lambda _b: self._new_desk())
        self.desks.pack_start(add, False, False, 0)
        self.desks.show_all()

    # ── 조작 ──
    def _select(self, i):
        if 0 <= i < len(self.cards):
            self.index = i
            self._paint()
        return False

    def _paint(self):
        for i, card in enumerate(self.cards):
            ctx = card.get_style_context()
            (ctx.add_class if i == self.index else ctx.remove_class)("selected")

    def _card_click(self, _w, ev, c):
        if ev.button == 2:
            self._close_window(c)
        elif ev.button == 1:
            self._activate(c)
        return True

    def _activate(self, c):
        addr = c.get("address")
        self.close_view()
        if desktops.is_minimized(c) and self.on_restore:
            self.on_restore(addr)
        else:
            self.hypr.dispatch(f"focuswindow address:{addr}")

    def _close_window(self, c):
        self.hypr.dispatch(f"closewindow address:{c.get('address')}")
        GLib.timeout_add(250, lambda: (self.get_visible() and self.refresh(), False)[1])

    def _go_desk(self, i):
        desktops.go(i)
        GLib.timeout_add(150, lambda: (self.refresh(), False)[1])

    def _new_desk(self):
        desktops.new(switch=False)
        GLib.timeout_add(150, lambda: (self.refresh(), False)[1])

    def _bg_click(self, _w, ev):
        if ev.button == 1:
            self.close_view()
        return True

    def _key(self, _w, ev):
        k = ev.keyval
        if k in (Gdk.KEY_Escape, Gdk.KEY_Super_L, Gdk.KEY_Super_R) or (
                k == Gdk.KEY_Tab and ev.state & Gdk.ModifierType.MOD4_MASK):
            self.close_view()
            return True
        if not self.items:
            return False
        cols = self._thumb_size(len(self.items))[0]
        step = {Gdk.KEY_Left: -1, Gdk.KEY_Right: 1, Gdk.KEY_Up: -cols, Gdk.KEY_Down: cols}.get(k)
        if step is not None:
            self._select(max(0, min(len(self.items) - 1, self.index + step)))
            return True
        if k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            self._activate(self.items[self.index])
            return True
        if k == Gdk.KEY_Delete:
            self._close_window(self.items[self.index])
            return True
        return False
