"""창 하나의 작은 그림 — sekai-winshot 을 비동기로 불러 Gtk.Image 에 넣는다 (작업 표시줄 미리보기 · 작업 보기).

sekai-winshot 은 Hyprland(WorldLink)에선 창 주소(16진)로 hyprland-toplevel-export 를,
labwc 등에선 우리 규약이 알린 캡처 식별자(ext:…)로 표준 ext-image-copy-capture 를 쓴다.
가려진 창·다른 데스크톱의 창·최소화한 창도 찍힌다. 도구가 없거나 실패하면 done(None).
"""
import os

import gi
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib  # noqa: E402

from . import dbg

WINSHOT = "/usr/libexec/sekai/sekai-winshot"


def available():
    return os.access(WINSHOT, os.X_OK) and bool(os.environ.get("WAYLAND_DISPLAY"))


def target(addr, hypr=None, client=None):
    """sekai-winshot 첫 인자 — Hyprland 는 창 주소(16진), 그 밖은 캡처 식별자(ext:…)"""
    if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        c = client
        if c is None and hypr is not None:
            c = next((c for c in (hypr.query("clients") or []) if c.get("address") == addr), None)
        if c and c.get("sekaiCaptureId"):
            return "ext:" + c["sekaiCaptureId"]
    return (addr or "").removeprefix("0x")


def capture(tgt, max_w, max_h, done):
    """창 그림을 최대 max_w×max_h 픽셀(비율 유지)로 — 끝나면 done(GdkPixbuf 또는 None)"""
    if not tgt or not available():
        done(None)
        return
    try:
        proc = Gio.Subprocess.new([WINSHOT, tgt, str(int(max_w)), str(int(max_h))],
                                  Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
    except GLib.Error as e:
        dbg("[winshot] 찍기 실패", e)
        done(None)
        return
    proc.communicate_async(None, None, _finished, done)


def _finished(proc, res, done):
    try:
        ok, out, _err = proc.communicate_finish(res)
    except GLib.Error:
        done(None)
        return
    if not ok or not proc.get_successful() or out is None:
        done(None)
        return
    head, _, px = out.get_data().partition(b"\n")
    try:
        magic, w, h = head.split()
        w, h = int(w), int(h)
    except ValueError:
        done(None)
        return
    if magic != b"SWS1" or len(px) != w * h * 4:
        done(None)
        return
    done(GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(px), GdkPixbuf.Colorspace.RGB, True, 8, w, h, w * 4))


def set_image(img, pb, scale):
    """HiDPI(배율 2 이상)면 픽셀 그대로 선명하게 — 아니면 그냥"""
    if scale > 1:
        img.set_from_surface(Gdk.cairo_surface_create_from_pixbuf(pb, scale, None))
    else:
        img.set_from_pixbuf(pb)
