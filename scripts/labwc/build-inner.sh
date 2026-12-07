#!/bin/bash
# buildroot-labwc 안에서 돈다 (scripts/build-labwc.sh 가 부른다)
#   데비안 sid 의 소스 패키지를 받아 데비안 13(+trixie-backports) 용으로 다시 빌드한다.
#   순서가 중요하다 — 앞의 결과물을 깔아야 뒤의 빌드 의존성이 맞는다: libdrm → pixman → wlroots → scenefx → labwc
#   (libdrm ≥ 2.4.129 · pixman ≥ 0.46 은 데비안 13·백포트에 없어 sid 것을 함께 다시 빌드한다)
set -euo pipefail

SRC=/build/src
OUT=/build/deb
LOG=/build/log
BPO_SUFFIX="${BPO_SUFFIX:-~bpo13+sekai1}"          # 데비안 백포트 규칙(~bpoNN+M)과 같은 꼴 — 진짜 데비안 백포트가 나오면 그쪽이 이긴다
PKGS="${PKGS:-libdrm pixman wlroots scenefx labwc}"

C_B=$'\033[1;36m'; C_G=$'\033[1;32m'; C_R=$'\033[1;31m'; C_0=$'\033[0m'
say(){ printf '%s==>%s %s\n' "$C_B" "$C_0" "$*"; }
ok(){  printf '%s  ok%s %s\n' "$C_G" "$C_0" "$*"; }
die(){ printf '%s  ERROR: %s%s\n' "$C_R" "$*" "$C_0"; exit 1; }

mkdir -p "$SRC" "$LOG" "$OUT"
say "apt 목록 갱신"
apt-get update -qq >/dev/null 2>&1 || die "apt-get update 실패"
# 백포트에 새 판이 있는 기반 라이브러리 (wlroots 0.20 이 요구: wayland ≥ 1.24, xkbcommon ≥ 1.8)
say "백포트 기반 라이브러리"
apt-get install -y -q --no-install-recommends -t trixie-backports \
    libwayland-dev wayland-protocols libxkbcommon-dev > "$LOG/bpo-base.log" 2>&1 || { tail -20 "$LOG/bpo-base.log"; die "백포트 설치 실패"; }
ok "wayland $(dpkg-query -W -f='${Version}' libwayland-dev) · xkbcommon $(dpkg-query -W -f='${Version}' libxkbcommon-dev) · protocols $(dpkg-query -W -f='${Version}' wayland-protocols)"

# 이미 만든 판이 있으면 깔고 건너뛴다 (SKIP_BUILT=0 이면 늘 다시)
already() {
    local src="$1" ver="$2" f
    [ "${SKIP_BUILT:-1}" = 1 ] || return 1
    ls "$OUT"/*"_${ver}${BPO_SUFFIX}_"*.deb >/dev/null 2>&1 || return 1
    grep -qx "$src $ver" "$OUT/.built" 2>/dev/null || return 1
    say "생략(이미 빌드됨): $src $ver"
    apt-get install -y -q --no-install-recommends $(for f in $(cat "$OUT/.files-$src" 2>/dev/null); do echo "$OUT/$f"; done) \
        > "$LOG/$src.reinstall.log" 2>&1 || { tail -15 "$LOG/$src.reinstall.log"; die "기존 deb 설치 실패: $src"; }
    return 0
}

# 패키지별 손질 (소스 폴더에서 돈다)
prepare() {
    case "$1" in
        scenefx)
            # SekaiOS 고침 (patches/scenefx/) — 모서리가 있는 한 점짜리 버퍼를 둥근 사각형으로 (창 아래 둥근 모서리)
            local p
            for p in /build/patches/scenefx/*.patch; do
                [ -e "$p" ] || continue
                patch -p1 --forward --no-backup-if-mismatch < "$p" > "$LOG/scenefx.patch.log" 2>&1 \
                    || { tail -20 "$LOG/scenefx.patch.log"; die "패치 실패: $(basename "$p")"; }
                say "패치: scenefx/$(basename "$p")"
            done
            ;;
        labwc)
            # SceneFX 연결 + ext-background-effect-v1 흐림 (labwc-blur, grigio — 원본 PR #3751, 0.20.3 기준)
            local p
            for p in /build/patches/*.patch; do
                [ -e "$p" ] || continue
                patch -p1 --forward --no-backup-if-mismatch < "$p" > "$LOG/labwc.patch.log" 2>&1 \
                    || { tail -20 "$LOG/labwc.patch.log"; die "패치 실패: $(basename "$p")"; }
                say "패치: $(basename "$p")"
            done
            # 빌드 의존성에 SceneFX 개발 패키지 (방금 만든 것)
            local dev; dev=$(dpkg-query -W -f='${Package}\n' 'libscenefx*-dev' 2>/dev/null | head -1)
            [ -n "$dev" ] || die "SceneFX 개발 패키지가 안 깔림 (scenefx 를 먼저 빌드)"
            sed -i "0,/^Build-Depends:/s//Build-Depends: $dev,/" debian/control
            # 실행 의존성도 방금 만든 SceneFX 이상으로 — 우리 패치가 SceneFX 에 더한 함수(wlr_scene_*_sekai_*)를
            #   쓰므로, 옛 SceneFX 와 짝지어지면 labwc 가 뜨지 못한다 (shlibs 는 >= 0.5+ds 만 건다)
            local rt; rt=$(dpkg-query -W -f='${Version}' libscenefx-0.5 2>/dev/null)
            [ -n "$rt" ] || die "SceneFX 실행 패키지가 안 깔림"
            sed -i "0,/^Depends:/s//Depends: libscenefx-0.5 (>= $rt),/" debian/control
            # WorldLink (2026-12-07): 우리 labwc 포크의 이름 — 꾸러미 worldlink(에포크 1: — 옛 worldlink 는 Hyprland 포크
            #   0.50.1 이라 그보다 높아야 한다), /usr/bin/worldlink 는 labwc 로 잇는 링크(실행 파일·LABWC_PID·설정 폴더는
            #   labwc 그대로). labwc 는 worldlink 를 요구하는 빈 전환 꾸러미 (지우지 않고 넘어오게 — Conflicts 금지).
            #   소스: https://github.com/caterpillar321/worldlink (sekai 브랜치 = 0.20.3 + patches/ 하나당 커밋)
            sed -i 's/^Package: labwc$/Package: worldlink/' debian/control
            sed -i "0,/^Depends:/s//Provides: labwc\nReplaces: labwc (<< 1:0)\nBreaks: labwc (<< 1:0)\nDepends:/" debian/control
            sed -i '0,/^Description: .*/s//Description: WorldLink - the Wayland compositor of SekaiOS (a fork of labwc)/' debian/control
            cat >> debian/control <<'CTRL'

Package: labwc
Architecture: all
Section: oldlibs
Depends: worldlink (>= ${binary:Version}), ${misc:Depends}
Description: transitional package - labwc is now worldlink (WorldLink)
 SekaiOS renamed its labwc fork to WorldLink. This empty package only
 moves installed systems over to worldlink; it can be removed.
CTRL
            # 꾸러미가 둘이 되면 dh 가 debian/tmp 에 깐다 — 예전처럼 본체 꾸러미 폴더에 바로
            printf '\noverride_dh_auto_install:\n\tdh_auto_install --destdir=debian/worldlink\n' >> debian/rules
            local f
            for f in debian/labwc.*; do
                [ -e "$f" ] || continue
                case "$f" in *.substvars|*.debhelper*) rm -f "$f"; continue ;; esac
                mv "$f" "debian/worldlink.${f#debian/labwc.}"
            done
            [ -d debian/labwc ] && rm -rf debian/labwc
            echo "usr/bin/labwc usr/bin/worldlink" > debian/worldlink.links
            ;;
    esac
}

