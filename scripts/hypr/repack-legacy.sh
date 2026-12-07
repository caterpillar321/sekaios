#!/bin/bash
# WorldLink Legacy — Hyprland 포크 꾸러미를 새 이름으로 다시 묶는다 (2026-12-07).
#
#   이름 "WorldLink" 는 이제 labwc 포크(꾸러미 worldlink, 에포크 1:)가 쓴다. Hyprland 포크는 예비 합성기
#   "WorldLink 레거시" 로 남는다:
#     worldlink_0.50.1-X        → worldlink-legacy_0.50.1-REV   (실행 파일 /usr/bin/worldlink-legacy,
#                                   Hyprland·hyprland·sekaicomp 는 링크, 세션 파일 worldlink-legacy.desktop)
#     hyprbars·hyprexpo         → 같은 내용, worldlink-legacy (= 0.50.1-REV) 를 요구 (같은 커밋 해시라 그대로 로드된다)
#     hyprland·sekaicomp        → 빈 전환 꾸러미, worldlink-legacy 를 요구 (지우지 않고 넘어오게 — Conflicts 금지)
#   옛 worldlink(0.50.1) 의 파일은 worldlink-legacy 가 넘겨받는다 (Replaces/Breaks: worldlink (<< 1:0)).
#   /usr/bin/worldlink 는 새 worldlink(labwc) 가 갖는다 — 그래서 여기서는 빼고 worldlink-legacy 로 옮긴다.
#
#   쓰기:  repack-legacy.sh <deb 폴더> <새 리비전 예: sekai71>
#   build-hypr.sh 가 빌드 끝에 부른다. 다시 빌드하지 않고 게시본만 옮길 때도 이것 하나로.
set -euo pipefail
DIR="${1:?deb 폴더}"
REV="${2:?새 리비전 (sekaiNN)}"
say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
die() { echo "E: $*" >&2; exit 1; }

latest() {  # latest <꾸러미 이름> <판 접두> — 그 폴더에서 가장 높은 판의 파일
    ls "$DIR"/"$1"_"$2"-*_*.deb 2>/dev/null | sort -V | tail -1
}

WL=$(latest worldlink 0.50.1)
[ -n "$WL" ] || die "worldlink_0.50.1-*.deb 가 없다 ($DIR)"
VER="0.50.1-$REV"
WORK=$(mktemp -d)
trap 'rm -rf "${WORK:?}"' EXIT

fix_md5() {  # 다시 묶은 트리의 DEBIAN/md5sums 를 새로
    ( cd "$1" && find . -path ./DEBIAN -prune -o -type f -print | sed 's|^\./||' | sort | xargs -r -d '\n' md5sum ) \
        > "$1/DEBIAN/md5sums"
}

set_field() {  # set_field <control> <필드> <값> — 있으면 바꾸고 없으면 Description 앞에
    local c="$1" f="$2" v="$3"
    if grep -q "^$f:" "$c"; then
        python3 - "$c" "$f" "$v" <<'PY'
import sys
p, f, v = sys.argv[1:]
lines = open(p).read().split("\n")
out = [f"{f}: {v}" if l.startswith(f + ":") else l for l in lines]
open(p, "w").write("\n".join(out))
PY
    else
        sed -i "0,/^Description:/s//$f: $v\nDescription:/" "$c"
    fi
}

# ── worldlink-legacy ──
say "worldlink-legacy $VER ← $(basename "$WL")"
T="$WORK/wl"
dpkg-deb -R "$WL" "$T"
mv "$T/usr/bin/worldlink" "$T/usr/bin/worldlink-legacy"
for l in Hyprland hyprland sekaicomp; do
    rm -f "$T/usr/bin/$l"
    ln -s worldlink-legacy "$T/usr/bin/$l"
done
if [ -f "$T/usr/share/wayland-sessions/worldlink.desktop" ]; then
    mv "$T/usr/share/wayland-sessions/worldlink.desktop" "$T/usr/share/wayland-sessions/worldlink-legacy.desktop"
    sed -i 's/^Name=.*/Name=WorldLink Legacy/; s/^Exec=worldlink\b/Exec=worldlink-legacy/; s/^TryExec=worldlink\b/TryExec=worldlink-legacy/' \
        "$T/usr/share/wayland-sessions/worldlink-legacy.desktop"
