#!/bin/bash
# ═══════════════════════════════════════════════════════════════
#  labwc 묶음을 apt 저장소에 올릴 준비 — packages/ 에 넣는다 (그다음 scripts/build-repo.sh · publish-repo.sh)
#
#    1. 빌드 기기(BUILDER, 기본 sekai-main)의 local/labwc-debs 에서 실행용 패키지와, 그것과 **판이 같은** -dev·-tests
#       (libdrm · pixman · wlroots 0.20 · SceneFX · labwc — examples·dbgsym 은 뺀다)
#    2. trixie-backports 의 libwayland 1.26 · libxkbcommon 1.13 · libxml2-16 (labwc·wlroots 0.20 이 요구 — 사용자 PC 에
#       backports 저장소를 더하지 않아도 되게 우리 저장소에 같이 둔다) — 그 -dev·도구도 함께
#
#    -dev 를 꼭 같이 싣는 이유: 데비안의 libdrm-dev 는 libdrm2 (= 데비안 판) 을 요구한다. 실행용만 새 판으로 바꿔 두면
#    libdrm-dev 가 설치되지 않고, 그것에 매인 libgtk-3/4-dev · libcairo2-dev · libsdl2-dev · libva-dev · mesa-common-dev …
#    26개가 SekaiOS 에서 통째로 설치 불가였다 (2026-12-20 tests 없이 발견 — scripts/check-dev-installable.py 로 검사)
#    3. 메타 패키지 sekai-labwc — labwc 세션에 필요한 것을 모두 끌어온다. 깔기만 해서는 합성기가 바뀌지
#       않는다 (사용자가 고를 때: ~/.config/sekai/compositor 또는 /etc/sekai/compositor = labwc)
#
#  사용법:  scripts/labwc/pack-repo.sh            (BUILDER=호스트 로 바꿀 수 있다)
# ═══════════════════════════════════════════════════════════════
set -euo pipefail
SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
P="$(cd "$SELF/../.." && pwd)"
PKGDIR="$P/packages"
BUILDER="${BUILDER:-sekai-main}"
BPO="libwayland-client0 libwayland-server0 libwayland-cursor0 libwayland-egl1 libxkbcommon0 libxkbcommon-x11-0 libxkbregistry0 libxml2-16"
BPO="$BPO libwayland-dev libwayland-bin libxkbcommon-dev libxkbcommon-x11-dev libxkbregistry-dev"   # 한 줄로 — ssh 명령에 그대로 들어간다

say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }

say "빌드 기기($BUILDER)에서 labwc 묶음 가져오기"
ssh "$BUILDER" 'cd ~/Project/SekaiOS/local/labwc-debs && ls *.deb' > /tmp/labwc-all.list
grep -v -E -- '-dev_|-examples_|-tests_|dbgsym' /tmp/labwc-all.list > /tmp/labwc-pack.list
# -dev·-tests 는 실어 보내는 실행용 패키지와 판(파일 이름의 둘째 칸)이 같은 것만 — 옛 판 SceneFX -dev 가 여럿 남아 있다
cut -d_ -f2 /tmp/labwc-pack.list | sort -u > /tmp/labwc-vers.list
#   이름마다 가장 새 판 하나만 (옛 판 실행용도 남아 있어 판 맞추기만으로는 옛 -dev 가 줄줄이 따라왔다)
grep -E -- '-dev_|-tests_' /tmp/labwc-all.list | grep -v dbgsym | while read -r f; do
    grep -qxF "$(printf '%s' "$f" | cut -d_ -f2)" /tmp/labwc-vers.list && echo "$f"
done | sort -t_ -k1,1 -k2,2V | awk -F_ '{last[$1]=$0} END{for (k in last) print last[k]}' >> /tmp/labwc-pack.list
for f in $(cat /tmp/labwc-pack.list); do
    scp -q "$BUILDER:Project/SekaiOS/local/labwc-debs/$f" "$PKGDIR/"
done
sed 's/^/    /' /tmp/labwc-pack.list

