<p align="center">
  <img src="src/sekai-desktop/usr/share/icons/hicolor/scalable/apps/sekaios.svg" width="96" alt="SekaiOS 로고">
</p>

<h1 align="center">SekaiOS</h1>

<p align="center">
  윈도우처럼 쓰는 리눅스 — 데비안 13 기반 데스크톱 배포판<br>
  <b>1.0 “Hatsune”</b> · 활발히 개발 중
</p>

<p align="center"><i>A Windows-like Linux desktop built on Debian 13. Korean-first. The desktop shell and its apps are written
from scratch in Python + GTK, running on WorldLink (our fork of the labwc compositor, with SceneFX effects). Under active development.</i></p>

![시작 메뉴를 연 SekaiOS 바탕화면](docs/screenshots/start-menu.png)

![파일 탐색기와 설정을 화면 반반으로 놓은 모습](docs/screenshots/apps.png)

## 소개

SekaiOS 는 윈도우 11 을 쓰던 분이 설명서 없이 바로 쓸 수 있는 리눅스 데스크톱을 목표로 합니다.
작업 표시줄·시작 메뉴·창 배치·설정·파일 탐색기처럼 **화면에 보이는 것은 SekaiOS 가 직접 만들었고**,
그 밑은 안정적인 데비안 13 (trixie) 입니다. 한국어가 기본이며(한글 입력이 처음부터 됩니다) 영어·일본어도 고를 수 있습니다.
윈도우에서 터미널로 하던 관리 작업(드라이버·방화벽·디스크·복원·암호화)도 윈도우처럼 창에서 합니다.

## 지금 상태

**한창 개발하고 있습니다.** 데스크톱의 주요 기능은 갖춰졌고, 지금은 실제 PC 에서 매일 쓰면서 걸리는 부분을 다듬는 단계입니다.
설치 프로그램으로 실제 PC 에 설치해 쓸 수 있고, 설치된 SekaiOS 는 서명된 SekaiOS 저장소에서 업데이트를 받습니다.
다만 내려받을 수 있는 설치 이미지(ISO)는 아직 공개하지 않았습니다.

가상 머신(VMware · KVM)과 실제 PC 에서 시험하고 있습니다.

- **데스크톱:** AMD · NVIDIA 데스크톱(RTX 5090 · RTX PRO 4000 · RTX 5060 Ti, 세로 모니터를 섞은 다중 모니터), 라이젠 8600G 내장 그래픽, 인텔 Arrow Lake(Z890)
- **노트북:** 인텔 Lunar Lake 노트북(ASUS ExpertBook P5, 윈도우와 함께 설치)
- **오래된 PC:** i5-3570(HD 2500), i7-4790K + GTX 980, i3-6100, GTX 1660 SUPER(nouveau)

