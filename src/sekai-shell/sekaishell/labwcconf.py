"""labwc 설정 만들기 — 시스템 설정(/usr/share/sekai/labwc)에 설정 앱 값(sekaishell.store)을 얹어 ~/.config/sekai/labwc 에 쓴다.

Hyprland 의 ~/.config/hypr/sekai.conf 와 같은 자리. 사용자 폴더는 손으로 고치는 곳이 아니라 만들어지는 결과물이다 —
세션 시작 때(sekai-session: python3 -m sekaishell.labwcconf)와 설정을 저장할 때마다 다시 만들어, 시스템 rc.xml 이
업데이트되면 다음 로그인에 그대로 따라온다. 설정을 바꾸면 labwc 에 다시 읽게 한다(SIGHUP).
    rc.xml            키보드 반복 · 마우스/터치패드(libinput) · 초점 · 둥근 모서리 · 그림자 · 애니메이션
    environment       키보드 배치(XKB_DEFAULT_*) · 커서 테마/크기
    themerc-override  창 테두리 두께·색
    그 밖 파일        시스템 것 그대로 (autostart 등)
"""
import os
import re
import shutil
import signal
import subprocess
import xml.etree.ElementTree as ET

from . import dbg
from .sysutil import atomic_write

SYS_DIR = "/usr/share/sekai/labwc"
SYS_THEME = "/usr/share/themes/Sekai/labwc"     # 단추 모양·크기의 원본 (어두운 모드 색)
THEME_NAME = "Sekai-Session"                     # 만든 테마 — ~/.local/share/themes/<이것>/labwc


def user_dir():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "sekai", "labwc")


def active():
    """labwc 세션인가 (설정 앱·패널이 labwc 아래에서 돈다)"""
    return bool(os.environ.get("LABWC_PID")) and not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")


def _yes(v):
    return "yes" if v else "no"


def _hex(color):
    """Hyprland 색(rgba(rrggbbaa) · rgb(rrggbb) · 0xaarrggbb · #rrggbb) → #rrggbb (labwc themerc)"""
    s = str(color or "").strip().split()[0] if color else ""
    m = re.match(r"rgba?\(([0-9a-fA-F]{6})", s) or re.match(r"#([0-9a-fA-F]{6})", s)
    if m:
        return "#" + m.group(1).lower()
    m = re.match(r"0x[0-9a-fA-F]{2}([0-9a-fA-F]{6})", s)
    return "#" + m.group(1).lower() if m else None


def _child(parent, tag, attrs=None):
    for el in parent.findall(tag):
        if all(el.get(k) == v for k, v in (attrs or {}).items()):
            return el
    el = ET.SubElement(parent, tag, attrs or {})
    el.tail = "\n"
    return el


def _set(parent, path, value, attrs=None):
    """path("a/b") 의 마지막 요소 글자를 value 로 — 없으면 만든다. attrs 는 첫 단계 요소의 속성(device category 등)"""
    parts = path.split("/")
    el = _child(parent, parts[0], attrs)
    for p in parts[1:]:
        el = _child(el, p)
    el.text = str(value)


