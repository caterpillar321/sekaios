"""웹 브라우저 — 설치된 브라우저 목록 · 기본 브라우저 · 크롬 설치 여부 (설정 › 기본 앱과 시작 메뉴가 함께 쓴다).

예전엔 명령 이름 셋(chromium · google-chrome · firefox-esr)만 PATH 에서 찾아, 스토어(Flathub)로 깐
크롬(com.google.Chrome)은 기본 브라우저 목록에도 없고 "Google Chrome 설치" 안내도 그대로 남았다 (P5405, 2026-12-12).
이제 웹 주소(https)를 연다고 알린 앱(.desktop 의 MimeType)을 모두 본다 — 데비안·Flatpak 어느 쪽이든.
"""
import shutil
import subprocess

import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio  # noqa: E402

WEB_TYPES = ("x-scheme-handler/https", "x-scheme-handler/http", "text/html")

# 크롬의 데스크톱 id (소문자) — 데비안 꾸러미(구글 저장소)·Flathub
CHROME_IDS = ("google-chrome", "google-chrome-beta", "google-chrome-unstable", "com.google.chrome",
              "com.google.chromedev")
CHROME_CMDS = ("google-chrome", "google-chrome-stable", "google-chrome-beta", "google-chrome-unstable")


def _id(app):
    return (app.get_id() or "").removesuffix(".desktop")


def browsers():
    """설치된 웹 브라우저 → [(데스크톱 id, 이름)] (이름 순). 시작 메뉴에 안 보이는 것(NoDisplay)은 뺀다"""
    out, seen = [], set()
    for app in Gio.AppInfo.get_all_for_type(WEB_TYPES[0]):
        aid = _id(app)
        if not aid or aid in seen or not app.should_show():
            continue
        seen.add(aid)
        out.append((aid, app.get_display_name() or aid))
    return sorted(out, key=lambda x: x[1].casefold())


def default_browser():
    """지금 기본 브라우저의 데스크톱 id — 없으면 \"\""""
    app = Gio.AppInfo.get_default_for_type(WEB_TYPES[0], False)
    return _id(app) if app else ""


def set_default_browser(aid):
    """기본 브라우저를 바꾼다 — xdg-settings 가 있으면 그것으로 (웹 주소·HTML 을 함께), 없거나 실패하면 Gio 로"""
    if shutil.which("xdg-settings"):
        try:
            r = subprocess.run(["xdg-settings", "set", "default-web-browser", f"{aid}.desktop"],
                               capture_output=True, timeout=10)
            if r.returncode == 0:
                return True
        except (OSError, subprocess.TimeoutExpired):
            pass
    try:
        app = Gio.DesktopAppInfo.new(f"{aid}.desktop")
    except TypeError:
        app = None
    if app is None:
        return False
    try:
        for t in WEB_TYPES:
            app.set_as_default_for_type(t)
    except Exception:                       # GLib.Error — 설정 파일을 못 쓰는 경우
        return False
    return True


def chrome_installed(app_ids=None):
    """크롬이 깔려 있나 — 명령(데비안 꾸러미) 또는 데스크톱 id(Flathub 포함).
    app_ids: 이미 읽어 둔 데스크톱 id 목록이 있으면 넘긴다 (시작 메뉴)"""
    if any(shutil.which(c) for c in CHROME_CMDS):
        return True
    if app_ids is None:
        app_ids = [_id(a) for a in Gio.AppInfo.get_all()]
    return any(i.lower() in CHROME_IDS for i in app_ids)
