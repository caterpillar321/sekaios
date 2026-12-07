#!/bin/bash
# SekaiOS — rootfs 최종 정비 + ISO 빌드까지 한 번에
#   sudo ~/MyOS/scripts/finalize.sh
set -euo pipefail
SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
P="$(dirname "$SELF")"
R="$P/rootfs"

C_B=$'\033[1;36m'; C_G=$'\033[1;32m'; C_0=$'\033[0m'
say(){ printf '\n%s==>%s %s\n' "$C_B" "$C_0" "$*"; }
ok(){  printf '%s  ok%s %s\n' "$C_G" "$C_0" "$*"; }

[ "$(id -u)" -eq 0 ] || { echo "sudo 로 실행하세요"; exit 1; }

# ── 마운트 ───────────────────────────────────────────
MOUNTED=0
mnt() {
    MOUNTED=1
    mkdir -p "$R/mnt/packages" "$P/packages"
    mountpoint -q "$R/proc"    || mount -t proc  proc  "$R/proc"
    mountpoint -q "$R/sys"     || mount -t sysfs sysfs "$R/sys"
    mountpoint -q "$R/dev"     || mount --bind /dev     "$R/dev"
    mountpoint -q "$R/dev/pts" || mount --bind /dev/pts "$R/dev/pts"
    mountpoint -q "$R/run"     || mount -t tmpfs tmpfs "$R/run"
    mountpoint -q "$R/var/cache/apt/archives" || mount --bind "$P/cache" "$R/var/cache/apt/archives"
    mountpoint -q "$R/mnt/packages" || mount --bind "$P/packages" "$R/mnt/packages"
    [ -L "$R/etc/resolv.conf" ] || [ -e "$R/etc/resolv.conf" ] && \
        mv -f "$R/etc/resolv.conf" "$R/etc/resolv.conf.sekai-saved" 2>/dev/null || true
    cp -L /etc/resolv.conf "$R/etc/resolv.conf"
    printf '#!/bin/sh\nexit 101\n' > "$R/usr/sbin/policy-rc.d"; chmod 755 "$R/usr/sbin/policy-rc.d"
}
umnt() {
    [ "$MOUNTED" = 1 ] || return 0          # 두 번 불려도(EXIT 트랩) 되살린 resolv.conf 를 지우지 않게
    MOUNTED=0
    rm -f "$R/usr/sbin/policy-rc.d" "$R/etc/resolv.conf"
    [ -e "$R/etc/resolv.conf.sekai-saved" ] || [ -L "$R/etc/resolv.conf.sekai-saved" ] && \
        mv -f "$R/etc/resolv.conf.sekai-saved" "$R/etc/resolv.conf" 2>/dev/null || true
    for m in mnt/packages var/cache/apt/archives run dev/pts dev sys proc; do
        mountpoint -q "$R/$m" && umount -l "$R/$m" 2>/dev/null
    done
    return 0
}
trap 'echo; echo "중단됨"; umnt; exit 130' INT TERM
# 도중에 실패해도(set -e) 마운트·policy-rc.d·resolv.conf 를 남기지 않는다
trap 'umnt' EXIT

inroot() {
    chroot "$R" /usr/bin/env -i HOME=/root TERM="${TERM:-xterm}" \
        PATH=/usr/sbin:/usr/bin:/sbin:/bin \
        DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 \
        /bin/bash -c "$1"
}

say "마운트"
mnt

say "패키지 인덱스 갱신"
inroot "apt-get update -qq" >/dev/null

say "데비안 패키지 최신으로 (보안 업데이트·새 커널)"
#   예전엔 SekaiOS 패키지만 새로 깔아 rootfs 를 만든 날의 커널·라이브러리가 그대로 남았다
#   (2026-11-18 0006 빌드 때 rootfs 커널 6.12.111, 저장소 최신 6.12.117). 설치하자마자 큰 업데이트가 뜨지 않게.
inroot "apt-get -y -o Dpkg::Options::=--force-confold full-upgrade" 2>&1 | tail -3

say "SekaiOS 데스크탑 설치 (sekai-desktop 메타패키지)"
#   앱 목록은 이제 sekai-desktop 의 Depends 가 정의한다.
#   이미지와 '업그레이드된 옛 설치본'이 같은 목록으로 수렴하게 하려는 것.
#   로컬 .deb 를 넘기면 apt 가 나머지 의존성은 데비안 저장소에서 받는다.
inroot "apt-get install -y --reinstall --allow-downgrades \
        -o Dpkg::Options::=--force-confnew /mnt/packages/*.deb" 2>&1 | tail -3
inroot "apt-mark manual sekai-desktop sekai-shell >/dev/null"
ok "sekai-desktop $(inroot "dpkg-query -W -f='\${Version}' sekai-desktop")"

say "fnott 제거 (알림 데몬은 sekai-panel 이 직접 제공)"
inroot "apt-get purge -y fnott 2>/dev/null | tail -1 || true"

say "대체된 다른 DE 앱 제거 (파일 탐색기·메모장·사진·계산기·사용자 계정 컨트롤·설정 › 소리가 대신한다)"
#   설치된 PC 는 업데이트해도 지우지 않고 메뉴에서만 숨긴다 (/usr/share/sekai/data/applications).
#   이미지에는 처음부터 넣지 않는다. lxpolkit 은 nm-applet 이 요구하는 polkit-1-auth-agent 를
#   sekai-shell 이 대신 제공해야 지울 수 있다 — 무엇이든 SekaiOS 구성 요소를 같이 지우게 되면 멈춘다
OLD_APPS="thunar thunar-volman thunar-data mousepad ristretto galculator xarchiver evince pavucontrol
          lxpolkit xfce4-taskmanager system-config-printer tumbler xdg-user-dirs-gtk
          network-manager-gnome network-manager-applet nm-connection-editor"
