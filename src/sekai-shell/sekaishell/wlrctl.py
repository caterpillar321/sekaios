"""hyprctl 흉내 — Hyprland 가 아닌 wlroots 합성기(labwc 시제품)에서 설정 앱 등이 쓰는 hyprctl 을 표준 도구로 대신한다.

sysutil.hyprctl·keyword 가 Hyprland 밖이면 여기로 온다 (docs/design/labwc-prototype.md §5).
  monitors [all]           → wlr-randr --json 을 hyprctl -j monitors 와 같은 모양으로
  keyword monitor <줄>      → wlr-randr 명령으로 ("이름, 모드, 위치, 배율[, transform, N][, vrr, V]" / "이름, disable")
  그 밖                     → 아직 없음 (빈 값) — 창·데스크톱은 sekaishell.wlr.WlrHypr 가 표준 규약으로
"""
import json
import re
import shutil
import subprocess

TRANSFORMS = ["normal", "90", "180", "270", "flipped", "flipped-90", "flipped-180", "flipped-270"]


def active():
    """Hyprland 가 아니고 웨이랜드 세션이면 True"""
    import os
    return (not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") and bool(os.environ.get("WAYLAND_DISPLAY"))
            and os.environ.get("XDG_SESSION_TYPE") != "x11")


def _randr_json():
    if not shutil.which("wlr-randr"):          # labwc 세션에서만 쓰는 선택 도구
        return []
    try:
        out = subprocess.run(["wlr-randr", "--json"], capture_output=True, text=True, timeout=5).stdout
        return json.loads(out or "[]")
    except Exception:
        return []


def _desc(o):
    """Hyprland 의 description 과 같은 꼴: "제조사 모델 일련번호" (커넥터 이름 꼬리 없이)"""
    d = re.sub(r"\s*\(%s\)$" % re.escape(o.get("name", "")), "", o.get("description") or "")
    return d or " ".join(x for x in (o.get("make"), o.get("model"), o.get("serial")) if x)


def monitors(include_disabled=False):
    res = []
    for i, o in enumerate(_randr_json()):
        if not o.get("enabled") and not include_disabled:
            continue
        cur = next((m for m in o.get("modes", []) if m.get("current")), None) \
            or next((m for m in o.get("modes", []) if m.get("preferred")), None) or {}
        pos = o.get("position") or {}
        modes = []
        for m in o.get("modes", []):
            s = f"{m['width']}x{m['height']}@{m['refresh']:.2f}Hz"
            if s not in modes:
                modes.append(s)
        tr = o.get("transform") or "normal"
        res.append({
            "id": i, "name": o.get("name"), "description": _desc(o),
            "make": o.get("make") or "", "model": o.get("model") or "", "serial": o.get("serial") or "",
            "width": cur.get("width", 0), "height": cur.get("height", 0),
            "refreshRate": float(cur.get("refresh", 0.0)),
            "x": int(pos.get("x", 0)), "y": int(pos.get("y", 0)),
            "scale": float(o.get("scale") or 1.0),
            "transform": TRANSFORMS.index(tr) if tr in TRANSFORMS else 0,
            "disabled": not o.get("enabled"), "focused": i == 0,
            "vrr": bool(o.get("adaptive_sync")),
            "availableModes": modes,
            "activeWorkspace": {"id": 1, "name": "1"}, "reserved": [0, 0, 0, 0],
        })
    return res


def _connector(name):
    """"desc:…" 또는 커넥터 이름 → 커넥터 이름"""
    if not name.startswith("desc:"):
        return name
    want = name[5:].strip()
    for o in _randr_json():
        if _desc(o) == want or _desc(o).startswith(want):
            return o.get("name")
    return None


def _mode_arg(name, mode):
    """"WxH@R" (Hyprland 의 모드) → wlr-randr 가 아는 가장 가까운 모드. preferred·highrr 등은 None"""
    m = re.match(r"(\d+)x(\d+)(?:@([\d.]+))?", mode or "")
    if not m:
        return None
    w, h = int(m.group(1)), int(m.group(2))
    hz = float(m.group(3)) if m.group(3) else None
    for o in _randr_json():
        if o.get("name") != name:
            continue
        same = [x for x in o.get("modes", []) if x["width"] == w and x["height"] == h]
        if not same:
            return None
        best = min(same, key=lambda x: abs(x["refresh"] - hz)) if hz else max(same, key=lambda x: x["refresh"])
        return f"{w}x{h}@{best['refresh']:.3f}Hz"
    return None


def keyword_monitor(value):
    parts = [p.strip() for p in str(value).split(",")]
    if not parts or not parts[0]:
        return False
    name = _connector(parts[0])
    if not name or not shutil.which("wlr-randr"):
        return False
    cmd = ["wlr-randr", "--output", name]
    if len(parts) > 1 and parts[1] == "disable":
        cmd.append("--off")
    else:
        cmd.append("--on")
        mode = _mode_arg(name, parts[1] if len(parts) > 1 else "")
        if mode:
            cmd += ["--mode", mode]
        if len(parts) > 2:
            p = re.match(r"(-?\d+)x(-?\d+)", parts[2])
            if p:
                cmd += ["--pos", f"{p.group(1)},{p.group(2)}"]
        if len(parts) > 3:
            try:
                cmd += ["--scale", str(float(parts[3]))]
            except ValueError:
                pass                                   # auto
        rest = parts[4:]
        for k, v in zip(rest[0::2], rest[1::2]):
            if k == "transform" and v.isdigit() and int(v) < len(TRANSFORMS):
                cmd += ["--transform", TRANSFORMS[int(v)]]
            elif k == "vrr":
                cmd += ["--adaptive-sync", "enabled" if v not in ("0", "") else "disabled"]
    try:
        return subprocess.run(cmd, capture_output=True, timeout=10).returncode == 0
    except Exception:
        return False


def hyprctl(args, js=False):
    """sysutil.hyprctl 의 대신 — args 는 문자열 목록"""
    if not args:
        return None if js else ""
    if args[0] == "monitors":
        r = monitors(include_disabled="all" in args[1:])
        return r if js else "\n".join(f"Monitor {m['name']} (ID {m['id']}):" for m in r)
    if args[0] == "keyword" and len(args) >= 3 and args[1] == "monitor":
        return "ok" if keyword_monitor(" ".join(args[2:])) else "error"
    return None if js else ""


def apply_monitor_lines(text):
    """Hyprland 의 "monitor = …" 줄들(로그인 화면이 쓰는 사용자 디스플레이 배치)을 wlr-randr 로 — 적용한 줄 수"""
    n = 0
    for line in (text or "").splitlines():
        line = line.strip()
        if line.startswith("monitor") and "=" in line and keyword_monitor(line.split("=", 1)[1].strip()):
            n += 1
    return n


if __name__ == "__main__":
    # python3 -m sekaishell.wlrctl monitors <파일> — labwc 로그인 화면의 autostart 가 부른다
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "monitors":
        try:
            with open(sys.argv[2], encoding="utf-8") as f:
                apply_monitor_lines(f.read())
        except OSError:
            pass
