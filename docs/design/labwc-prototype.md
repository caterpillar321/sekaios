# labwc 시제품 설계 (1단계)

2026-12-05 · 방향 결정: WorldLink(Hyprland 0.50.1 포크)를 떠나 **labwc 포크**를 바탕 합성기로 삼는다.
이 문서는 그 첫 단계, "labwc 위에 SekaiOS 셸을 얹어 보는 시제품"의 설계다.

## 0. 왜 labwc 인가 (요약)

- WorldLink 의 문제는 뿌리에 있다. 제목줄을 일부러 안 하는 타일링 합성기를 떠 있는 창으로 기워 냈다.
  그래서 제목줄(hyprbars)·최소화(special:min)·최대화·X11 위치·스냅을 전부 직접 고쳐 왔다.
  원본도 계속 이 방향과 멀어지고 있다(0.57: 14.6만 줄, 0.53 창 규칙 재작성, 0.55 Lua 설정). 외부 배포를 생각하면 혼자 감당할 수 없다.
- labwc 는 처음부터 떠 있는 창 + 합성기 제목줄(Openbox 계열)이다. 4.9만 줄, 메인테이너 3명에 최근 1년 기여자 53명이고, 라즈베리파이 OS 의 기본 합성기다.
  화면 출력·입력·프로토콜은 wlroots 가 맡는다.
- 본체에 이미 있는 것: 가장자리·영역 스냅(snap.c, regions.c), 돋보기(magnifier.c), 바탕 화면 보기, 작업 공간,
  창 규칙, 제목줄 그림자(ssd-shadow.c)와 위쪽 모서리 둥글기(cornerRadius), 단추 마우스 올림 색, foreign-toplevel·ext-workspace 규약.
- 없는 것: 흐림, 창 내용의 둥근 모서리, 애니메이션, 작업 보기. 그리고 IPC 가 없다(표준 웨이랜드 규약만 말한다). 플러그인 API 도 없다.
  - 흐림·둥근 모서리 → **SceneFX**. wlr_scene 을 대체하는 효과 렌더러이고, 사례가 있다: labwc-blur (grigio).
    0.20.3 대비 **+1,293 / −48 줄**인데, 대부분 `#include` 한 줄씩 바꾼 것이다.
  - 애니메이션 → 라즈베리파이의 PR #3767 (any1; wlroots 변환 노드 MR 5482). 이 시제품 범위 밖이다(2단계).

## 1. 목표와 범위

**목표:** VM 에서 labwc(+SceneFX)로 로그인해 SekaiOS 셸이 "쓸 만하게" 뜨는지 본다. 그리고 옮기는 데 드는 일을 목록으로 만든다.

**이번에 하는 것**
1. wlroots 0.20 · SceneFX 0.5 · labwc 0.20.3(+labwc-blur 패치)을 데비안 13 용 .deb 으로 빌드한다.
2. "labwc 세션"을 WorldLink 세션과 나란히 고를 수 있게 한다. 기본값은 계속 WorldLink 다.
3. SekaiOS 설정 묶음을 만든다: rc.xml, themerc, autostart, environment. 윈도우 11 식 제목줄과 단축키를 할 수 있는 만큼 맞춘다.
4. 셸(패널·시작 메뉴·바탕 화면·알림·잠금·유휴)을 띄우고, 무엇이 되고 무엇이 깨지는지 표로 남긴다.
5. 평가 기준(§7)으로 판단 자료를 만든다.

**이번에 안 하는 것**
- 애니메이션 (2단계)
- 셸 통신 층 본 작업 (3단계). 이번엔 깨지는 곳을 찾기만 한다. 띄우는 데 꼭 필요한 최소한만 임시로 고친다.
- 작업 보기(hyprexpo 대체), 타일링 모드, 실기 시험, 게시

## 2. 구성

| 층 | 무엇 | 판 | 비고 |
|---|---|---|---|
| 그리기·출력·입력 | wlroots | 0.20.x | 데비안 13 에는 0.18 뿐이다 → 직접 빌드. `libwlroots-0.20` 은 soname 이 달라 0.18 과 같이 깔린다 |
| 효과 렌더러 | SceneFX | 0.5.0 | wlroots 0.20 을 요구한다. 데비안 13 에 없다 → 직접 빌드 |
| 합성기 | labwc | 0.20.3 + labwc-blur 패치 | 패키지 이름은 일단 `sekai-labwc`. 정식 이름(WorldLink 를 이어 쓸지)은 4단계에서 정한다 |
| 셸 | sekai-shell 등 | 지금 그대로 | Hyprland 통신을 쓰는 곳은 깨진다 (§5) |

