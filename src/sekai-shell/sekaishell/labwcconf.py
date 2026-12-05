"""labwc 설정 만들기 — 시스템 설정(/usr/share/sekai/labwc)에 설정 앱 값(sekaishell.store)을 얹어 ~/.config/sekai/labwc 에 쓴다.

Hyprland 의 ~/.config/hypr/sekai.conf 와 같은 자리. 사용자 폴더는 손으로 고치는 곳이 아니라 만들어지는 결과물이다 —
세션 시작 때(sekai-session: python3 -m sekaishell.labwcconf)와 설정을 저장할 때마다 다시 만들어, 시스템 rc.xml 이
업데이트되면 다음 로그인에 그대로 따라온다. 설정을 바꾸면 labwc 에 다시 읽게 한다(SIGHUP).
    rc.xml            키보드 반복 · 마우스/터치패드(libinput) · 초점 · 둥근 모서리 · 그림자
    environment       키보드 배치(XKB_DEFAULT_*) · 커서 테마/크기 · 애니메이션 끄기(SEKAI_ANIM, 다음 로그인)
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


def build_rc(store, src):
    """시스템 rc.xml 글 → 사용자 값을 얹은 글 (주석은 그대로)"""
    root = ET.fromstring(src, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
    i, a = store.get("input"), store.get("appearance")
    kb = _child(root, "keyboard")
    _set(kb, "repeatRate", int(i.get("repeat_rate", 25)))
    _set(kb, "repeatDelay", int(i.get("repeat_delay", 600)))
    try:
        from . import keybinds
        keybinds.labwc_remap(kb, store.get("keybinds"))     # 설정 › 단축키 (바꾼 키·끈 키·사용자 지정)
    except Exception as e:
        dbg("[labwcconf] 단축키", e)
    li = _child(root, "libinput")
    _set(li, "device/pointerSpeed", f"{float(i.get('sensitivity', -0.3)):.2f}", {"category": "default"})
    _set(li, "device/accelProfile", "adaptive" if i.get("accel", True) else "flat", {"category": "default"})
    _set(li, "device/naturalScroll", _yes(i.get("natural_scroll")), {"category": "default"})
    _set(li, "device/tap", _yes(i.get("tp_tap", True)), {"category": "touchpad"})
    _set(li, "device/naturalScroll", _yes(i.get("tp_natural_scroll", True)), {"category": "touchpad"})
    _set(li, "device/disableWhileTyping", _yes(i.get("tp_dwt", True)), {"category": "touchpad"})
    _set(root, "focus/followMouse", _yes(int(i.get("follow_mouse", 2)) == 1))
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
    th = _child(root, "theme")
    _set(th, "cornerRadius", int(a.get("rounding", 8)))
    _set(th, "dropShadows", _yes(a.get("shadow", True)))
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
    if not a.get("animations", True):
        over["SEKAI_ANIM"] = "0"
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


def build_themerc_override(store):
    from .store import border_colors
    a = store.get("appearance")
    lines = ["# SekaiOS 설정 앱이 만든다 (sekaishell/labwcconf.py) — 고쳐도 다시 쓰인다",
             # WorldLink 의 2px 반투명 회색 선이 labwc 의 1px 불투명 선과 같아 보인다 — 한 칸 줄여 옮긴다
             f"border.width: {max(0, int(a.get('border_size', 2)) - 1)}"]
    # 색은 강조색 테두리·고대비일 때만 덮는다 — 평소 회색은 WorldLink 의 반투명 회색이 어두운 바탕에서 보이는 색으로
    #   테마(themerc)가 이미 맞춰 두었다 (반투명을 불투명으로 옮기면 #808080 이 되어 너무 밝다)
    if a.get("mode") == "contrast":
        lines += ["window.active.border.color: #ffff00", "window.inactive.border.color: #ffffff"]
    elif a.get("accent_border"):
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
    for name in os.listdir(sys_dir):
        if name in ("rc.xml", "environment"):
            continue
        p = os.path.join(sys_dir, name)
        if os.path.isfile(p):
            shutil.copyfile(p, os.path.join(d, name))
    try:
        with open(os.path.join(sys_dir, "rc.xml"), encoding="utf-8") as f:
            atomic_write(os.path.join(d, "rc.xml"), build_rc(store, f.read()))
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
