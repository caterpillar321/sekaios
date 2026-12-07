#!/bin/bash
# SekaiOS — Hyprland 생태계를 별도 buildroot 에서 빌드하고 .deb 을 수확
# 사용법: sudo ~/MyOS/scripts/build-hypr.sh [--recreate]
set -euo pipefail

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
P="$(dirname "$SELF")"
BR="$P/buildroot"
PKGDIR="$P/packages"
CACHE="$P/cache"
MIRROR="http://mirror.kakao.com/debian"

C_B=$'\033[1;36m'; C_0=$'\033[0m'
say(){ printf '%s==>%s %s\n' "$C_B" "$C_0" "$*"; }

[ "$(id -u)" -eq 0 ] || { echo "E: sudo 로 실행하세요"; exit 1; }

# ── 빌드 의존성 (공백 구분 — 여기만 고치면 됨) ────────
BUILD_DEPS="
build-essential cmake ninja-build meson pkg-config git ca-certificates
dpkg-dev file xz-utils
libwayland-dev wayland-protocols
libdrm-dev libgbm-dev
libgl-dev libegl-dev libgles-dev libopengl-dev libglvnd-dev libglx-dev
libinput-dev libxkbcommon-dev libseat-dev libdisplay-info-dev libsystemd-dev
libpixman-1-dev libcairo2-dev libpango1.0-dev librsvg2-dev
libjpeg-dev libwebp-dev libspng-dev libmagic-dev
libtomlplusplus-dev libzip-dev libre2-dev uuid-dev
libxcursor-dev libglib2.0-dev libudev-dev libpugixml-dev hwdata
libxcb1-dev libxcb-composite0-dev libxcb-ewmh-dev libxcb-icccm4-dev
libxcb-render0-dev libxcb-res0-dev libxcb-xfixes0-dev libxcb-errors-dev
libudis86-dev xwayland
"
DEPS_CSV=$(echo $BUILD_DEPS | tr ' ' ',')

cleanup() {
    for m in /build/deb /var/cache/apt/archives run dev/pts dev sys proc; do
        mountpoint -q "$BR/$m" && umount -l "$BR/$m" 2>/dev/null
    done
    return 0
}
trap 'echo; echo "중단됨"; cleanup; exit 130' INT TERM

# ── buildroot 생성 ───────────────────────────────────
if [ "${1:-}" = "--recreate" ]; then
    say "기존 buildroot 삭제"; cleanup; rm -rf "$BR"
fi

if [ ! -x "$BR/bin/bash" ]; then
    say "buildroot 생성 (trixie) — 수 분 소요"
    rm -rf "$BR"; mkdir -p "$BR" "$CACHE"
    mmdebstrap --mode=root --variant=minbase --architectures=amd64 \
        --components="main contrib non-free non-free-firmware" \
        --include="$DEPS_CSV" \
        trixie "$BR" "$MIRROR"
else
    say "기존 buildroot 재사용: $BR"
fi

# ── 마운트 ───────────────────────────────────────────
say "마운트"
mkdir -p "$PKGDIR" "$BR/build/deb" "$BR/var/cache/apt/archives"
mountpoint -q "$BR/proc"    || mount -t proc  proc  "$BR/proc"
mountpoint -q "$BR/sys"     || mount -t sysfs sysfs "$BR/sys"
mountpoint -q "$BR/dev"     || mount --bind /dev     "$BR/dev"
mountpoint -q "$BR/dev/pts" || mount --bind /dev/pts "$BR/dev/pts"
mountpoint -q "$BR/run"     || mount -t tmpfs tmpfs "$BR/run"
mountpoint -q "$BR/var/cache/apt/archives" || mount --bind "$CACHE" "$BR/var/cache/apt/archives"
mountpoint -q "$BR/build/deb" || mount --bind "$PKGDIR" "$BR/build/deb"
cp -L /etc/resolv.conf "$BR/etc/resolv.conf"

inchroot() {
    chroot "$BR" /usr/bin/env -i \
        HOME=/root TERM="${TERM:-xterm}" \
        PATH=/usr/sbin:/usr/bin:/sbin:/bin \
        DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 \
        "$@"
}

# ── ★ 의존성을 매번 확인·설치 (목록만 고치고 재실행하면 됨) ──
say "빌드 의존성 확인"
inchroot apt-get update -qq >/dev/null 2>&1 || true
if ! inchroot apt-get install -y --no-install-recommends $BUILD_DEPS > /tmp/.deps.log 2>&1; then
    echo "의존성 설치 실패:"; tail -20 /tmp/.deps.log; cleanup; exit 1
fi
NEW=$(grep -c '^Setting up' /tmp/.deps.log 2>/dev/null || echo 0)
say "의존성 준비 완료 (이번에 새로 설치: ${NEW}개)"

install -m755 "$SELF/hypr/build-inner.sh"   "$BR/build/build-inner.sh"
#   원본 라이브러리에 얹는 작은 수정 (aquamarine 등)
rm -rf "$BR/build/patches"
cp -r "$SELF/hypr/patches" "$BR/build/patches"
#   Hyprland·hyprbars 의 고친 것과 C++26 shim 은 WorldLink(SekaiCompose) 포크에 있다 (build-inner.sh 가 받는다)

# ── 빌드 ─────────────────────────────────────────────
say "빌드 시작"; echo
set +e
inchroot /bin/bash /build/build-inner.sh
RC=$?
set -e

echo
# WorldLink Legacy (2026-12-07): 이름 worldlink 는 labwc 포크가 쓴다 — Hyprland 포크는 다시 묶어 worldlink-legacy 로.
#   LEGACY_REV=sekaiNN 을 주면 빌드한 worldlink·hyprbars·hyprexpo 를 그 판으로 다시 묶고 옛 이름 결과물은 지운다
if [ $RC -eq 0 ]; then
    if [ -n "${LEGACY_REV:-}" ]; then
        "$SELF/hypr/repack-legacy.sh" "$PKGDIR" "$LEGACY_REV" || RC=$?
        [ $RC -eq 0 ] && find "$PKGDIR" -maxdepth 1 \( -name 'worldlink_0.50.1-*.deb' -o -name 'hyprbars_*.deb' -o -name 'hyprexpo_*.deb' \
            -o -name 'hyprland_*.deb' -o -name 'sekaicomp_*.deb' \) ! -name "*${LEGACY_REV}_*" -newer "$SELF/hypr/build-inner.sh" -delete
    else
        echo "  ! LEGACY_REV 가 없다 — worldlink(옛 이름) 그대로 남는다. 게시하려면 LEGACY_REV=sekaiNN 으로 다시 묶을 것"
    fi
fi
if [ $RC -eq 0 ]; then
    say "성공 — 생성된 패키지:"
    ls -lh "$PKGDIR"/*.deb 2>/dev/null | awk '{printf "    %-10s %s\n", $5, $9}'
else
    say "실패 (종료코드 $RC). 로그: $BR/build/log/"
fi

cleanup
say "언마운트 완료"
exit $RC