빌드 의존성(데비안 13 에서 확인할 것)
- labwc: wayland-server ≥ 1.22.90, wayland-protocols ≥ 1.39, libinput ≥ 1.26, libsfdo, cairo/pango/rsvg, libxml2
- wlroots: libdisplay-info, hwdata, libliftoff(선택), xwayland, libseat

## 3. 빌드

- **어디서:** H100 이 끊겨 있는 동안은 메인 PC 의 buildroot(데비안 13 chroot)에서 한다. `scripts/build-hypr.sh` 와 같은 틀을 쓴다.
- **새 스크립트 `scripts/build-labwc.sh`:**
  1. 받아 오기: wlroots(gitlab 태그), scenefx(태그 0.5.0), labwc(태그 0.20.3), labwc-blur 패치 (`git diff 0.20.3 grigio/ext-background-effect`)
  2. `scripts/labwc/patches/` 에 패치를 쌓는다. 0001 = labwc-blur 의 SceneFX 연결, 그 뒤는 우리 것.
  3. meson 빌드 → `mkdeb` 로 묶는다. 판 꼬리는 `-sekaiN`. WorldLink 번호와 섞이지 않게 별도 번호를 쓴다.
  4. 결과물은 `local/labwc-debs/` 에 둔다. **packages/ 에 넣지 않는다.** 넣으면 build-repo 가 게시 때 같이 올린다(타일링 브랜치 때 겪었다).
- **저작권:** wlroots(MIT), SceneFX(MIT), labwc(GPL-2.0)다. labwc 는 GPL 이라 원본 소스와 패치를 같이 낸다. [[copyright-compliance]] 규칙을 따른다.

## 4. 세션과 설정

- **세션 고르기:** `sekai-session` 맨 앞에서 `~/.config/sekai/compositor`(없으면 `/etc/sekai/compositor`)를 읽는다. 값이 `labwc` 면 `sekai-session-labwc` 로 넘긴다.
  hw-env.sh(그래픽 카드 고르기)와 사용자 환경 변수 처리는 그대로 같이 쓴다. 로그인 화면(greeter)과 첫 설정(OOBE) 합성기는 이번엔 WorldLink 그대로 둔다.
- **설정 위치:** `/usr/share/sekai/labwc/`. labwc 를 `-C` 로 이 폴더를 가리키게 띄운다. 사용자 덮어쓰기는 `~/.config/sekai/labwc/`.
  - `rc.xml`
    - 단축키: Win, Win+D, Win+E, Alt+Tab, Win+화살표 스냅, Win+L, Print 등 지금 hyprland.conf 의 bind 85개 중 셸 동작을 옮긴다.
    - 창 규칙: 지금 windowrule 7개.
    - 스냅 영역(regions).
    - 테마: `cornerRadius` 8, 제목줄 단추 배치 = 오른쪽에 최소화·최대화·닫기.
  - `themerc`
    - Sekai 색(어둡되 검정 아님, 민트 포인트 — [[design-taste]]).
    - 단추 크기: 윈도우 11 은 46×32 정도.
    - 마우스 올림: 일반 단추는 옅은 회색, 닫기는 빨강. 닫기 빨강은 단추별 hover 이미지로 한다.
    - 그림자: `window.active.shadow.size`.
  - `autostart`: hyprland.conf 의 exec-once 14개 중 셸 프로그램을 옮긴다(패널, 바탕 화면, 알림, polkit, nm-agent, automount, 입력기, 유휴 등).
  - `environment`: XDG_CURRENT_DESKTOP=SekaiOS 등 세션 변수.
- **흐림 대상:** 지금 layerrule 로 흐리는 화면은 sekai-panel, 메뉴, 팝업, 알림, 전환기, OSD, 스냅 표시다.
  labwc-blur 는 표준 규약 `ext-background-effect-v1` 로 흐린다. 즉 **앱(셸)이 직접 흐림을 요청**한다.
  그래서 셸의 layer-shell 창이 이 규약으로 흐림을 요청하게 해야 한다. GTK 에는 이 규약 바인딩이 없을 수 있다.
  임시로는 합성기 쪽에서 namespace 를 보고 흐리는 규칙을 우리 패치로 넣을 수 있다. 이건 시제품에서 정한다.

## 5. 셸이 Hyprland 에 기대는 것 → labwc 에서는

셸이 쓰는 Hyprland 통신은 파일 약 30개, 약 120곳이다. 기능별로 묶으면 다음과 같다.

