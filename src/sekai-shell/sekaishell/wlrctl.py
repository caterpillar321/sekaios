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


def _connector(name, outs=None):
    """"desc:…" 또는 커넥터 이름 → 커넥터 이름"""
    if not name.startswith("desc:"):
        return name
    want = name[5:].strip()
    for o in (outs if outs is not None else _randr_json()):
        if _desc(o) == want or _desc(o).startswith(want):
            return o.get("name")
    return None


def _mode_arg(name, mode, outs=None):
    """"WxH@R" (Hyprland 의 모드) → wlr-randr 가 아는 가장 가까운 모드. preferred·highrr 등은 None"""
    m = re.match(r"(\d+)x(\d+)(?:@([\d.]+))?", mode or "")
    if not m:
        return None
    w, h = int(m.group(1)), int(m.group(2))
    hz = float(m.group(3)) if m.group(3) else None
    for o in (outs if outs is not None else _randr_json()):
        if o.get("name") != name:
            continue
        same = [x for x in o.get("modes", []) if x["width"] == w and x["height"] == h]
        if not same:
            return None
        best = min(same, key=lambda x: abs(x["refresh"] - hz)) if hz else max(same, key=lambda x: x["refresh"])
        return f"{w}x{h}@{best['refresh']:.3f}Hz"
    return None


def _output_args(value, outs):
    """monitor 줄 하나 → wlr-randr 의 "--output 이름 …" 인자. 모르는 출력이면 None"""
    parts = [p.strip() for p in str(value).split(",")]
    if not parts or not parts[0]:
        return None
    name = _connector(parts[0], outs)
    if not name:
        return None
    cmd = ["--output", name]
    if len(parts) > 1 and parts[1] == "disable":
        return cmd + ["--off"]
    cmd.append("--on")
    mode = _mode_arg(name, parts[1] if len(parts) > 1 else "", outs)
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
    # 방향이 없으면 가로(normal) — Hyprland 의 monitor 줄과 같은 뜻. wlr-randr 는 빠진 값을 지금 그대로 두어,
    #   세로로 돌린 모니터를 가로로 되돌리면(transform 을 안 적는다) 영영 세로였다 (메인 PC, 2026-12-15)
    tr = "normal"
    for k, v in zip(rest[0::2], rest[1::2]):
        if k == "transform" and v.isdigit() and int(v) < len(TRANSFORMS):
            tr = TRANSFORMS[int(v)]
        elif k == "vrr":
            cmd += ["--adaptive-sync", "enabled" if v not in ("0", "") else "disabled"]
    return cmd + ["--transform", tr]


def _already(args, outs):
    """wlr-randr 인자(--output 이름 …)가 모두 지금 상태와 같은가 — WorldLink 가 켤 때부터 저장된 설정으로 켜므로
    (WORLDLINK_OUTPUTS) 로그인 때는 대개 같다. 같으면 보내지 않는다: 화면 설정을 다시 거는 것만으로 모니터가 깜박일 수 있다"""
    by = {o.get("name"): o for o in outs}
    o, i = None, 0
    while i < len(args):
        k = args[i]
        v = args[i + 1] if i + 1 < len(args) else ""
        i += 1 if k in ("--on", "--off") else 2
        if k == "--output":
            o = by.get(v)
            if o is None:
                return False
        elif k in ("--on", "--off"):
            if bool(o.get("enabled")) != (k == "--on"):
                return False
        elif k == "--mode":
            cur = next((m for m in o.get("modes", []) if m.get("current")), None)
            if not cur or v != f"{cur['width']}x{cur['height']}@{cur['refresh']:.3f}Hz":
                return False
        elif k == "--pos":
            p = o.get("position") or {}
            if v != f"{p.get('x')},{p.get('y')}":
                return False
        elif k == "--scale":
            if abs(float(v) - float(o.get("scale") or 0)) > 0.005:      # 규약이 배율을 1/256 단위로 깎는다
                return False
        elif k == "--transform":
            if v != (o.get("transform") or "normal"):
                return False
        elif k == "--adaptive-sync":
            if (v == "enabled") != bool(o.get("adaptive_sync")):
                return False
        else:
            return False
    return True


def _log(line):
    """화면 배치 적용 기록 — ~/.local/state/sekai/display.log (64KB 넘으면 새로). 로그인 때 배치가 어긋나면 이것으로 본다"""
    try:
        import os
        import time
        d = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "sekai")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, "display.log")
        mode = "w" if os.path.exists(path) and os.path.getsize(path) > 64 * 1024 else "a"
        with open(path, mode, encoding="utf-8") as f:
            f.write(time.strftime("%m-%d %H:%M:%S ") + line + "\n")
    except OSError:
        pass


