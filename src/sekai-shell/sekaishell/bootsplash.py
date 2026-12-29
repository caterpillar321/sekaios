"""로그인 화면(처음 설정 포함)이 화면에 나온 것을 알린다 — plymouth-handoff 가 이 표시를 보고 부팅 화면(Plymouth)을 끝낸다.

예전엔 Hyprland 의 소켓을 기다렸다. 합성기가 WorldLink(labwc)로 바뀐 뒤로는 그 소켓이 없어 늘 30초를 꽉 채웠고,
그 뒤에 뜨는 sekai-drm-hold(로그인 → 바탕화면 사이 콘솔 화면 방지)도 그만큼 늦었다 (2026-12-29).
"""
import os

SHOWN = "/run/sekai-greeter/shown"


def announce(win):
    """win 의 첫 화면이 그려진 직후 한 번"""
    def painted(clock, *_):
        clock.disconnect(hid[0])
        try:
            fd = os.open(SHOWN, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644)
            os.close(fd)
        except OSError:
            pass                                     # 로그인 화면 계정이 아니면(시험·라이브) 쓸 수 없다 — 그냥 둔다

    hid = [0]

    def mapped(w, *_):
        w.disconnect(mid)
        clock = w.get_frame_clock()
        if clock is not None:
            hid[0] = clock.connect("after-paint", painted)
            w.queue_draw()

    mid = win.connect_after("map", mapped)