| 셸 기능 | 지금 (Hyprland) | labwc 에서 | 분류 |
|---|---|---|---|
| 작업 표시줄 창 목록·활성화·최소화·최대화·닫기 | `clients`, socket2 openwindow/closewindow/activewindow, `focuswindow`, `sekaiminimize`, `sekaimaximize`, `killactive` | **wlr-foreign-toplevel-management** (목록·제목·app_id·활성·최소화·최대화·닫기·전체 화면). GTK 패널에서 쓰려면 파이썬 바인딩이 필요하다 (pywayland 또는 작은 C 도우미) | ① 표준 규약 |
| 가상 데스크톱 | `workspace`, `movetoworkspace(silent)`, `renameworkspace`, `focusworkspaceoncurrentmonitor`, socket2 workspace* | **ext-workspace-v1** (목록·활성화·만들기·지우기·이름). 창을 다른 데스크톱으로 옮기는 건 표준에 없다 → rc.xml 동작(SendToDesktop)을 단축키로 하거나 우리 규약에 넣는다 | ①+③ |
| 모니터 목록·해상도·배율·배치 | `monitors`, `keyword monitor` | **wlr-output-management** — ✓ sekaishell/wlrctl.py 가 wlr-randr 로 흉내(설정 › 디스플레이 동작), 로그인 때 outputs.py 가 저장값 적용 | ① 표준 규약 |
| 화면 끄기 | `dpms` | **wlr-output-power-management** | ① |
| 잠금 | sekai-lock (ext-session-lock 사용) | 그대로 된다 (labwc 지원) | ✓ |
| 유휴 | swayidle | 그대로 된다 (ext-idle-notify) | ✓ |
| 화면 찍기·녹화 | grim / screencopy, 포털 | 그대로 된다 (screencopy, xdg-desktop-portal-wlr) | ✓ |
| 단축키 설정 페이지 | keybinds.py 가 hypr bind 줄을 쓰고 hyprctl 로 다시 읽힘 | rc.xml `<keyboard>` 를 생성하고 `labwc --reconfigure` | ② 설정 |
| 터치패드·키보드 설정 | touchpad.py 가 hypr input 줄 | rc.xml `<libinput>`, `<keyboard>` + reconfigure | ② |
| 돋보기 (접근성) | `cursor:zoom_factor`, `sekaizoomfocus` | labwc 돋보기 (ToggleMagnify·ZoomIn·ZoomOut 동작). 단축키로만 부를 수 있다 → 접근성 페이지가 부르려면 우리 규약 필요 | ②+③ |
| 스냅 (끌어서 가장자리·영역, 스냅 막대) | WorldLink 패치 + 셸 tilepick·sekai-snap 표시 + socket2 sekaisnap* | labwc 본체 스냅·영역(SnapToEdge/SnapToRegion)으로 대신한다. 우리 스냅 막대 UI 를 살리려면 끌기 상태 이벤트가 필요하다 → 우리 규약 | ②+③ |
| 창 메뉴(제목줄 오른쪽 클릭) | socket2 sekaiwinmenu → 셸이 메뉴 그림 | labwc 내장 창 메뉴(menu.xml)로 대신하거나 우리 규약 | ②/③ |
| 항상 위·고정 | `pin`, sekaisticky | foreign-toplevel 에 없다 → rc.xml 동작(ToggleAlwaysOnTop·ToggleOmnipresent) / 우리 규약 | ②+③ |
| 커서 옮기기·창 픽셀 이동 | `movecursor`, `movewindowpixel` | 표준 없음 → 쓰는 곳을 보고 없애거나 우리 규약 | ③ |
| 하위 맵(키 입력 모드) | `submap` | 쓰는 곳을 확인한다(전환기·스냅 키 모드일 것) → 셸 쪽으로 옮긴다 | 확인 |
| 설정 다시 읽기·나가기 | `reload`, `exit` | `labwc --reconfigure`, `labwc --exit` | ② |
| 타일링 모드 (모니터별) | `general:sekai_tile_monitors` | labwc 에 없다 → 이번 범위 밖 (나중: 외부 타일러 또는 포크) | 나중 |
| 작업 보기 | hyprexpo 플러그인 | 이번 범위 밖 (나중: screencopy·foreign-toplevel 로 별도 프로그램) | 나중 |

분류: ① 표준 웨이랜드 규약으로 된다 · ② labwc 설정·명령으로 된다 · ③ 표준이 없다 → **우리 포크에 작은 규약 `sekai-shell-v1`** (끌기·스냅 상태, 창 메뉴 요청, 항상 위, 돋보기 등).

