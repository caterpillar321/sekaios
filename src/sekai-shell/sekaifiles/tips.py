"""파일 탐색기 — 마우스를 올려 두면 뜨는 정보 풍선 (윈도우 탐색기처럼). 폴더 화면 · 홈 · 내 PC · 왼쪽 창이 함께 쓴다.

파일: 이름 · 항목 종류 · 크기 · 수정한 날짜 (· 위치)
폴더: 이름 · 항목 종류 · 수정한 날짜 · 안에 든 폴더와 파일의 수와 이름 몇 개
    폴더 안은 작업 스레드가 읽는다 — 느린 곳(네트워크·잠든 디스크)에서 화면이 멈추지 않게. 읽는 동안은 아는 것만 보이고,
    다 읽으면 떠 있는 풍선이 그 자리에서 채워진다.
"""
import os
import threading
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from .common import dbg, fmt_date, fmt_size, natural, type_desc  # noqa: E402

KEEP = 5.0              # 초 — 이보다 오래된 것은 다시 읽는다 (그동안은 전 것을 보인다)
SCAN_MAX = 20000        # 더 많으면 "이상"
NAMES = 3               # 이름은 이만큼만
NAME_LEN = 28

_facts = {}             # 경로 → (읽은 때, [줄])
_reading = set()


def _some(kind, names, more):
    names.sort(key=natural)
    shown = [n if len(n) <= NAME_LEN else n[:NAME_LEN - 1] + "…" for n in names[:NAMES]]
    return f"{kind} {len(names):,}개{' 이상' if more else ''}: {', '.join(shown)}{' …' if len(names) > NAMES else ''}"


def _read(path):
    lines = []
    try:
        lines.append(f"수정한 날짜: {fmt_date(os.stat(path).st_mtime)}")
        dirs, files, more = [], [], False
        with os.scandir(path) as it:
            for e in it:
                if e.name.startswith("."):
                    continue                        # 숨긴 항목은 세지 않는다
                name = GLib.filename_display_name(e.name).replace("\n", " ")
                (dirs if e.is_dir() else files).append(name)
                if len(dirs) + len(files) >= SCAN_MAX:
                    more = True
                    break
        if dirs:
            lines.append(_some("폴더", dirs, more))
        if files:
            lines.append(_some("파일", files, more))
        if not dirs and not files:
            lines.append("비어 있음")
    except PermissionError:
        lines.append("내용을 볼 권한이 없습니다")
    except OSError:
        pass
    return lines


def folder_lines(path, widget):
    """폴더의 줄들 — 아직 모르면 [] 를 주고, 읽은 뒤 widget 의 풍선을 다시 그리게 한다"""
    got = _facts.get(path)
    if (got is None or time.monotonic() - got[0] > KEEP) and path not in _reading:
        _reading.add(path)

        def done(lines):
            _reading.discard(path)
            if len(_facts) > 500:
                _facts.clear()
            _facts[path] = (time.monotonic(), lines)
            if widget.get_mapped() and (got is None or got[1] != lines):
                widget.trigger_tooltip_query()
            return False
        threading.Thread(target=lambda: GLib.idle_add(done, _read(path)), daemon=True,
                         name="sekai-files-tip").start()
    return got[1] if got else []


def folder_text(name, path, widget):
    """홈의 즐겨찾기 · 왼쪽 창 — 어디 있는 폴더인지도 (이름만으로는 모른다)"""
    return "\n".join([name, "항목 종류: 파일 폴더"] + folder_lines(path, widget) +
                     [f"위치: {GLib.filename_display_name(path)}"])


def file_text(e, where=False):
    """Entry → 풍선 글 (where: 어느 폴더에 있는지도 — 홈의 최근 항목처럼 여러 곳의 것이 섞인 목록)"""
    lines = [e.name, f"항목 종류: {type_desc(e.ctype, e.is_dir, e.name)}"]
    if not e.is_dir:
        lines.append(f"크기: {fmt_size(e.size)}")
    if e.mtime:
        lines.append(f"수정한 날짜: {fmt_date(e.mtime)}")
    if where and e.loc:
        lines.append(f"위치: {e.loc}")
    return "\n".join(lines)


def show(tip, text):
    tip.set_text(text)
    dbg("풍선", text.replace("\n", " | "))      # 풍선은 접근성 정보에 없다 — 시험(MafuyuMom)은 이 기록을 본다


def on_tile(widget, text):
    """widget 에 풍선을 단다 — text() 를 뜰 때마다 부른다 (빈 글이면 안 뜬다)"""
    def query(_w, _x, _y, keyboard, tip):
        s = "" if keyboard else text()
        show(tip, s)
        return bool(s)
    widget.set_has_tooltip(True)
    widget.connect("query-tooltip", query)


def hover_tiles(fb):
    """FlowBox 의 칸에 '마우스 올림' 표시 — GTK 는 ListBox 와 달리 FlowBox 의 칸에는 이 상태를 주지 않아, 모양(:hover)이
    있어도 아무 일이 없었다 (2026-12-27 사용자)"""
    now = [None]

    def move(child):
        if now[0] is child:
            return
        if now[0] is not None and now[0].get_parent() is fb:        # 목록을 새로 채우면 옛 칸은 이미 없다
            now[0].unset_state_flags(Gtk.StateFlags.PRELIGHT)
        now[0] = child
        if child is not None:
            child.set_state_flags(Gtk.StateFlags.PRELIGHT, False)

    def at(_w, ev):
        move(fb.get_child_at_pos(int(ev.x), int(ev.y)))
        return False

    def leave(_w, ev):
        move(None)
        return False
    fb.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
    fb.connect("motion-notify-event", at)
    fb.connect("enter-notify-event", at)
    fb.connect("leave-notify-event", leave)