def center_cursor(name=None):
    """커서를 출력 name(없으면 첫 출력)의 가운데로 — 로그인·로그인 화면에서 배치를 적용한 직후 한 번
    (우리 규약 6판 warp_cursor, sekai-hyprctl). 반환: 옮겼는지"""
    import struct
    mons = monitors()
    m = next((x for x in mons if x.get("name") == name), None) or (mons[0] if mons else None)
    if m is None or not shutil.which("sekai-hyprctl"):
        return False
    f32 = lambda v: struct.unpack("f", struct.pack("f", v))[0]   # noqa: E731 — 합성기와 같은 32비트 계산
    s = f32(round((m.get("scale") or 1.0) * 120) / 120)
    w, h = m.get("width", 0), m.get("height", 0)
    if int(m.get("transform", 0)) % 2:
        w, h = h, w
    x = m.get("x", 0) + int(f32(w / s)) // 2
    y = m.get("y", 0) + int(f32(h / s)) // 2
    try:
        ok = subprocess.run(["sekai-hyprctl", "dispatch", "movecursor", f"{x} {y}"],
                            capture_output=True, timeout=10).returncode == 0
    except Exception:
        ok = False
    _log(f"커서 → {m.get('name')} 가운데 ({x},{y}) {'ok' if ok else '실패'}")
    return ok


def keyword_monitors(values):
    """monitor 줄 여럿을 wlr-randr 한 번(설정 하나)으로 — 모니터마다 따로 보내면 중간 상태에서 위치가 안 정해진 출력을
    wlroots 가 맨 오른쪽에 자동으로 붙이고, 로그인 직후처럼 출력이 바뀌는 중이면 한 명령이 취소되어 그대로 남았다
    (세로 모니터가 왼쪽 대신 오른쪽, 메인 PC 2026-12-15). 합성기가 취소하면(규약: 상태가 바뀌었으니 새로 받아 다시)
    목록을 새로 읽어 다시 보낸다. 반환: 성공 여부"""
    if not shutil.which("wlr-randr"):
        return False
    for attempt in range(3):
        outs = _randr_json()
        args = []
        for v in values:
            a = _output_args(v, outs)
            if a:
                args += a
        if not args:
            _log(f"적용할 출력 없음 (지금 출력: {[o.get('name') for o in outs]}) ← {values}")
            return False
        if _already(args, outs):
            _log(f"[{attempt + 1}] 이미 그 설정 — 보내지 않음 · {' '.join(args)}")
            return True
        try:
            r = subprocess.run(["wlr-randr"] + args, capture_output=True, text=True, timeout=10)
            _log(f"[{attempt + 1}] 출력 {[o.get('name') for o in outs]} · {' '.join(args)} → {r.returncode}"
                 + (f" {r.stderr.strip()[:120]}" if r.returncode else ""))
            if r.returncode == 0:
                return True
        except Exception as e:
            _log(f"[{attempt + 1}] wlr-randr 실패 {e}")
        if attempt < 2:
            import time
            time.sleep(0.3)
    return False


def keyword_monitor(value):
    return keyword_monitors([value])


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
    """Hyprland 의 "monitor = …" 줄들(로그인 화면이 쓰는 사용자 디스플레이 배치)을 wlr-randr 한 번으로 — 적용한 줄 수"""
    vals = [line.split("=", 1)[1].strip() for line in (text or "").splitlines()
            if line.strip().startswith("monitor") and "=" in line]
    return len(vals) if vals and keyword_monitors(vals) else 0


if __name__ == "__main__":
    # python3 -m sekaishell.wlrctl monitors <파일> — labwc 로그인 화면의 autostart 가 부른다
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "monitors":
        try:
            with open(sys.argv[2], encoding="utf-8") as f:
                text = f.read()
        except OSError:
            text = ""
        apply_monitor_lines(text)
        # 커서는 배치를 적용한 직후 주 디스플레이 가운데로 한 번 (앱이 뜨기 전 — 뒤늦게 옮기면 튄다)
        prim = next((ln.split("=", 1)[1].strip() for ln in text.splitlines()
                     if ln.strip().startswith("cursor:default_monitor")), None)
        center_cursor(prim)