build_src() {
    local src="$1" dir ver newver
    say "소스 받기: $src (sid)"
    rm -rf "${SRC:?}/$src" && mkdir -p "$SRC/$src"
    ( cd "$SRC/$src" && apt-get source -q --download-only "$src/sid" > "$LOG/$src.source.log" 2>&1 \
        && dpkg-source -x --no-check ./*.dsc > "$LOG/$src.extract.log" 2>&1 ) \
        || { tail -15 "$LOG/$src.source.log" "$LOG/$src.extract.log" 2>/dev/null; die "소스 받기 실패: $src"; }
    dir=$(find "$SRC/$src" -mindepth 1 -maxdepth 1 -type d | head -1)
    ver=$(cd "$dir" && dpkg-parsechangelog -S Version)
    already "$src" "$ver" && return 0

    cd "$dir"
    prepare "$src"
    newver="${ver}${BPO_SUFFIX}"
    [ "$src" = labwc ] && newver="1:${newver}"       # WorldLink — 옛 worldlink(Hyprland 포크 0.50.1)보다 높게
    dch -b -v "$newver" -D trixie-backports --force-distribution "SekaiOS: 데비안 13 용 다시 빌드 (labwc 시제품)" >/dev/null 2>&1 \
        || die "dch 실패: $src"

    say "빌드 의존성: $src"
    mk-build-deps -i -r -t "apt-get -y -q --no-install-recommends -t trixie-backports" debian/control \
        > "$LOG/$src.builddeps.log" 2>&1 || { tail -25 "$LOG/$src.builddeps.log"; die "빌드 의존성 실패: $src"; }

    say "빌드: $src $newver"
    rm -f ../*.deb ../*.buildinfo ../*.changes
    DEB_BUILD_OPTIONS="nocheck parallel=$(nproc)" dpkg-buildpackage -b -uc -us > "$LOG/$src.build.log" 2>&1 \
        || { grep -E "error:|Error|ERROR" "$LOG/$src.build.log" | head -20; tail -20 "$LOG/$src.build.log"; die "빌드 실패: $src"; }

    local debs; debs=$(cd .. && ls ./*.deb | grep -v -- '-dbgsym_' | sed 's|^\./||')
    ( cd .. && cp $debs "$OUT/" )
    echo "$debs" > "$OUT/.files-$src"
    sed -i "/^$src /d" "$OUT/.built" 2>/dev/null || true
    echo "$src $ver" >> "$OUT/.built"
    apt-get install -y -q --no-install-recommends $(for f in $debs; do echo "$OUT/$f"; done) \
        > "$LOG/$src.install.log" 2>&1 || { tail -15 "$LOG/$src.install.log"; die "설치 실패: $src"; }
    for f in $debs; do ok "$f"; done
}

for s in $PKGS; do build_src "$s"; done
say "끝"
