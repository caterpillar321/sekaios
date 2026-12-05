#!/usr/bin/env python3
"""SekaiOS — labwc 시제품: 설정 앱에 저장된 디스플레이 설정(settings.json 의 display)을 wlroots 합성기에 적용한다.

WorldLink 에선 설정 앱이 hyprland 의 monitor 줄로 적용했다. labwc 는 표준 규약(wlr-output-management)을 쓰므로
wlr-randr 로 같은 값을 준다. 로그인할 때 autostart 가 부른다 (모니터를 꽂고 뺄 때는 아직 — 시제품).
  display = {"desc:<제조사 모델 일련번호>" 또는 "<커넥터 이름>": {"mode": "WxH@R", "position": "XxY", "scale": S,
             "transform": N, "disabled": bool}}
"""
import json
import os
import re
import subprocess
import sys


def outputs():
    """wlr-randr 출력 → [(커넥터, 설명, [모드 문자열…])]"""
    out = subprocess.run(["wlr-randr"], capture_output=True, text=True).stdout
    res, cur = [], None
    for line in out.splitlines():
        m = re.match(r'^(\S+) "(.*)"$', line)
        if m:
            name, desc = m.group(1), m.group(2)
            desc = re.sub(r"\s*\(%s\)$" % re.escape(name), "", desc)
            cur = (name, desc, [])
            res.append(cur)
            continue
        m = re.match(r"^\s+(\d+x\d+) px, ([\d.]+) Hz", line)
        if m and cur:
            cur[2].append((m.group(1), float(m.group(2))))
    return res


def closest_mode(modes, want):
    m = re.match(r"(\d+x\d+)@([\d.]+)", want or "")
    if not m:
        return None
    size, hz = m.group(1), float(m.group(2))
    same = [x for x in modes if x[0] == size]
    if not same:
        return None
    best = min(same, key=lambda x: abs(x[1] - hz))
    return f"{best[0]}@{best[1]:.3f}Hz"


def main():
    try:
        with open(os.path.expanduser("~/.config/sekai/settings.json")) as f:
            disp = json.load(f).get("display") or {}
    except (OSError, ValueError):
        disp = {}
    if not disp:
        return 0
    cmd = ["wlr-randr"]
    for name, desc, modes in outputs():
        conf = disp.get("desc:" + desc) or disp.get(name)
        if not conf:
            continue
        cmd += ["--output", name]
        if conf.get("disabled"):
            cmd += ["--off"]
            continue
        cmd += ["--on"]
        mode = closest_mode(modes, conf.get("mode"))
        if mode:
            cmd += ["--mode", mode]
        pos = re.match(r"(-?\d+)x(-?\d+)", str(conf.get("position") or ""))
        if pos:
            cmd += ["--pos", f"{pos.group(1)},{pos.group(2)}"]
        if conf.get("scale"):
            cmd += ["--scale", str(conf["scale"])]
        if conf.get("transform"):
            cmd += ["--transform", {1: "90", 2: "180", 3: "270", 4: "flipped", 5: "flipped-90",
                                    6: "flipped-180", 7: "flipped-270"}.get(int(conf["transform"]), "normal")]
    if len(cmd) == 1:
        return 0
    print(" ".join(cmd), file=sys.stderr)
    return subprocess.run(cmd).returncode


if __name__ == "__main__":
    sys.exit(main())
