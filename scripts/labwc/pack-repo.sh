#!/bin/bash
# ═══════════════════════════════════════════════════════════════
#  labwc 묶음을 apt 저장소에 올릴 준비 — packages/ 에 넣는다 (그다음 scripts/build-repo.sh · publish-repo.sh)
#
#    1. 빌드 기기(BUILDER, 기본 sekai-main)의 local/labwc-debs 에서 실행용 패키지만
#       (libdrm · pixman · wlroots 0.20 · SceneFX · labwc — -dev·examples·tests·dbgsym 은 뺀다)
#    2. trixie-backports 의 libwayland 1.26 · libxkbcommon 1.13 · libxml2-16 (labwc·wlroots 0.20 이 요구 — 사용자 PC 에
#       backports 저장소를 더하지 않아도 되게 우리 저장소에 같이 둔다)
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
META_VER="0.1.1-sekai1"
BPO="libwayland-client0 libwayland-server0 libwayland-cursor0 libwayland-egl1 libxkbcommon0 libxkbcommon-x11-0 libxkbregistry0 libxml2-16"

say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }

say "빌드 기기($BUILDER)에서 labwc 묶음 가져오기"
ssh "$BUILDER" 'cd ~/Project/SekaiOS/local/labwc-debs && ls *.deb' | grep -v -E -- '-dev_|-examples_|-tests_|dbgsym' > /tmp/labwc-pack.list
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

say "메타 패키지 sekai-labwc $META_VER"
LABWC_VER=$(sed -n 's/^labwc_\(.*\)_amd64\.deb$/\1/p' /tmp/labwc-pack.list | sort -V | tail -1)
[ -n "$LABWC_VER" ] || { echo "E: labwc 패키지가 없다"; exit 1; }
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
Depends: labwc (>= $LABWC_VER), wlr-randr, wlopm, python3-pywayland, python3-cffi-backend, sekai-winshot (>= 0.2.0), sekai-de (>= 0.2.0+20261206.0930)
Description: SekaiOS labwc session (new compositor, opt-in)
 Pulls in the labwc compositor with SekaiOS patches (SceneFX effects,
 animations, the sekai-shell protocol) and the tools the SekaiOS shell
 uses on it. Installing it does not switch the compositor: choose labwc
 in Settings, or write "labwc" to ~/.config/sekai/compositor (per user)
 or /etc/sekai/compositor (system wide, also the login screen).
EOF
cat > "$ST/usr/share/doc/sekai-labwc/copyright" <<'EOF'
sekai-labwc — metapackage, part of SekaiOS (no files of its own besides this one).
labwc (GPL-2.0), wlroots (MIT) and SceneFX (MIT) are packaged separately with their own copyright files.
EOF
dpkg-deb --root-owner-group -b "$ST" "$PKGDIR/sekai-labwc_${META_VER}_all.deb" >/dev/null
say "끝 — 이제 scripts/build-repo.sh && scripts/publish-repo.sh"