say "trixie-backports 라이브러리 (빌드 기기에서 amd64 로 내려받기)"
ssh "$BUILDER" "mkdir -p /tmp/sekai-bpo && cd /tmp/sekai-bpo && rm -f *.deb && apt-get download -q -t trixie-backports $BPO >/dev/null && ls *.deb" > /tmp/labwc-bpo.list
for f in $(cat /tmp/labwc-bpo.list); do
    scp -q "$BUILDER:/tmp/sekai-bpo/$f" "$PKGDIR/"
done
sed 's/^/    /' /tmp/labwc-bpo.list

# WorldLink(labwc 포크)는 꾸러미 이름 worldlink, 판에 에포크 1: (파일 이름엔 안 들어간다)
LABWC_VER=$(sed -n 's/^worldlink_\(.*\)_amd64\.deb$/\1/p' /tmp/labwc-pack.list | sort -V | tail -1)
[ -n "$LABWC_VER" ] || { echo "E: worldlink(labwc 포크) 패키지가 없다"; exit 1; }
LABWC_VER="1:$LABWC_VER"
# 메타 꾸러미 판에 worldlink 리비전을 넣는다 — Depends 가 그때그때 최신 worldlink 를 요구해 내용이 바뀌는데 판이 고정(0.1.2-sekai1)
#   이라 같은 번호의 다른 꾸러미가 게시됐다. apt 는 "올릴 것 있음"으로 띄우지만 같은 판이라 설치하지 않아, 설정 › 업데이트가
#   "모두 설치"를 눌러도 그대로·다시 확인하면 또 있음으로 맴돌았다 (2026-12-07 P5405). 0.1.3 부터 0.1.3+wlNN-sekai1
WL_REV=$(printf '%s' "$LABWC_VER" | sed -n 's/.*sekai\([0-9]\+\)$/\1/p')
[ -n "$WL_REV" ] || { echo "E: worldlink 리비전을 못 읽음 ($LABWC_VER)"; exit 1; }
META_VER="0.1.3+wl${WL_REV}-sekai1"
say "메타 패키지 sekai-labwc $META_VER"
# 같은 판을 이미 게시했으면 그 파일을 그대로 — 다시 묶으면 파일 시각만 달라도 해시가 바뀌어 build-repo 의
#   "같은 판, 다른 내용" 검사에 걸렸다 (SceneFX 만 올린 2026-12-15)
if [ -f "$P/repo/pool/main/sekai-labwc_${META_VER}_all.deb" ]; then
    cp -a "$P/repo/pool/main/sekai-labwc_${META_VER}_all.deb" "$PKGDIR/"
    say "  이미 게시한 판 — 그대로 씀"
    exit 0
fi
ST=$(mktemp -d)
trap 'rm -rf "$ST"' EXIT
mkdir -p "$ST/DEBIAN" "$ST/usr/share/doc/sekai-labwc"
cat > "$ST/DEBIAN/control" <<EOF
Package: sekai-labwc
Version: $META_VER
Architecture: all
Maintainer: SekaiOS <sekai@localhost>
Section: x11
Priority: optional
Depends: worldlink (>= $LABWC_VER), wlr-randr, wlopm, python3-pywayland, python3-cffi-backend, sekai-winshot (>= 0.2.0), sekai-de (>= 0.2.0+20261206.0930)
Description: SekaiOS WorldLink session (the default compositor)
 Pulls in WorldLink, the SekaiOS fork of the labwc compositor (SceneFX
 effects, animations, accessibility, the sekai-shell protocol), and the
 tools the SekaiOS shell uses on it. WorldLink is the default; WorldLink
 Legacy (the earlier Hyprland fork) can be chosen in Settings, or by
 writing "worldlink-legacy" to ~/.config/sekai/compositor (per user) or
 /etc/sekai/compositor (system wide, also the login screen).
EOF
cat > "$ST/usr/share/doc/sekai-labwc/copyright" <<'EOF'
sekai-labwc — metapackage, part of SekaiOS (no files of its own besides this one).
WorldLink (worldlink, a labwc fork — GPL-2.0), wlroots (MIT) and SceneFX (MIT) are packaged separately with their own copyright files.
EOF
dpkg-deb --root-owner-group -b "$ST" "$PKGDIR/sekai-labwc_${META_VER}_all.deb" >/dev/null
say "끝 — 이제 scripts/build-repo.sh && scripts/publish-repo.sh"
