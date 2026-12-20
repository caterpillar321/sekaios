#!/usr/bin/env python3
# SekaiOS 저장소가 데비안 패키지를 새 판으로 덮어써서, 데비안의 형제 패키지(-dev·도구 등)나 흔한 개발 묶음이
#   "Depends: libfoo (= 데비안 판)" 때문에 설치 불가가 되지 않았는지 검사한다.
#
#   2026-12-20: libdrm·pixman·wayland·xkbcommon·plymouth 의 실행용만 새 판으로 실어, libdrm-dev 부터
#   libgtk-3/4-dev · libcairo2-dev · libsdl2-dev · libva-dev · mesa-common-dev 까지 26개가 설치 불가였다.
#
#   SekaiOS 가 깔린 PC(우리 저장소 + trixie + trixie-backports 가 apt 에 있는 곳)에서 root 없이 돌린다 — 모의 설치만 한다:
#       scp scripts/check-dev-installable.py sekai-main:/tmp/ && ssh sekai-main python3 /tmp/check-dev-installable.py
#   막힌 것이 있으면 종료 코드 1.
import glob
import re
import subprocess
import sys

OURS = "caterpillar321.github.io_sekaios-apt"
# 덮어쓰기와 상관없이 늘 설치돼야 하는 흔한 개발 묶음
COMMON = """build-essential meson cmake pkg-config libgtk-3-dev libgtk-4-dev libadwaita-1-dev qt6-base-dev
libsdl2-dev libsdl3-dev libsdl2-image-dev libglfw3-dev libva-dev libegl-dev libgl-dev libgles-dev libvulkan-dev
libgbm-dev mesa-common-dev libinput-dev libx11-dev libcairo2-dev libpango1.0-dev libwebkit2gtk-4.1-dev
libvte-2.91-gtk4-dev libgstreamer-plugins-base1.0-dev libgstreamer-plugins-bad1.0-dev libavcodec-dev libmpv-dev
libxml2-dev wayland-protocols libwlroots-0.18-dev libhidapi-dev""".split()
# 막혀 있는 게 맞는 것 — 이유를 꼭 적는다
KNOWN = {
    # 우리 hyprland 는 worldlink-legacy(Hyprland 0.50 포크)로 옮겨 주는 빈 전환 패키지. 헤더·hyprland.pc 는 worldlink-legacy 에
    #   이미 있다(플러그인 빌드용). 백포트의 hyprland-dev 0.55 는 판이 다른 Hyprland 용이고 같은 /usr/include/hyprland 를 덮어쓴다
    "hyprland-dev": "worldlink-legacy 에 헤더가 있음 — 데비안 0.55 용은 맞지 않음",
}


def blocks(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        for blk in f.read().split("\n\n"):
            m = re.search(r"^Package: (\S+)", blk, re.M)
            if m:
                s = re.search(r"^Source: (\S+)", blk, re.M)
                yield m.group(1), (s.group(1) if s else m.group(1))


lists = glob.glob("/var/lib/apt/lists/*_binary-amd64_Packages") + glob.glob("/var/lib/apt/lists/*_binary-all_Packages")
ours = [f for f in lists if OURS in f]
debian = [f for f in lists if OURS not in f]
if not ours:
    sys.exit("E: apt 목록에 SekaiOS 저장소가 없다 — SekaiOS 가 깔린 PC 에서 돌릴 것")

our_pkgs = {p for f in ours for p, _ in blocks(f)}
# 데비안에도 같은 이름이 있는 우리 패키지 = 덮어쓰기. 그 소스가 만드는 데비안 패키지 전부가 검사 대상
deb_src = {}
for f in debian:
    for p, s in blocks(f):
        deb_src.setdefault(p, s)
override_srcs = {deb_src[p] for p in our_pkgs if p in deb_src}
siblings = {p for p, s in deb_src.items() if s in override_srcs}
names = sorted(siblings | set(COMMON))
print(f"덮어쓰는 데비안 소스 {len(override_srcs)}개: {' '.join(sorted(override_srcs))}")

bad = []
for n in names:
    if n not in deb_src and n not in our_pkgs:
        continue  # 데비안에 없는 이름(예: 아직 안 들어온 판) — 검사할 것이 없다
    r = subprocess.run(["apt-get", "install", "-s", "--no-install-recommends", n],
                       capture_output=True, text=True, env={"LANG": "C", "PATH": "/usr/bin:/bin"})
    if r.returncode != 0:
        why = sorted(set(re.findall(r"Depends: (\S+ \([=<>]+ [^)]+\)) but", r.stdout + r.stderr)))
        bad.append((n, deb_src.get(n, "?"), why[:4] or [(r.stdout + r.stderr).strip().splitlines()[-1]]))

known = [b for b in bad if b[0] in KNOWN]
bad = [b for b in bad if b[0] not in KNOWN]
print(f"검사 {len(names)}개, 막힘 {len(bad)}개" + (f" (알려진 예외 {len(known)}개 따로)" if known else ""))
for n, s, w in bad:
    print(f"  {n} [{s}] ← {'; '.join(w)}")
for n, s, w in known:
    print(f"  (예외) {n} — {KNOWN[n]}")
sys.exit(1 if bad else 0)