같은 자동 시험(MafuyuMom)을 가상 머신과 실제 PC 에서 똑같이 돌리고, 게시 전에는 코드 점검(Kanade)을 거칩니다.
버그 제보와 제안은 [이슈](https://github.com/caterpillar321/sekaios/issues)로 남겨 주세요.

**최근에 한 일** (2026년 10월 ~ 12월)

- **새 합성기 WorldLink** — 창을 그리는 합성기를 labwc 의 포크로 옮겼습니다. 둥근 모서리 · 그림자 · 흐림은 SceneFX 로 그리고,
  열기 · 닫기 · 최대화 애니메이션은 윈도우 11 을 재어 맞췄습니다. 예전 Hyprland 포크는 **WorldLink 레거시**로 남아
  설정 › 시스템 정보에서 고를 수 있고, 모니터마다 **타일링**(창이 화면을 나눠 채움)은 레거시에서 됩니다
- **새 시작 메뉴** — 고정한 앱 · 모든 앱 · 최근 연 파일과 새로 설치한 앱, 계정 단추, 뒤가 비치는 흐림
- **캡처 도구** — 영역 · 창 · 전체 화면 캡처와 **화면 녹화**(시스템 소리 · 마이크), Win+Shift+S · Win+Shift+R
- **작업 표시줄 검색** — 윈도우 11 처럼 검색 상자 · 아이콘만 · 숨기기, Win+S
- **드라이브 문자** — 내장 데이터 드라이브가 켤 때마다 D: · E: 로. 윈도우가 빠른 시작으로 잠근 드라이브는 읽기 전용으로 안전하게
- **회사 · 학교 Wi-Fi** — 아이디와 암호로 들어가는 Wi-Fi(802.1X · PEAP · TTLS), 인증서 고르기
- **디스플레이** — 모니터를 세로로 돌리기 · 끌어서 배치, 로그인할 때 모니터 자리와 커서가 그대로
- **NVIDIA** — 카드 세대에 맞는 드라이버(GTX 900 · 10 은 550, 그 뒤는 최신), 플랫팩 앱의 GL 확장도 드라이버에 맞춤
- **설정** — 새 시스템 정보 페이지, 환경 변수(윈도우처럼 사용자 · 시스템 변수), 업데이트를 시스템과 앱(스토어)으로 나눔
- **바탕화면** — 새 기본 배경 Origami(겹친 색종이)
- **X11 앱** — 직접 그린 제목줄 끌기, 앱이 정한 처음 위치 지키기(RustDesk · Flutter 앱 등)
- **부팅 공간** — /boot 가 차지 않게 부팅 이미지를 줄이고 오래된 커널을 자동으로 정리

## 주요 기능

- **작업 표시줄** — 모니터마다 하나씩, 앱 고정, 창 미리보기, 검색 상자, 빠른 설정(Wi-Fi · 소리 · 밝기 · 블루투스), 알림 센터
- **시작 메뉴** — 고정한 앱 · 모든 앱 · 최근 파일. 앱 · 설정 항목 · 파일을 한 칸에서 찾고 계산도 합니다
  (한글 초성, 한/영을 잘못 친 글자도 찾습니다)
- **창 배치** — 화면 가장자리로 끌면 반쪽 · 4분의 1, 위로 끌면 스냅 레이아웃, Win+화살표, 스냅 도우미, 가상 데스크톱, 작업 보기(Win+Tab)
- **기본 앱** — 파일 탐색기(탭 · 드라이브 문자) · 메모장 · 계산기 · 사진 · 캡처 도구(화면 녹화) · 터미널(Nenerobo) · 작업 관리자 · 스토어 ·
  컴퓨터 관리(이벤트 뷰어 · 서비스 · 장치 관리자 · 디스크 관리) · 설정(항목 검색)
- **네트워크** — 유선 · Wi-Fi(회사 · 학교 802.1X 포함), 공용 · 개인 네트워크 방화벽
- **앱 설치** — 스토어(데비안 저장소 · Flathub), `.deb` 파일을 열면 설치 창, 설정 › 설치된 앱에서 제거, Windows 앱(Wine)
- **보안** — 사용자 계정 컨트롤(관리자 권한 확인 창), 방화벽, 드라이브 암호화(TPM2), 보안 부팅(shim + 데비안 서명 GRUB)
- **복구** — 시스템 복원 지점, 부팅이 안 될 때 한국어 자동 복구 화면
- **접근성** — 내레이터, 돋보기, 텍스트 크기, 색 필터, 대비 테마, 화상 키보드
- **그래픽** — NVIDIA 드라이버는 설정 › 그래픽에서 설치합니다. 드라이버가 없는 그래픽 카드는 자동으로 기본 화면 모드로 켜집니다.
  배율은 화면 크기에 맞춰 자동으로 고르고(윈도우의 "권장"), 설정에서는 그 모니터에서 되는 배율만 보입니다
- **설치** — 설치 프로그램과 첫 설정. 디스크 통째로 · 다른 운영체제 옆에 · 직접 나누기 중 고르고, 윈도우 부팅 항목은 부팅 메뉴에 그대로 남습니다
- **업데이트** — 서명된 SekaiOS 저장소에서 자동으로 확인합니다 (설정 › 업데이트)

## 시스템 요구 사항

| | |
|---|---|
| CPU | 64비트 x86 (x86_64) |
| 펌웨어 | UEFI (레거시 BIOS 는 지원하지 않습니다). 보안 부팅은 켜 두셔도 됩니다 — 아래 참고 |
| 메모리 | 4GB 이상 권장 (최소 2GB) |
| 디스크 | 12GB 이상 (복원 지점을 쓰려면 넉넉하게). 윈도우 옆에 설치하려면 윈도우에서 먼저 C: 를 줄여 빈 공간을 만들어 두세요 |
| 그래픽 | Intel · AMD 는 바로 됩니다. NVIDIA 는 설치 뒤 설정 › 그래픽에서 드라이버를 받습니다 |

**USB 로 부팅했는데 빨간 "Secure Boot Violation" 창이 뜬다면** — 일부 새 노트북(Secured-core PC)은 리눅스 부트로더를 서명한
Microsoft 의 "타사용 UEFI CA" 인증서를 빼고 출하됩니다. 보안 부팅을 끄지 말고 BIOS 에서 그 인증서를 더해 주세요.
설치 USB 의 `EFI/certs/` 에 인증서와 순서(`README.TXT`)가 들어 있습니다 — 윈도우에서 BitLocker(장치 암호화)를 먼저 일시 중단한 뒤
BIOS › Security › Secure Boot › Key Management › Authorized Signatures (db) › **Append** 로 두 인증서를 넣습니다.

## SekaiDE 만 쓰기

SekaiOS 의 데스크톱 환경(SekaiDE)은 배포판과 따로 깔 수 있습니다. 데비안 13(trixie)에 SekaiOS 저장소를 더한 뒤
`sudo apt install sekai-de` 하시면 셸·로그인 화면·합성기(WorldLink)가 들어오고, 부팅·업데이트·복원·방화벽 같은 배포판 부품
(`sekaios-base`)은 깔리지 않습니다. (설정 앱의 그래픽 드라이버·업데이트·복구 페이지는 그 부품이 있을 때만 보입니다)

## 설치와 업데이트

- **설치 이미지** — 아직 공개하지 않았습니다. 직접 만드시려면 아래 [직접 빌드하기](#직접-빌드하기)를 참고해 주세요.
- **업데이트** — 설치된 SekaiOS 는 `https://caterpillar321.github.io/sekaios-apt/`(SekaiOS 서명 키로 서명)에서
  SekaiOS 부품을, 데비안 저장소에서 나머지를 받습니다. 업데이트 전에는 복원 지점을 자동으로 만듭니다.

## SekaiOS 가 만든 것과 함께 쓰는 것

SekaiOS 의 화면은 직접 만들었습니다. 그 밑의 운영체제 부품(드라이버 · 네트워크 · 소리 · 인쇄 · 암호 저장 등)은
다른 리눅스 데스크톱들과 같은 공개 부품을 함께 씁니다. 윈도우에서 보이는 창은 마이크로소프트가 만들었어도
그 밑에 여러 회사의 드라이버와 표준 부품이 있는 것과 같습니다.

**직접 만든 것** (`src/sekai-shell`, Python + GTK 3 — 터미널은 GTK 4)

- 작업 표시줄 · 시작 메뉴 · 알림 센터 · 빠른 설정 · 바탕화면 · 창 배치(스냅) · 작업 보기 · 캡처 도구(화면 녹화)
- 로그인 화면 · 잠금 화면 · 첫 설정 · 설치 프로그램(디스크 나누기 포함) · 복구 화면
- 설정 · 작업 관리자 · 컴퓨터 관리 · 파일 탐색기(드라이브 문자) · 메모장 · 계산기 · 사진 · 스토어 · 앱 설치 관리자
- 터미널 Nenerobo · Windows 앱 관리자(Wine 앱마다 환경 · 바로 가기)
- 사용자 계정 컨트롤(관리자 권한 확인 창) · 네트워크 암호 창 · 암호 저장소 창 · 방화벽 "허용할까요?" 창
- 셸과 합성기 사이의 규약 `sekai-shell-unstable-v1`(표준에 없는 창 위치 · 데스크톱 · 배치 · 창 메뉴 · 제스처)
- 관리 도우미(방화벽 · 복원 · 암호화 · 그래픽 드라이버 · 업데이트 · 커널 정리 — 정해진 일만 하는 root 도우미), 부팅 화면 테마, 이미지 · 패키지 빌드 도구,
  시험 하네스(MafuyuMom 기능 평가 · Kanade 코드 점검)

**고쳐서 쓰는 것** (원본 라이선스와 출처, 고친 내용을 함께 싣습니다)

| 부품 | 쓰임 | 라이선스 · 고친 곳 |
|---|---|---|
| [WorldLink](https://github.com/caterpillar321/worldlink) — labwc 0.20.3 의 포크 | 창을 그리는 합성기(기본), 창 제목 표시줄 · 애니메이션 | GPL-2.0 · 포크의 `sekai` 가지, `scripts/labwc/patches/` |
| SceneFX 0.5 | 합성기의 흐림 · 둥근 모서리 · 그림자 | MIT · `scripts/labwc/patches/scenefx/` |
| wlroots 0.20 · libdrm | 합성기 바탕 라이브러리 (데비안 sid 판을 데비안 13 용으로 다시 빌드) | MIT · 원본 그대로 |
| [WorldLink 레거시](https://github.com/caterpillar321/worldlink-legacy) — Hyprland 0.50.1 + hyprbars 의 포크 | 고를 수 있는 예전 합성기 (타일링) | BSD-3 · 포크의 커밋 (`git log v0.50.1..sekai`) |
| aquamarine | WorldLink 레거시의 화면 출력 (여러 GPU · 구형 KMS 커서) | BSD-3 · `scripts/hypr/patches/aquamarine/` |
| hyprexpo | WorldLink 레거시의 작업 보기 플러그인 | BSD-3 · 원본 그대로 |
| [OpenRGB](https://github.com/caterpillar321/OpenRGB) 1.0 | 로그인할 때 램 · 그래픽 카드 조명 색 | GPL-2.0 · 포크의 `sekai` 가지 (ENE 칩 쓰기 경쟁으로 LED 가 꺼지던 것) |
| Fluent-gtk-theme (vinceliuice) | GTK 테마 Sekai-Light · Sekai-Dark 의 바탕 | GPL-3.0 · `third_party/fluent-gtk-theme` |
| Plymouth | 부팅 화면 | GPL-2.0 · `scripts/hypr/patch-plymouth-*.py` |
| xdg-desktop-portal-wlr 0.7.1 | 화면 공유 · 스크린샷 요청 | MIT · `scripts/xdpw/` (모니터가 빠졌다 붙을 때 죽던 것) |

**그대로 쓰는 기반** (데비안 13 패키지 — 화면에는 SekaiOS 창만 보입니다)

| 부품 | 하는 일 |
|---|---|
| 데비안 13 · 리눅스 커널 · systemd · GRUB · shim · os-prober | 운영체제 바탕, 부팅 (윈도우 부팅 항목 찾기) |
| GTK 3 · GTK 4 · VTE · gtk-layer-shell · PyGObject | SekaiOS 창을 그리는 도구, 터미널 화면 |
| NetworkManager · wpa_supplicant · firewalld | 유선 · Wi-Fi 연결, 방화벽 (창은 설정 › 네트워크 · 방화벽) |
| PipeWire · WirePlumber | 소리 (창은 설정 › 소리) |
| CUPS · avahi · ipp-usb | 인쇄 (창은 설정 › 프린터) |
| BlueZ | 블루투스 |
| udisks2 · gvfs | USB · 드라이브 연결 |
| btrfs-progs · snapper | 시스템 복원 지점 (창은 설정 › 복구) |
| cryptsetup · systemd-cryptsetup | 드라이브 암호화, TPM2 잠금 해제 |
| power-profiles-daemon | 전원 모드 (창은 설정 › 전원 및 잠금) |
| polkit | 관리자 권한 확인 (창은 사용자 계정 컨트롤) |
| gnome-keyring · gcr | 앱이 저장한 암호를 암호화해 보관, 암호를 넘길 때의 암호화 (창은 암호 저장소 창) |
| xdg-desktop-portal (gtk · wlr) | 앱의 파일 고르기 · 화면 공유 · 스크린샷 요청 |
| ibus · ibus-hangul | 한글 입력 |
| Orca · speech-dispatcher · espeak-ng | 내레이터 (화면 읽기) |
| Flatpak | 스토어의 Flathub 앱 |
| Wine (WineHQ 소스를 직접 빌드) | Windows 앱 실행 (창은 설정 › Windows 앱) |
| greetd | 로그인 화면을 띄우는 관리자 (화면은 SekaiOS 로그인 화면) |
| xfwm4 · Xorg | 그래픽 드라이버가 없을 때의 기본 화면 모드 |
| foot · kitty | 예비 터미널 |
| Papirus 아이콘 · DMZ-White 커서 · Pretendard · Noto 글꼴 | 아이콘 · 커서 · 글꼴 |
| Chromium | 웹 브라우저 |

## 저장소 구성

| 폴더 | 내용 |
|---|---|
| `src/sekai-shell/` | 셸과 앱 — 작업 표시줄, 바탕화면, 로그인 · 잠금 화면, 설정, 파일 탐색기, 터미널 등 (패키지 `sekai-shell`) |
| `src/sekai-de/` | SekaiDE — 세션·로그인 화면·잠금·첫 설정·합성기 설정·테마·아이콘·배경 (패키지 `sekai-de`) |
| `src/sekaios-base/` | 배포판 부품 — os-release·부팅(GRUB·Plymouth·initramfs)·업데이트 저장소·그래픽 드라이버·복원·방화벽·암호화 도구 (패키지 `sekaios-base`) |
| (패키지 `sekai-desktop`) | 메타패키지 — `sekai-de` + `sekaios-base` + 드라이버·펌웨어·인쇄·소리·기본 앱 |
| `src/sekai-installer/` | 설치 프로그램과 디스크 나누기 도우미 (패키지 `sekai-installer`) |
| `src/sekai-winshot/` | 작업 표시줄 창 미리보기를 찍는 작은 C 도우미 (패키지 `sekai-winshot`) |
| `src/sekai-gtkmod/` | GTK3 파일 고르기 창 손보기 모듈 — 목록 빈 곳을 누르면 고름을 풀고 이름 칸으로 (패키지 `sekai-gtk-module`) |
| (패키지 `sekai-labwc`) | 메타패키지 — WorldLink(`worldlink`) · SceneFX · wlroots 묶음 |
| `overlay/`, `config/` | 설치 이미지에 직접 넣는 파일, 라이브 이미지 부트로더 설정, 설치 USB 에 넣는 보안 부팅 인증서 |
| `scripts/` | 빌드 스크립트 (`scripts/labwc/` — WorldLink · SceneFX 패치, `scripts/hypr/` — WorldLink 레거시 · Hyprland 라이브러리, `scripts/wine/` — Wine 엔진, `scripts/xdpw/` — 포털 패치) |
| `tests/` | 시험 하네스 — `mafuyumom/` 기능 평가(가상 머신과 실제 PC), `kanade/` 코드 점검(게시 전 관문), `ken/` 설치 시험, `shinei/` 화면 깨짐 |
| `third_party/` | 고쳐 쓰는 외부 원본과 그 라이선스 |
| `docs/` | 문서 · 스크린샷 |

## 직접 빌드하기

데비안 · 우분투 계열 호스트(WSL2 도 됩니다)에서 관리자 권한(sudo)과 넉넉한 디스크(30GB 이상)가 필요합니다.

```sh
sudo scripts/mkrootfs.sh && sudo scripts/mkrootfs.sh --replace   # 데비안 rootfs 를 처음부터 (config/rootfs-packages.list)
sudo scripts/build-labwc.sh       # WorldLink(합성기, labwc 포크)·SceneFX·wlroots 를 .deb 으로 (local/labwc-debs/)
scripts/labwc/pack-repo.sh        #   그 묶음과 메타패키지 sekai-labwc 를 packages/ 로
sudo scripts/build-hypr.sh        # WorldLink 레거시(Hyprland 포크)·라이브러리·플러그인
sudo scripts/build-winshot.sh     # 창 미리보기 도우미
sudo scripts/build-gtkmod.sh      # GTK3 파일 고르기 창 손보기 모듈 (sekai-gtk-module)
sudo scripts/build-xdpw.sh        # 고친 xdg-desktop-portal-wlr
sudo scripts/build-wine.sh        # Wine 엔진 (sekai-wine-<판>, 오래 걸립니다)
scripts/pack-shell.sh             # sekai-shell · sekai-de · sekaios-base · sekai-desktop · sekai-installer .deb
sudo scripts/finalize.sh          # rootfs 에 설치 → squashfs → ISO (빌드 번호는 config/build-number)
scripts/build-repo.sh             # 서명된 apt 저장소 (repo/)
scripts/publish-repo.sh           # 저장소 게시
```

- 호스트에 `mmdebstrap` 과 trixie 키가 든 `debian-archive-keyring`(2025.1 이상)이 필요합니다.
- 저장소 서명 키는 이 저장소에 없습니다. 직접 저장소를 만드시려면 본인의 키를 쓰시면 됩니다.
- 개발용 이미지(`sudo env SEKAI_DEV=1 scripts/finalize.sh`)에는 `local/overlay-dev/` 의 개발자 SSH 키가 들어가고 SSH 가 열립니다
  (`local/` 은 git 에 없습니다). 이름에 `-dev` 가 붙으며, 다른 사람에게 주시면 안 됩니다.
- 시험은 `tests/mafuyumom/README.md` 를 참고해 주세요 — KVM 가상 머신에서, 또는 실기 모드(`MM_REAL`)로 실제 PC 에서 돌립니다.
- 게시 전에 `tests/kanade/kanade gate` 로 코드 점검을 돌립니다 — 오류나 새 경고가 있으면 멈춥니다.

## 라이선스

SekaiOS 의 코드는 [Apache License 2.0](LICENSE) 입니다.
고쳐 쓰는 외부 부품은 각자의 라이선스를 따릅니다. GTK 테마는 GPL-3.0(`third_party/fluent-gtk-theme/COPYING`),
WorldLink(labwc 포크)는 GPL-2.0, SceneFX · wlroots 는 MIT, WorldLink 레거시(Hyprland 포크)와 플러그인은 BSD-3,
OpenRGB 는 GPL-2.0, xdg-desktop-portal-wlr 은 MIT, Wine 은 LGPL-2.1 입니다.
패키지마다 `/usr/share/doc/<패키지>/copyright` 에 출처와 라이선스를 적었습니다.
설치 USB 에 넣는 Microsoft UEFI CA 인증서는 Microsoft 가 공개 배포하는 그대로입니다.

SekaiOS 는 개인이 만드는 비공식 프로젝트로, SEGA · Colorful Palette · Crypton Future Media 와 관계가 없습니다.
