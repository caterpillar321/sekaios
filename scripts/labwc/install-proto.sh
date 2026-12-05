#!/bin/sh
# SekaiOS — labwc 스택을 시험 기기에 깐다 (시험 기기에서 root 로):  sh install-proto.sh <deb 폴더>
#   - deb: wlroots 0.20 · SceneFX · labwc(SekaiOS 포크) · libdrm · pixman (+ 공식 백포트 libwayland·xkbcommon)
#   - 셸 쪽 준비(합성기 고르기·labwc 설정 묶음·통신 층)는 sekai-shell / sekai-de 패키지에 들어 있다 — apt 로 최신이면 된다
#   - /etc/sekai/compositor 에 labwc 를 쓰면 다음 로그인부터 labwc (사용자별: ~/.config/sekai/compositor)
#   되돌리기: rm /etc/sekai/compositor
set -eu
DEBS=$(readlink -f "${1:?deb 폴더}")
if ! grep -rqs "trixie-backports" /etc/apt/sources.list /etc/apt/sources.list.d/; then
    echo "deb http://deb.debian.org/debian trixie-backports main" > /etc/apt/sources.list.d/trixie-backports.list
fi
apt-get update -qq
apt-get install -y -q -t trixie-backports libwayland-client0 libwayland-server0 libwayland-cursor0 libwayland-egl1 libxkbcommon0 >/dev/null
apt-get install -y -q --no-install-recommends wlr-randr python3-pywayland python3-cffi-backend \
    $(ls "$DEBS"/*.deb | grep -v -E -- '-dev_|-examples_|libdrm-tests_') >/dev/null
echo "깔림: labwc $(dpkg-query -W -f='${Version}' labwc) · wlroots $(dpkg-query -W -f='${Version}' libwlroots-0.20) · scenefx $(dpkg-query -W -f='${Version}' libscenefx-0.5)"
grep -q "COMPOSITOR=" /usr/bin/sekai-session || echo "주의: sekai-session 이 합성기 고르기를 모름 — 셸을 최신으로 (apt full-upgrade)"
install -d /etc/sekai
echo labwc > /etc/sekai/compositor
echo "다음 로그인부터 labwc (되돌리기: rm /etc/sekai/compositor)"
