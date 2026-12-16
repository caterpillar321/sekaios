#!/bin/bash
# SekaiOS — sekai-gtk-module (GTK3 파일 고르기 창 손보기 모듈) 을 buildroot(trixie) 에서 빌드해 .deb 로
#   buildroot 는 데비안 13 기본 libwayland 라 libgtk-3-dev 가 깔린다 (설치된 SekaiOS 는 WorldLink 용 백포트
#   libwayland 를 써서 libgtk-3-dev 와 판이 안 맞는다). 모듈은 GTK3 만 부르므로 실행할 때 libwayland 판과 무관하다.
# 사용법: sudo scripts/build-gtkmod.sh     (먼저 build-hypr.sh 로 buildroot 가 있어야 한다)
set -euo pipefail

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
P="$(dirname "$SELF")"
BR="$P/buildroot"
SRC="$P/src/sekai-gtkmod"
PKGDIR="$P/packages"
VER="0.1.0-sekai1"
MODDIR=/usr/lib/x86_64-linux-gnu/gtk-3.0/modules

[ "$(id -u)" -eq 0 ] || { echo "E: sudo 로 실행하세요"; exit 1; }
[ -x "$BR/bin/bash" ] || { echo "E: buildroot 없음 — 먼저 scripts/build-hypr.sh"; exit 1; }

cleanup() {
    for m in dev/pts dev sys proc; do
        mountpoint -q "$BR/$m" && umount -l "$BR/$m" 2>/dev/null
    done
    return 0
}
trap cleanup EXIT
mountpoint -q "$BR/proc"    || mount -t proc  proc  "$BR/proc"
mountpoint -q "$BR/sys"     || mount -t sysfs sysfs "$BR/sys"
mountpoint -q "$BR/dev"     || mount --bind /dev     "$BR/dev"
mountpoint -q "$BR/dev/pts" || mount --bind /dev/pts "$BR/dev/pts"
cp -L /etc/resolv.conf "$BR/etc/resolv.conf"

if [ ! -f "$BR/usr/lib/x86_64-linux-gnu/pkgconfig/gtk+-3.0.pc" ]; then
    echo "==> buildroot 에 libgtk-3-dev 설치"
    chroot "$BR" /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin DEBIAN_FRONTEND=noninteractive sh -c \
        'apt-get update -qq >/dev/null 2>&1; apt-get install -y -qq --no-install-recommends gcc pkg-config libgtk-3-dev >/dev/null'
fi

W="$BR/build/gtkmod"
rm -rf "$W"; mkdir -p "$W"
cp "$SRC/sekai-filechooser.c" "$W/"
chroot "$BR" /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8 sh -euc "
    cd /build/gtkmod
    gcc -O2 -Wall -Wextra -Werror -shared -fPIC -Wl,-z,relro,-z,now -o libsekai-filechooser.so sekai-filechooser.c \
        \$(pkg-config --cflags --libs gtk+-3.0)
    strip --strip-unneeded libsekai-filechooser.so
"

ST="$W/stage"
mkdir -p "$ST/DEBIAN" "$ST$MODDIR" "$ST/usr/share/doc/sekai-gtk-module"
install -m644 "$W/libsekai-filechooser.so" "$ST$MODDIR/libsekai-filechooser.so"
cat > "$ST/usr/share/doc/sekai-gtk-module/copyright" <<'EOF'
sekai-gtk-module — part of SekaiOS (Apache-2.0). Links against GTK 3 (LGPL-2.1+).
EOF
cat > "$ST/DEBIAN/control" <<EOF
Package: sekai-gtk-module
Version: $VER
Architecture: amd64
Maintainer: SekaiOS <sekai@localhost>
Section: x11
Priority: optional
Depends: libgtk-3-0t64 | libgtk-3-0
Description: SekaiOS tweaks for GTK 3 file chooser dialogs
 A GTK 3 module (loaded through GTK_MODULES) that lets a click on the empty
 part of the file list clear the selection and move focus to the name field,
 so that Save saves instead of opening the folder that was clicked before.
EOF
mkdir -p "$PKGDIR"
dpkg-deb --root-owner-group -b "$ST" "$PKGDIR/sekai-gtk-module_${VER}_amd64.deb" >/dev/null
chown "${SUDO_UID:-0}:${SUDO_GID:-0}" "$PKGDIR/sekai-gtk-module_${VER}_amd64.deb"
echo "==> $PKGDIR/sekai-gtk-module_${VER}_amd64.deb"