OLD_APPS=$(echo $OLD_APPS)
#   (결과를 먼저 받아 둔다 — pipefail 에서 grep -q 가 일찍 끝나면 앞 명령이 SIGPIPE 로 실패로 잡혀 검사가 새어 나간다)
SIM=$(inroot "apt-get -s purge $OLD_APPS 2>&1" || true)
#   (이름이 정확히 맞아야 한다 — network-manager-gnome·nm-connection-editor 는 지울 대상이다)
if grep -qE '^(Purg|Remv) (sekai-[^ ]+|sekaios-base|worldlink|worldlink-legacy|labwc|libscenefx-[^ ]+|sekaicomp|network-manager|hyprland|hyprbars|hyprexpo|greetd|pipewire|wireplumber|cups) ' <<<"$SIM"; then
    echo "E: 옛 앱을 지우면 SekaiOS 구성 요소도 지워집니다 — 멈춥니다 (apt-get -s purge $OLD_APPS)"
    exit 1
fi
inroot "apt-get purge -y $OLD_APPS 2>&1 | tail -1; apt-get autoremove --purge -y 2>&1 | tail -1"

say "NetworkManager 전환"
inroot "systemctl disable systemd-networkd.socket systemd-networkd 2>/dev/null || true
        systemctl mask systemd-networkd 2>/dev/null || true
        systemctl enable NetworkManager systemd-resolved 2>/dev/null || true
        # 데비안 13 은 소켓 활성화가 기본. ssh.service 는 ssh.socket 과 충돌한다.
        systemctl disable ssh.service 2>/dev/null || true
        # ssh.socket 은 아래 방화벽 정책이 정한다 (개발용만 켠다)
        rm -f /etc/systemd/network/10-dhcp.network"
# 방화벽 정책 — 개발 ISO 는 SSH 를 모든 네트워크에 열고, 배포용은 SSH 를 끄고 닫는다 (설정 › 방화벽에서 켤 수 있다)
#   종류는 sync-overlay 와 같은 규칙으로 지금 정한다 — build/overlay.kind 는 그 뒤 mksquash(sync-overlay)가 쓰는
#   "지난번" 값이라, 개발용 다음에 배포용을 구우면 배포용에 SSH 가 열렸다
FW_KIND=release
if [ "${SEKAI_DEV:-0}" = 1 ] && [ -d "$P/local/overlay-dev" ]; then FW_KIND=dev; fi
if ! inroot "/usr/libexec/sekai/sekai-firewall setup $FW_KIND"; then
    echo "E: 방화벽 정책($FW_KIND)을 넣지 못했습니다 — ISO 를 만들지 않습니다"; exit 1
fi
inroot "mkdir -p /var/lib/sekai && touch /var/lib/sekai/firewall-v1
        systemctl enable firewalld.service 2>/dev/null || true"
# 확인 — 정책 파일이 생겼고, SSH 가 종류대로인가 (배포용에 SSH 가 열린 채 나가지 않게)
PUB="$R/etc/firewalld/zones/public.xml"
[ -f "$PUB" ] || { echo "E: $PUB 이 없습니다 — 방화벽 정책이 안 들어갔습니다"; exit 1; }
SOCK_ON=0; [ -e "$R/etc/systemd/system/sockets.target.wants/ssh.socket" ] && SOCK_ON=1
SSH_PUB=0; grep -q 'service name="ssh"' "$PUB" && SSH_PUB=1
if [ "$FW_KIND" = release ] && { [ $SOCK_ON = 1 ] || [ $SSH_PUB = 1 ]; }; then
    echo "E: 배포용인데 SSH 가 열려 있습니다 (소켓 $SOCK_ON · 공용 존 $SSH_PUB)"; exit 1
fi
if [ "$FW_KIND" = dev ] && { [ $SOCK_ON = 0 ] || [ $SSH_PUB = 0 ]; }; then
    echo "E: 개발용인데 SSH 가 닫혀 있습니다 (소켓 $SOCK_ON · 공용 존 $SSH_PUB)"; exit 1
fi
ok "방화벽 정책: $FW_KIND"
# 설치 이미지 빌드 번호 (config/build-number — 출시용으로 구울 때 손으로 올린다). 패키지 파일이 아니라
#   업데이트에 덮이지 않고, 설치본엔 "어느 이미지로 깔았나"로 남는다 (설정 › 시스템 정보)
BUILD="$(tr -dc 0-9 < "$P/config/build-number" 2>/dev/null)"; BUILD="${BUILD:-0000}"
mkdir -p "$R/etc/sekai"
printf 'BUILD=%s\nKIND=%s\nDATE=%s\n' "$BUILD" "$FW_KIND" "$(date +%Y-%m-%d)" > "$R/etc/sekai/build"
ok "빌드 $BUILD ($FW_KIND)"
ok "NetworkManager 활성화, systemd-networkd 비활성화"

say "언마운트"
umnt

say "squashfs 재생성 (overlay 동기화 포함)"
"$SELF/mksquash.sh" | tail -3

say "ISO 빌드"
sudo -u "${SUDO_USER:-$USER}" "$SELF/build-iso.sh" --win 2>&1 | tail -6

say "완료"