def build_rc(store, src, theme_ok=False):
    """시스템 rc.xml 글 → 사용자 값을 얹은 글 (주석은 그대로). theme_ok: 모드 테마(build_theme)를 만들었다"""
    root = ET.fromstring(src, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
    i, a, x = store.get("input"), store.get("appearance"), store.get("a11y")
    kb = _child(root, "keyboard")
    _set(kb, "repeatRate", int(i.get("repeat_rate", 25)))
    _set(kb, "repeatDelay", int(i.get("repeat_delay", 600)))
    # 접근성 키 (설정 › 접근성 › 키보드) — 고정 키 · 필터 키(반복 입력 무시·누르고 있어야 입력, ms) · Shift 다섯 번 같은 단축키
    filt = bool(x.get("filter_keys"))
    _set(kb, "sekaiStickyKeys", _yes(x.get("sticky_keys")))
    _set(kb, "sekaiBounceKeys", int(x.get("bounce_ms") or 0) if filt else 0)
    _set(kb, "sekaiSlowKeys", int(x.get("slow_ms") or 0) if filt else 0)
    _set(kb, "sekaiA11yShortcuts", _yes(x.get("a11y_shortcuts", True)))
    try:
        from . import keybinds
        keybinds.labwc_apply(kb, store.get("keybinds"))     # 단축키는 hyprland.conf 목록 하나에서 (설정 › 단축키 반영)
    except Exception as e:
        dbg("[labwcconf] 단축키", e)
    li = _child(root, "libinput")
    _set(li, "device/pointerSpeed", f"{float(i.get('sensitivity', -0.3)):.2f}", {"category": "default"})
    _set(li, "device/accelProfile", "adaptive" if i.get("accel", True) else "flat", {"category": "default"})
    _set(li, "device/naturalScroll", _yes(i.get("natural_scroll")), {"category": "default"})
    _set(li, "device/tap", _yes(i.get("tp_tap", True)), {"category": "touchpad"})
    _set(li, "device/naturalScroll", _yes(i.get("tp_natural_scroll", True)), {"category": "touchpad"})
    _set(li, "device/disableWhileTyping", _yes(i.get("tp_dwt", True)), {"category": "touchpad"})
    # 터치패드 끄기 (Fn 키·설정) — 끄면 터치패드는 커서를 움직이지 않는다
    _set(li, "device/sendEventsMode", "yes" if i.get("tp_enabled", True) else "no", {"category": "touchpad"})
    _set(root, "focus/followMouse", _yes(int(i.get("follow_mouse", 2)) == 1))
    # 그래픽 가속 없이 CPU 로 그리는 중이면(hw-env.sh 가 SEKAI_SOFTWARE_RENDER=1) 흐림·그림자·애니메이션을 끈다 (WorldLink 와 같게)
    soft = bool(os.environ.get("SEKAI_SOFTWARE_RENDER"))
    _set(root, "core/sekaiAnimations", _yes(a.get("animations", True) and not soft))  # 애니메이션 효과 — 다시 읽으면 바로
    # 색 필터 (설정 › 접근성 · Win+Ctrl+C) — 이름 하나, 끄면 none (labwc 0031 + SceneFX 0015, WorldLink screen_shader 와 같은 결과)
    from .store import COLOR_FILTERS
    kind = x.get("color_filter_kind")
    _set(root, "core/sekaiColorFilter", kind if x.get("color_filter") and kind in COLOR_FILTERS else "none")
    # 화면 가장자리 여백 (설정 › 개인 설정) — 최대화·가장자리로 옮기기에서 화면 끝과 띄우는 거리 (WorldLink gaps_out)
    _set(root, "core/gap", max(0, int(a.get("gaps_out", 0) or 0)))
    # 데스크톱 개수·이름 — 설정 › 멀티태스킹 · Win+Ctrl+D/F4 · 작업 보기 (sekaishell/desktops.py 가 저장)
    try:
        from . import desktops
        names = desktops.load()
        dk = _child(root, "desktops")
        dk.set("number", str(len(names)))
        for old in dk.findall("names"):
            dk.remove(old)
        nm = ET.SubElement(dk, "names")
        nm.text = "\n      "
        nm.tail = "\n  "
        for i in range(1, len(names) + 1):
            el = ET.SubElement(nm, "name")
            el.text = desktops.display(names, i)
            el.tail = "\n      " if i < len(names) else "\n    "
    except Exception as e:
        dbg("[labwcconf] 데스크톱", e)
    # 흐림 끄기 — 셸 화면(작업 표시줄·메뉴 등)의 흐림 규칙을 모두 끈다 (WorldLink decoration:blur:enabled false)
    if not a.get("blur", True) or soft:
        for lr in root.iter("layerRule"):
            if lr.get("blur"):
                lr.set("blur", "no")
    # 제목줄 끄기 — WorldLink 처럼 테두리만 남긴다 (labwc SetDecorations border)
    if not a.get("titlebar", True):
        wr = _child(root, "windowRules")
        rule = ET.SubElement(wr, "windowRule", {"identifier": "*"})
        ET.SubElement(rule, "action", {"name": "SetDecorations", "decorations": "border", "forceSSD": "no"})
        rule.tail = "\n  "
    th = _child(root, "theme")
    if theme_ok:
        _set(th, "name", THEME_NAME)
    try:
        from . import theme
        _set(th, "icon", theme.icon_theme(theme.mode_of(a)))
    except Exception as e:
        dbg("[labwcconf] 아이콘 테마", e)
    _set(th, "cornerRadius", int(a.get("rounding", 8)))
    _set(th, "dropShadows", _yes(a.get("shadow", True) and not soft))
    return '<?xml version="1.0"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def build_environment(store, src):
    """시스템 environment 에 사용자 값(키보드 배치·커서·애니메이션)을 덮어쓴다"""
    from .store import CURSOR_THEMES
    i, a, x = store.get("input"), store.get("appearance"), store.get("a11y")
    over = {
        "XKB_DEFAULT_LAYOUT": str(i.get("kb_layout") or "us"),
        "XKB_DEFAULT_VARIANT": str(i.get("kb_variant") or ""),
        "XKB_DEFAULT_OPTIONS": str(i.get("kb_options") or "korean:ralt_hangul,korean:rctrl_hanja"),
        "XCURSOR_SIZE": str(int(a.get("cursor_size", 24))),
        "XCURSOR_THEME": CURSOR_THEMES.get(x.get("cursor_color"), "Sekai-Cursor-White"),
    }
    out, seen = [], set()
    for line in src.splitlines():
        k = line.split("=", 1)[0].strip()
        if "=" in line and not line.lstrip().startswith("#") and k in over:
            out.append(f"{k}={over[k]}")
            seen.add(k)
        else:
            out.append(line)
    out += [f"{k}={v}" for k, v in over.items() if k not in seen and v]
    return "\n".join(out) + "\n"


# 시스템 테마(어두운 모드)에 박힌 색 → 모드·강조색에 맞는 색. 키 이름은 labwc themerc
def theme_colors(store):
    from . import theme
    a = store.get("appearance")
    mode = theme.mode_of(a)
    p = theme.PALETTES[mode]
    tb, fg, bg = p["titlebar_bg"], p["fg"], p["bg"]
    acc = theme.CONTRAST_ACCENT if mode == "contrast" else (a.get("accent") or "#39c5bb")
    mix = theme._mix
    c = {
        "window.active.title.bg.color": tb,
        "window.inactive.title.bg.color": mix(tb, bg, 0.3),
        "window.active.label.text.color": mix(fg, tb, 0.06),
        "window.inactive.label.text.color": mix(fg, tb, 0.45),
        "window.active.button.unpressed.image.color": mix(fg, tb, 0.06),
        "window.inactive.button.unpressed.image.color": mix(fg, tb, 0.45),
        "window.button.hover.bg.color": fg + ("33" if mode == "contrast" else "1a" if mode == "dark" else "14"),
        "window.active.border.color": mix(tb, fg, 0.15),
        "window.inactive.border.color": mix(tb, fg, 0.07),
        "window.active.shadow.color": "#00000066" if mode != "light" else "#00000040",
        "window.inactive.shadow.color": "#00000040" if mode != "light" else "#00000026",
        "menu.items.bg.color": tb,
        "menu.items.text.color": mix(fg, tb, 0.06),
        "menu.items.active.bg.color": acc + "33",
        "menu.items.active.text.color": fg,
        "menu.separator.color": mix(tb, fg, 0.07),
        "menu.border.color": mix(tb, fg, 0.07),
        "osd.bg.color": tb,
        "osd.border.color": mix(tb, fg, 0.07),
        "osd.label.text.color": mix(fg, tb, 0.06),
        "osd.window-switcher.style-classic.item.active.bg.color": acc + "33",
        "osd.window-switcher.style-classic.item.active.border.color": acc,
        "snapping.overlay.region.bg.color": acc + "33",
        "snapping.overlay.region.border.color": acc,
        "snapping.overlay.edge.bg.color": acc + "33",
        "snapping.overlay.edge.border.color": acc,
    }
    if mode == "contrast":
        c["window.active.border.color"], c["window.inactive.border.color"] = "#ffff00", "#ffffff"
    # 제목줄 높이 = 단추 높이 (윈도우 11 단추 46 × 34 비율을 지킨다) — 설정 › 개인 설정
    h = max(24, min(48, int(a.get("titlebar_height", 34) or 34)))
    c["window.button.height"] = str(h)
    c["window.button.width"] = str(round(46 * h / 34))
    return mode, c


def build_theme(store, src_dir=SYS_THEME):
    """시스템 테마를 바탕으로 모드·강조색 테마를 ~/.local/share/themes/Sekai-Session/labwc 에 — 만들었으면 True"""
    if not os.path.isfile(os.path.join(src_dir, "themerc")):
        return False
    mode, c = theme_colors(store)
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    d = os.path.join(base, "themes", THEME_NAME, "labwc")
    os.makedirs(d, exist_ok=True)
    out = []
    with open(os.path.join(src_dir, "themerc"), encoding="utf-8") as f:
        for line in f:
            k = line.split(":", 1)[0].strip()
            out.append(f"{k}: {c[k]}\n" if k in c and not line.lstrip().startswith("#") else line)
    atomic_write(os.path.join(d, "themerc"), "".join(out))
    # 단추 그림 — 모양은 시스템 것 그대로, 글자색·마우스 올림 바탕만 바꾼다 (닫기 올림의 빨강·흰색은 그대로)
    glyph = {"#e6e6ea": c["window.active.button.unpressed.image.color"],
             "#8e8e95": c["window.inactive.button.unpressed.image.color"],
             "#ffffff1a": c["window.button.hover.bg.color"]}
    for name in os.listdir(src_dir):
        if not name.endswith(".svg"):
            continue
        with open(os.path.join(src_dir, name), encoding="utf-8") as f:
            svg = f.read()
        if not name.startswith("close_hover"):
            for old, new in glyph.items():
                svg = svg.replace(f'"{old}"', f'"{new}"')
        atomic_write(os.path.join(d, name), svg)
    return True


def build_themerc_override(store):
    from .store import border_colors
    a = store.get("appearance")
    lines = ["# SekaiOS 설정 앱이 만든다 (sekaishell/labwcconf.py) — 고쳐도 다시 쓰인다",
             # WorldLink 의 2px 반투명 회색 선이 labwc 의 1px 불투명 선과 같아 보인다 — 한 칸 줄여 옮긴다
             f"border.width: {max(0, int(a.get('border_size', 2)) - 1)}"]
    # 테두리 색은 만든 테마(build_theme)가 모드에 맞춰 — 여기선 강조색 테두리만 (WorldLink 의 반투명 회색을
    #   불투명으로 옮기면 #808080 이 되어 너무 밝아, 회색은 모드 색에서 섞어 만든다)
    if a.get("accent_border") and a.get("mode") != "contrast":
        try:
            h = _hex(border_colors(a)[0])
            if h:
                lines.append(f"window.active.border.color: {h}")
        except Exception as e:
            dbg("[labwcconf] 테두리 색", e)
    return "\n".join(lines) + "\n"


def generate(store, sys_dir=SYS_DIR):
    """사용자 labwc 설정 폴더를 새로 만든다 — 시스템 설정이 없으면(labwc 를 안 깐 기기) 아무것도 안 한다"""
    if not os.path.isfile(os.path.join(sys_dir, "rc.xml")):
        return False
    d = user_dir()
    os.makedirs(d, exist_ok=True)
    try:
        theme_ok = build_theme(store)
    except Exception as e:
        dbg("[labwcconf] 테마를 만들지 못해 시스템 테마(Sekai)를 그대로", e)
        theme_ok = False
    for name in os.listdir(sys_dir):
        if name in ("rc.xml", "environment"):
            continue
        p = os.path.join(sys_dir, name)
        if os.path.isfile(p):
            shutil.copyfile(p, os.path.join(d, name))
    try:
        with open(os.path.join(sys_dir, "rc.xml"), encoding="utf-8") as f:
            atomic_write(os.path.join(d, "rc.xml"), build_rc(store, f.read(), theme_ok))
    except (OSError, ET.ParseError) as e:
        dbg("[labwcconf] rc.xml 을 만들지 못해 시스템 것을 그대로", e)
        shutil.copyfile(os.path.join(sys_dir, "rc.xml"), os.path.join(d, "rc.xml"))
    env_src = ""
    if os.path.isfile(os.path.join(sys_dir, "environment")):
        with open(os.path.join(sys_dir, "environment"), encoding="utf-8") as f:
            env_src = f.read()
    atomic_write(os.path.join(d, "environment"), build_environment(store, env_src))
    atomic_write(os.path.join(d, "themerc-override"), build_themerc_override(store))
    return True


def reconfigure():
    """labwc 에 설정을 다시 읽게 (labwc --reconfigure 와 같은 SIGHUP)"""
    pid = os.environ.get("LABWC_PID")
    pids = [pid] if pid and pid.isdigit() else subprocess.run(
        ["pgrep", "-u", str(os.getuid()), "-x", "labwc"], capture_output=True, text=True).stdout.split()
    for p in pids:
        try:
            os.kill(int(p), signal.SIGHUP)
        except (OSError, ValueError):
            pass


def main():
    from .store import Store
    if generate(Store()):
        dbg("[labwcconf] 만듦", user_dir())


if __name__ == "__main__":
    main()
