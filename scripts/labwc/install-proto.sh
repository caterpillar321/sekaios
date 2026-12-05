#!/bin/sh
# SekaiOS — labwc 시제품을 시험 기기(VM)에 깐다. 시험 기기에서 root 로:  sh install-proto.sh <deb 폴더> <session 폴더>
#   - deb: wlroots 0.20 · SceneFX · labwc · libdrm · pixman (+ 백포트 libwayland·xkbcommon)
#   - /usr/share/sekai/labwc/{rc.xml,autostart}, /usr/share/themes/Sekai/labwc/, /usr/lib/sekai/labwc/run
#   - sekai-session 이 ~/.config/sekai/compositor (없으면 /etc/sekai/compositor) 가 "labwc" 면 worldlink 대신 run 을 부르게
#   되돌리기: /etc/sekai/compositor 를 지우면 다시 WorldLink (sekai-session 은 다음 셸 업데이트 때 원래대로 덮인다)
set -eu
DEBS=$(readlink -f "${1:?deb 폴더}"); SESS=$(readlink -f "${2:?session 폴더}")

# 백포트(libwayland ≥ 1.24, xkbcommon ≥ 1.8) — wlroots 0.20 이 요구
if ! grep -rqs "trixie-backports" /etc/apt/sources.list /etc/apt/sources.list.d/; then
    echo "deb http://deb.debian.org/debian trixie-backports main" > /etc/apt/sources.list.d/trixie-backports.list
fi
apt-get update -qq
apt-get install -y -q -t trixie-backports libwayland-client0 libwayland-server0 libwayland-cursor0 libwayland-egl1 libxkbcommon0 >/dev/null
apt-get install -y -q --no-install-recommends \
    $(ls "$DEBS"/*.deb | grep -v -E -- '-dev_|-examples_|libdrm-tests_') >/dev/null
echo "깔림: labwc $(dpkg-query -W -f='${Version}' labwc) · wlroots $(dpkg-query -W -f='${Version}' libwlroots-0.20) · scenefx $(dpkg-query -W -f='${Version}' libscenefx-0.5)"

install -d /usr/share/sekai/labwc /usr/lib/sekai/labwc /usr/share/themes/Sekai/labwc
install -m644 "$SESS/rc.xml" "$SESS/autostart" /usr/share/sekai/labwc/
install -m755 "$SESS/run" "$SESS/outputs.py" /usr/lib/sekai/labwc/
apt-get install -y -q wlr-randr python3-pywayland python3-cffi-backend >/dev/null
cp "$SESS/themes/Sekai/labwc/"* /usr/share/themes/Sekai/labwc/

# sekai-session: worldlink 를 부르는 줄만 바꾼다 (원본은 .orig-labwc 로)
S=/usr/bin/sekai-session
grep -q "sekai/labwc/run" "$S" || {
    cp "$S" "$S.orig-labwc"
    sed -i 's#^\(\s*\)worldlink >"$LOGDIR/session.log" 2>&1#\1if [ "$(cat "$HOME/.config/sekai/compositor" /etc/sekai/compositor 2>/dev/null | head -1)" = labwc ]; then /usr/lib/sekai/labwc/run >"$LOGDIR/session.log" 2>\&1; else worldlink >"$LOGDIR/session.log" 2>\&1; fi#' "$S"
}
grep -q "sekai/labwc/run" "$S" && echo "sekai-session: labwc 고르기 넣음"
install -d /etc/sekai
echo labwc > /etc/sekai/compositor
echo "다음 로그인부터 labwc (되돌리기: rm /etc/sekai/compositor)"