**시제품에서 하는 최소 임시 처리:** 패널이 Hyprland 소켓이 없다고 죽지 않게만 한다(빈 목록). 작업 표시줄은 foreign-toplevel 로 창 목록만 우선 띄워 본다. 나머지는 표에 결과만 적는다.

## 6. VM 시험 환경

- 메인 PC 의 시험 VM(`~/.cache/sekai-svm`, QEMU)에 `local/labwc-debs/` 의 deb 를 깔고, `~/.config/sekai/compositor` 에 `labwc` 를 쓴다.
- SceneFX 는 GPU(GLES2)가 꼭 필요하다(소프트웨어 그리기 없음). VM 은 virtio-gpu(virgl)로 띄우거나, 안 되면 llvmpipe 로 띄운다. 느려도 되는지만 본다.
- 실기는 2단계 이후에 한다. 후보는 메인 PC(다중 GPU), Z97(nouveau 보조 카드), 노트북.

## 7. 평가 기준 (시제품이 끝나면 이 표를 채운다)

| 항목 | 기대 | 결과 (2026-12-05, 메인 PC 시험 VM · llvmpipe) |
|---|---|---|
| 로그인 → 바탕 화면 | 패널·바탕 화면·알림이 뜬다 | ✓ 바탕 화면·작업 표시줄. 패널은 wlr.py(표준 규약 흉내)로 |
| 패널 흐림 | 흐림이 보인다 (규약 또는 임시 규칙) | ✓ patches/0002 (SEKAI_LAYER_BLUR 이름 규칙 + SceneFX 투명도 마스크). 메인 PC 에서 메뉴 색 (25,25,29) — 원래 #1e1e22 보다 어두움 = 흐린 바탕 화면이 비침 (WorldLink 의 new_optimizations 처럼 바탕 화면만 흐림) |
| 제목줄 모양 | 윈도우 11 식 단추·마우스 올림·닫기 빨강·둥근 위 모서리·그림자 | ✓ 테마만으로 (SVG 단추, 닫기 #c42b1c) |
| 최대화·최소화·복원 | 단추·더블클릭·Win+↑↓ | ✓ 더블클릭·Win+↑·Win+↓(스냅/최대화 풀기 → 최소화, If·UnSnap) |
| 스냅 | 가장자리로 끌기, Win+←→, 영역 | ✓ Win+← (끌기·영역은 VM 에서 안 봄) |
| Alt+Tab | labwc 내장 전환기로도 쓸 만한가 | ✓ 내장 전환기(목록형), 최소화 창도 되살림. 우리 전환기(sekai-ctl switch)는 Hyprland 통신이라 아직 |
| 작업 표시줄 | foreign-toplevel 로 목록·클릭 활성화·최소화 | ✓ 목록·활성 강조·앞으로·최소화. 미리보기는 그림 대신 아이콘(창 캡처 규약 미연결) |
| 시작 메뉴·검색·빠른 설정 | 열리고 키보드 입력 | ✓ |
| 잠금 화면 | Win+L → 암호로 풀기 | ✓ (ext-session-lock) |
| XWayland 앱 | X11 창 위치·제목줄 | ✓ xterm 에 같은 모양 제목줄, 지정 위치 |
| JetBrains (웨이랜드) | 대화상자 입력·어두워짐 | — VM 에 없음 → 실기에서 |
| 입력기 (ibus 한글) | 웨이랜드·X11 앱 둘 다 | ✓ 웨이랜드(foot) "안녕하세요", 트레이 "가" 표시. X11 은 아직 |
| 다중 모니터·배율 | 배치·배율 바꾸기 | 메인 PC(5090, 2대): 두 모니터 모두 바탕 화면·작업 표시줄 ✓. 배치는 labwc 기본(왼쪽 1920×1080 · 오른쪽 2560×1440) — WorldLink 의 모니터 설정은 아직 안 옮김(wlr-output-management, §5) |
| 자원 | 유휴 CPU·메모리를 WorldLink 와 비교 | VM: labwc 유휴 CPU 0.0 %, RSS 약 210 MB(llvmpipe). 메인 PC: labwc 유휴 0.2 %, RSS 약 280 MB, 5090 VRAM 330 MiB(로그인 직후) |
| **옮기는 일 목록** | §5 표의 ③(우리 규약) 개수와 크기 | 아래 "알게 된 것" |

**알게 된 것**
- 애니메이션(patches/0003 → 0006 `src/sekai-anim.c`): 변환 노드 없이 트리 안의 그림 조각(버퍼·사각형·그림자·흐림)마다 위치·크기·투명도를 바꾼다 (SceneFX 기반 Mango 와 같은 방법).
  - WorldLink 의 animations 설정과 같은 곡선(sekaiOut·sekaiIn·smooth cubic-bezier)과 시간. 메인 PC 에서 두 합성기를 화면 영역 연속 촬영으로 재어 맞췄다(2026-12-05):
    열기 = 가장 가까운 화면 가장자리에서 미끄러져 들어옴 400ms + 나타남 500ms · 닫기 = 살짝 커졌다 85% 로 300ms + 사라짐 500ms (둘 다 WorldLink 와 ±30ms 안).
    최대화·스냅·복원 = 옛 상자에서 새 상자로 400ms. 최소화·복원 = 85% 로 줄며 (WorldLink 엔 없음).
    셸 화면 = 94% 에서 커지며 300ms / 96% 로 줄며 200ms, rc.xml `<layerRule animation="none|fade|slide-top">` 으로 예외.
  - 진행은 출력 프레임마다(`handle_output_frame`), 모든 조각을 같은 기준점의 절대 좌표로 반올림해 조각 사이 틈이 없다.
  - 닫기는 사라지는 순간의 트리를 복사해 움직인다. 앱이 빈 버퍼를 커밋해 스스로 내리는 경우(foot·GTK)는 상태 반영 전(`client_commit`)에 복사해야 내용이 남는다.
  - 변환 노드(wlroots MR 5482)가 wlroots 0.21·SceneFX 에 들어오면 라즈베리파이 PR #3767 방식으로 바꾼다 — 그때까지 이 방식.
- 메인 PC 첫 시도: python3-pywayland 가 python3-cffi-backend 를 안 끌어와 패널이 죽었다 → 패키지 의존성에 넣을 것. 패널이 없을 때도 세션은 떴다(안전장치 동작).
- 설정 다시 읽기는 `labwc --reconfigure` 가 labwc 밖(SSH 등)에선 안 먹는다(LABWC_PID 필요) → 설정 앱은 labwc 에 SIGHUP 을 보낸다.
- 셸의 통신 대역은 생각보다 쉽다. 패널의 Hyprland 통신은 query/dispatch/subscribe 세 가지라, X11 기본 화면 모드용 X11Hypr 와 같은 자리에 WlrHypr 를 끼우면 된다.
  패널 수정은 한 줄이었다. 남은 것: 데스크톱(ext-workspace), 창 미리보기(창 캡처 규약), 우리 전환기·스냅 막대·창 메뉴(③).
- 데비안 sid 소스 백포트 방식이 잘 맞는다. 데비안의 패키징·저작권 처리를 그대로 쓰고, libdrm·pixman 만 같이 올렸다.
  libwayland·xkbcommon 은 공식 trixie-backports 를 쓴다.

## 8. 일 순서와 품 (제 작업 기준)

1. build-labwc.sh 와 패치 묶음 만들기, 메인 PC 에서 세 패키지 빌드 — 반나절~하루
2. 세션 고르기, 설정 묶음(rc.xml·themerc·autostart) — 반나절
3. VM 에서 띄우고, 셸의 최소 임시 처리, §5·§7 표 채우기 — 하루~이틀
4. 정리 보고: 되는 것·깨지는 것·우리 규약 목록·2단계(애니메이션) 계획 — 반나절

합계는 **3~4일**이다. 사용자가 할 일은 중간 화면 확인(스크린샷)과 최종 판단뿐이다.

## 9. 위험

- **SceneFX 와 애니메이션(변환 노드)의 충돌.** 둘 다 wlr_scene 을 건드린다. 2단계에서 변환 노드를 SceneFX 로 옮겨야 한다. 참고할 사례는 Mango 다.
- **흐림 규약.** `ext-background-effect-v1` 이 아직 새 규약이라 GTK 지원이 없을 수 있다 → 합성기 쪽 규칙으로 임시 처리한다.
- **IPC 가 없다.** 셸이 하던 일 중 표준이 없는 것은 우리 규약이 된다. 그만큼 포크가 커진다. ③이 많으면 다시 판단한다.
- **데비안 패키징.** wlroots 0.20 을 직접 들고 간다. 보안 수정은 wlroots 판 올리기로 받는다. 이건 지금 aquamarine 을 들고 가는 것과 같은 수준이다.
- **하네스.** MafuyuMom 등은 hyprctl 에 기대므로 labwc 에선 못 돈다. 통신 층(3단계)과 함께 고친다.
