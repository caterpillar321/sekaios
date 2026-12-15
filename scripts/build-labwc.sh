#!/bin/bash
# SekaiOS — labwc 시제품 스택(libdrm · wlroots 0.20 · SceneFX · labwc)을 데비안 13 용으로 다시 빌드한다
#   데비안 sid 의 소스 패키지를 그대로 쓰고(데비안의 패키징·저작권 처리 그대로), 데비안 13 + 공식 백포트(trixie-backports)
#   위에서 빌드하는 "백포트" 방식. Hyprland 빌드 환경(buildroot)과 섞이지 않게 buildroot-labwc 를 따로 쓴다
#   — 이 빌드는 libwayland·xkbcommon 을 백포트 판으로 올리므로, 같은 곳에서 Hyprland 를 빌드하면 그 패키지들이
#   백포트 판에 의존하게 된다.
#   결과물: local/labwc-debs/ (packages/ 에 넣지 않는다 — build-repo 가 게시 때 함께 올린다)
# 사용법: sudo scripts/build-labwc.sh [--recreate]
#   설계: docs/design/labwc-prototype.md
set -euo pipefail

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
P="$(dirname "$SELF")"
BR="$P/buildroot-labwc"
OUTDIR="$P/local/labwc-debs"
CACHE="$P/cache"
# 미러 — 카카오가 동기화 중이면(파일 크기 불일치) MIRROR=http://deb.debian.org/debian 로 덮어쓴다 (2026-12-15)
MIRROR="${MIRROR:-http://mirror.kakao.com/debian}"

C_B=$'\033[1;36m'; C_0=$'\033[0m'
say(){ printf '%s==>%s %s\n' "$C_B" "$C_0" "$*"; }

[ "$(id -u)" -eq 0 ] || { echo "E: sudo 로 실행하세요"; exit 1; }

BASE_DEPS="build-essential devscripts equivs fakeroot dpkg-dev git ca-certificates quilt file"

cleanup() {
    for m in /build/deb /var/cache/apt/archives run dev/pts dev sys proc; do
        mountpoint -q "$BR/$m" && umount -l "$BR/$m" 2>/dev/null
    done
    return 0
}
trap 'echo; echo "중단됨"; cleanup; exit 130' INT TERM

if [ "${1:-}" = "--recreate" ]; then
    say "기존 buildroot-labwc 삭제"; cleanup; rm -rf "$BR"
fi

mkdir -p "$CACHE" "$OUTDIR"
if [ ! -x "$BR/bin/bash" ]; then
    say "buildroot-labwc 생성 (trixie) — 수 분 소요"
    rm -rf "$BR"; mkdir -p "$BR"
    mmdebstrap --mode=root --variant=minbase --architectures=amd64 \
        --components="main" --include="$(echo $BASE_DEPS | tr ' ' ',')" \
        trixie "$BR" "$MIRROR"
else
    say "기존 buildroot-labwc 재사용: $BR"
fi

# 소스는 sid 에서(deb-src 만 — sid 바이너리는 안 쓴다), 바이너리는 trixie + trixie-backports
cat > "$BR/etc/apt/sources.list" <<EOF
deb $MIRROR trixie main
deb $MIRROR trixie-backports main
deb-src $MIRROR sid main
EOF
rm -f "$BR/etc/apt/sources.list.d/"*.list "$BR/etc/apt/sources.list.d/"*.sources 2>/dev/null || true

say "마운트"
mkdir -p "$BR/build/deb" "$BR/var/cache/apt/archives"
mountpoint -q "$BR/proc"    || mount -t proc  proc  "$BR/proc"
mountpoint -q "$BR/sys"     || mount -t sysfs sysfs "$BR/sys"
mountpoint -q "$BR/dev"     || mount --bind /dev     "$BR/dev"
mountpoint -q "$BR/dev/pts" || mount --bind /dev/pts "$BR/dev/pts"
mountpoint -q "$BR/run"     || mount -t tmpfs tmpfs "$BR/run"
mountpoint -q "$BR/var/cache/apt/archives" || mount --bind "$CACHE" "$BR/var/cache/apt/archives"
mountpoint -q "$BR/build/deb" || mount --bind "$OUTDIR" "$BR/build/deb"
cp -L /etc/resolv.conf "$BR/etc/resolv.conf"

install -m755 "$SELF/labwc/build-inner.sh" "$BR/build/build-inner.sh"
rm -rf "$BR/build/patches"; cp -r "$SELF/labwc/patches" "$BR/build/patches"

say "빌드 시작"; echo
set +e
chroot "$BR" /usr/bin/env -i HOME=/root TERM="${TERM:-xterm}" PATH=/usr/sbin:/usr/bin:/sbin:/bin \
    DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 DEBEMAIL="sekai@localhost" DEBFULLNAME="SekaiOS" \
    ${PKGS:+PKGS="$PKGS"} ${SKIP_BUILT:+SKIP_BUILT="$SKIP_BUILT"} ${BPO_SUFFIX:+BPO_SUFFIX="$BPO_SUFFIX"} \
    /bin/bash /build/build-inner.sh "$@"
RC=$?
set -e

echo
if [ $RC -eq 0 ]; then
    say "성공 — $OUTDIR:"
    ls -1 "$OUTDIR"/*.deb 2>/dev/null | sed 's|.*/|    |'
else
    say "실패 (종료코드 $RC). 로그: $BR/build/log/"
fi
cleanup
exit $RC