fi
[ -d "$T/usr/share/doc/worldlink" ] && mv "$T/usr/share/doc/worldlink" "$T/usr/share/doc/worldlink-legacy"
C="$T/DEBIAN/control"
set_field "$C" Package worldlink-legacy
set_field "$C" Version "$VER"
set_field "$C" Replaces "hyprland (<< 0.50.1-sekai18), sekaicomp (<< 0.50.1-sekai24), worldlink (<< 1:0)"
set_field "$C" Breaks "hyprland (<< 0.50.1-sekai18), sekaicomp (<< 0.50.1-sekai24), worldlink (<< 1:0)"
python3 - "$C" <<'PY'
import sys
p = sys.argv[1]
lines = open(p).read().rstrip("\n").split("\n")
i = next(k for k, l in enumerate(lines) if l.startswith("Description:"))
lines = lines[:i] + ["Description: WorldLink Legacy - the former Wayland compositor of SekaiOS (a fork of Hyprland)",
                     " SekaiOS's earlier compositor, a fork of Hyprland 0.50.1. The current WorldLink",
                     " is a fork of labwc (package worldlink); this one stays as a fallback and can",
                     " be chosen in Settings > System > About (\"WorldLink Legacy\")."]
open(p, "w").write("\n".join(lines) + "\n")
PY
fix_md5 "$T"
dpkg-deb --root-owner-group -b "$T" "$DIR/worldlink-legacy_${VER}_amd64.deb" >/dev/null

# ── 플러그인: 같은 내용, 요구만 worldlink-legacy 로 ──
for plug in hyprbars hyprexpo; do
    P=$(latest "$plug" 0.50.0)
    [ -n "$P" ] || die "${plug}_0.50.0-*.deb 가 없다"
    say "$plug 0.50.0-$REV ← $(basename "$P")"
    T="$WORK/$plug"
    dpkg-deb -R "$P" "$T"
    C="$T/DEBIAN/control"
    set_field "$C" Version "0.50.0-$REV"
    sed -i -E "s/worldlink \(= [^)]*\)/worldlink-legacy (= $VER)/" "$C"
    grep -q "worldlink-legacy (= $VER)" "$C" || die "$plug: worldlink 요구를 못 찾음"
    sed -i 's/for WorldLink/for WorldLink Legacy/' "$C"
    fix_md5 "$T"
    dpkg-deb --root-owner-group -b "$T" "$DIR/${plug}_0.50.0-${REV}_amd64.deb" >/dev/null
done

# ── 전환용 빈 꾸러미: hyprland · sekaicomp → worldlink-legacy ──
for old in hyprland sekaicomp; do
    say "전환 꾸러미 $old $VER → worldlink-legacy"
    T="$WORK/t-$old"
    mkdir -p "$T/DEBIAN" "$T/usr/share/doc/$old"
    printf '패키지:  %s (SekaiOS 전환용 빈 패키지)\nworldlink-legacy(WorldLink 레거시, Hyprland 포크)로 넘어가게 하는 것뿐이다 — 지워도 된다.\n' "$old" \
        > "$T/usr/share/doc/$old/copyright"
    cat > "$T/DEBIAN/control" <<EOF
Package: $old
Version: $VER
Architecture: all
Maintainer: SekaiOS <sekai@localhost>
Section: oldlibs
Priority: optional
Depends: worldlink-legacy (>= $VER)
Description: transitional package - the Hyprland fork is now worldlink-legacy (WorldLink Legacy)
 SekaiOS renamed its Hyprland fork to WorldLink Legacy. This empty package
 only moves installed systems over to worldlink-legacy; it can be removed.
EOF
    fix_md5 "$T"
    dpkg-deb --root-owner-group -b "$T" "$DIR/${old}_${VER}_all.deb" >/dev/null
done

say "끝 — worldlink-legacy · hyprbars · hyprexpo · hyprland · sekaicomp ($REV)"
ls -lh "$DIR"/*"$REV"*.deb | awk '{printf "    %-8s %s\n", $5, $9}'
