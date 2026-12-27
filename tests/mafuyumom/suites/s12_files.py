"""파일 탐색기 전체 — 돌아다니기 · 탭 · 보기 · 정렬 · 고르기 · 복사/이동/충돌 · 끌어 놓기 · 이름 바꾸기 · 휴지통 · 새로 만들기 ·
압축 · 찾기 · 속성 · 열기 · 바깥에서 바뀐 것 · 권한 · 큰 폴더 · 이상한 이름 · 가득 찬 디스크.

판정은 되도록 화면이 아니라 디스크의 결과(파일·내용)로 한다. 고를 때는 자세히 보기의 칸을 누른다.
메뉴는 자리를 믿을 수 없어(팝업의 좌표는 짐작) 열린 메뉴의 차례를 읽고 방향키로 간다."""
import shlex
import time

from mm.config import USER
from mm.runner import test

F = "org.sekaios.Files"
D = f"/home/{USER}/mmf"
Q = shlex.quote


# ── 도구 ─────────────────────────────────────────────────────
def start(t, setup="", at=D, details=True):
    """깨끗한 시험 폴더를 만들고 연다"""
    t.sh("pkill -f '[/]usr/bin/sekai-files'; true")
    t.wait(lambda: not t.sh("pgrep -f '[/]usr/bin/sekai-files'").ok, 5)     # 끝나면서 크기를 적는다 — 다 끝난 뒤에 지운다
    t.sh("rm -f ~/.local/state/sekai/files.json")   # 기억한 창 크기·보기·정렬 — 앞 시험의 것이 남지 않게
    t.sh(f"chmod -R u+rwX {D} 2>/dev/null; rm -rf {D}; mkdir -p {D}; cd {D}; {setup}")
    t.after(lambda: (t.sh("pkill -f '[/]usr/bin/sekai-files'; true"), t.sh(f"chmod -R u+rwX {D}; rm -rf {D}; true")))
    w = t.launch(f"sekai-files {at}", F)
    t.expect(w, "탐색기 창")
    time.sleep(1.5)
    w = size(t, w)
    if details:
        t.key("ctrl-shift-6")
        time.sleep(0.6)
    return w


def size(t, w, ww=1100, hh=728):
    """창을 늘 같은 크기로 — 셸(sekaishell.windows)이 앱마다 마지막 크기를 따로 기억해, 좁혀 본 뒤에는 '크기' 칸이 밖으로 밀렸다"""
    if w["size"] != [ww, hh]:
        t.sh(f"$(command -v sekai-hyprctl || echo hyprctl) dispatch resizewindowpixel exact {ww} {hh},address:{w['address']} >/dev/null")
        time.sleep(0.8)
        w = t.window(F)
    return w


def ls(t, d=D):
    return t.sh(f"ls -A1 {Q(d)}").out.split("\n")[:-1]


def cat(t, p):
    return t.sh(f"cat {Q(D + '/' + p)}").out


def cells(t):
    """자세히 보기의 이름 칸 — 위에서 아래로"""
    cs = [c for c in t.ui.find(app=F, role="table cell", all=True) or [] if c.get("cx") is not None and c["name"]]
    if not cs:
        return []
    x = min(c["x"] for c in cs)
    return [c["name"] for c in sorted((c for c in cs if c["x"] - x < 60), key=lambda c: c["cy"])]


def pick(t, name, mod=None, n=1, btn="left"):
    c = t.ui.wait(app=F, role="table cell", name=name, timeout=8)
    t.expect(c, f"목록에 '{name}'")
    x = c["x"] + 45
    if mod:
        t.q.keydown(mod)
        time.sleep(0.25)            # 가상 USB 키보드는 마우스보다 0.1초쯤 늦게 닿는다 (H100) — 사람도 누르고 나서 클릭한다
    t.click(x, c["cy"], n=n, btn=btn)
    if mod:
        t.q.keyup(mod)
    time.sleep(0.4)
    return x, c["cy"]


def menu(t, *path):
    """열려 있는 메뉴에서 차례로 고른다"""
    for depth, name in enumerate(path):
        time.sleep(0.5)
        items = [m for m in t.ui.find(app=F, role="menu item", all=True) or []] + \
                [m for m in t.ui.find(app=F, role="menu", all=True) or [] if m["name"]] + \
                [m for m in t.ui.find(app=F, role="radio menu item", all=True) or []] + \
                [m for m in t.ui.find(app=F, role="check menu item", all=True) or []]
        t.expect(any(m["name"] == name for m in items), f"메뉴에 '{name}' ({[m['name'] for m in items][:24]})")
        x = [m for m in items if m["name"] == name][-1]["x"]
        col = sorted((m for m in items if m["x"] == x and "sensitive" in m["states"]), key=lambda m: m["y"])
        k = [m["name"] for m in col].index(name)
        for _ in range(k + (1 if depth == 0 else 0)):
            t.key("down")
            time.sleep(0.05)
        t.key("ret" if depth == len(path) - 1 else "right")
    time.sleep(0.5)


def ctx(t, name, *path):
    pick(t, name)
    pick(t, name, btn="right")
    menu(t, *path)


def press(t, name=None, timeout=10, **kw):
    if name is not None:
        kw["name"] = name
    t.expect(t.ui.click(app=F, role="button", timeout=timeout, **kw), f"[{name or kw}] 단추")
    time.sleep(0.5)


def label(t, rx, timeout=10):
    return t.ui.wait(app=F, role="label", name_re=rx, timeout=timeout, need_xy=False)


def until(t, cond, what, timeout=8):
    ok = t.wait(cond, timeout)
    if not ok:
        t.shot("안됨")
    t.expect(ok, what)


def title(t):
    return (t.clients(F) or [{}])[0].get("title", "")


# ── 돌아다니기 ───────────────────────────────────────────────
@test("탐색기: 폴더 열기 · 뒤로 · 앞으로 · 위로 · 주소 창", suite="files")
def navigate(t):
    start(t, "mkdir -p one/two; echo x > one/two/deep.txt")
    pick(t, "one", n=2)
    until(t, lambda: title(t).startswith("one"), "두 번 눌러 one 으로")
    pick(t, "two")
    t.key("ret")
    until(t, lambda: title(t).startswith("two"), "Enter 로 two 로")
    t.key("alt-left")
    until(t, lambda: title(t).startswith("one"), "Alt+← 뒤로")
    t.key("alt-right")
    until(t, lambda: title(t).startswith("two"), "Alt+→ 앞으로")
    t.key("alt-up")
    until(t, lambda: title(t).startswith("one"), "Alt+↑ 위로")
    t.key("backspace")
    until(t, lambda: title(t).startswith("mmf"), "Backspace 로 위로")
    t.key("ctrl-l")
    time.sleep(0.5)
    t.key("ctrl-a")
    t.type(f"{D}/one/two\n")
    until(t, lambda: title(t).startswith("two"), "주소를 쳐서 이동")
    t.key("ctrl-l")
    time.sleep(0.5)
    t.key("ctrl-a")
    t.type("/no/such/place\n")
    time.sleep(1.5)
    t.shot("없는주소")
    said = t.ui.find(app=F, role="label", name_re="찾을 수 없|없습니다|확인하")
    t.expect(said, "없는 주소는 이유를 말한다")
    t.note(f"  안내: {said['name'][:80]}")


@test("탐색기: 탭 · 새 창", suite="files")
def tabs(t):
    start(t, "mkdir aaa bbb")
    ctx(t, "aaa", "새 탭에서 열기")
    t.expect(title(t).startswith("mmf"), "새 탭은 뒤에서 열린다 (윈도우처럼)")
    t.key("ctrl-tab")
    until(t, lambda: title(t).startswith("aaa"), "Ctrl+Tab 으로 새 탭 aaa")
    t.key("ctrl-1")
    until(t, lambda: title(t).startswith("mmf"), "Ctrl+1 로 첫 탭")
    t.key("ctrl-2")
    until(t, lambda: title(t).startswith("aaa"), "Ctrl+2")
    t.key("ctrl-w")
    until(t, lambda: title(t).startswith("mmf"), "Ctrl+W 로 탭 닫기 — 창은 남는다")
    t.key("ctrl-n")
    until(t, lambda: len(t.clients(F)) == 2, "Ctrl+N 새 창")
    t.key("ctrl-w")
    until(t, lambda: len(t.clients(F)) == 1, "마지막 탭을 닫으면 그 창이 닫힌다")


@test("탐색기: 세 가지 보기 · 숨긴 항목 · 아이콘 보기의 이름을 화면 읽기가 아는가", suite="files")
def views(t):
    start(t, "echo a > alpha.txt; echo h > .hidden; mkdir sub")
    t.expect(cells(t) == ["sub", "alpha.txt"], f"폴더 먼저, 숨긴 것 빼고 ({cells(t)})")
    t.key("ctrl-h")
    until(t, lambda: ".hidden" in cells(t), "Ctrl+H 로 숨긴 항목이 보인다")
    t.key("ctrl-h")
    until(t, lambda: ".hidden" not in cells(t), "다시 숨긴다")
    for k, n in (("ctrl-shift-2", "큰"), ("ctrl-shift-3", "보통")):
        t.key(k)
        time.sleep(1)
        t.shot(n)
        t.expect(not t.ui.find(app=F, role="table column header", name="이름"), f"{n} 아이콘 보기로 바뀌었다")
        t.type("alp")
        time.sleep(0.6)
        t.expect(label(t, "1개 항목 선택", 3), f"{n} 아이콘 보기에서 글자를 쳐 고른다")
        t.expect(t.ui.find(app=F, role="icon", name="alpha.txt"), f"{n} 아이콘 보기: 화면 읽기(내레이터)가 파일 이름을 안다")
        t.key("esc")


@test("탐색기: 정렬 — 이름의 숫자 순서 · 크기 · 거꾸로", suite="files")
def sorting(t):
    start(t, "head -c 10 /dev/zero > f10; head -c 5000 /dev/zero > f2; head -c 300 /dev/zero > f1")
    t.expect(cells(t) == ["f1", "f2", "f10"], f"이름 순서가 1, 2, 10 ({cells(t)})")
    h = t.ui.find(app=F, role="table column header", name="크기")
    t.click(h["cx"], h["cy"])
    until(t, lambda: cells(t) in (["f10", "f1", "f2"], ["f2", "f1", "f10"]), "크기 칸을 누르면 크기 순서")
    a = cells(t)
    t.click(h["cx"], h["cy"])
    until(t, lambda: cells(t) == a[::-1], "다시 누르면 거꾸로")
    h = t.ui.find(app=F, role="table column header", name="이름")
    t.click(h["cx"], h["cy"])
    until(t, lambda: cells(t) in (["f1", "f2", "f10"], ["f10", "f2", "f1"]), "이름 순서로 되돌림")


@test("탐색기: 고르기 — 모두 · Ctrl · Shift · 반전 · 상태 줄", suite="files")
def selecting(t):
    start(t, "for i in 1 2 3 4 5; do echo $i > s$i; done")
    t.key("ctrl-a")
    t.expect(label(t, "5개 항목 선택", 4), "Ctrl+A 로 5개")
    t.key("esc")
    pick(t, "s1")
    pick(t, "s3", mod="ctrl")
    t.expect(label(t, "2개 항목 선택", 4), "Ctrl+누르기로 2개")
    pick(t, "s1")
    pick(t, "s4", mod="shift")
    t.expect(label(t, "4개 항목 선택", 4), "Shift+누르기로 4개")
    pick(t, "s2", mod="ctrl")
    t.expect(label(t, "3개 항목 선택", 4), "Ctrl 로 고른 것을 다시 누르면 그것만 풀린다")
    press(t, name_re="^더 보기")
    menu(t, "선택 영역 반전")
    t.expect(label(t, "2개 항목 선택", 4), "반전하면 나머지 2개")


@test("탐색기: 주소 창의 > — 하위 폴더 목록이 다 보이고 고르면 간다", suite="files")
def crumbs(t):
    start(t, "for i in 1 2 3 4 5 6; do mkdir dir$i; done; mkdir dir1/in")
    b = [x for x in t.ui.find(app=F, name="하위 폴더 보기", all=True) or [] if x.get("cx") is not None]
    t.expect(b, "> 단추")
    b = max(b, key=lambda x: x["cx"])
    t.click(b["cx"], b["cy"])
    time.sleep(1)
    t.shot("하위폴더")
    ms = [m for m in t.ui.find(app=F, role="menu item", all=True) or []]
    t.expect(len(ms) == 6, f"여섯 개 ({len(ms)})")
    t.expect(ms[-1]["y"] - ms[0]["y"] > 5 * 20, f"메뉴가 한 줄 높이에 갇히지 않는다 ({ms[0]['y']}~{ms[-1]['y']})")
    for _ in range(3):
        t.key("down")
    t.key("ret")
    until(t, lambda: title(t).startswith("dir3"), "세 번째를 고르면 dir3 으로")


# ── 복사 · 이동 · 충돌 ────────────────────────────────────────
@test("탐색기: 복사 · 붙여넣기 — 같은 폴더는 복사본, 폴더째, 여러 개", suite="files")
def copy_paste(t):
    start(t, "echo one > a.txt; mkdir -p tree/in dst; echo deep > tree/in/d.txt; ln -s d.txt tree/in/link")
    pick(t, "a.txt")
    t.key("ctrl-c")
    t.key("ctrl-v")
    until(t, lambda: "a - 복사본.txt" in ls(t), f"같은 폴더에 붙이면 '- 복사본' ({ls(t)})")
    t.key("ctrl-v")
    until(t, lambda: "a - 복사본 (2).txt" in ls(t), "한 번 더 붙이면 (2)")
    pick(t, "a.txt")
    pick(t, "tree", mod="ctrl")
    t.key("ctrl-c")
    pick(t, "dst", n=2)
    until(t, lambda: title(t).startswith("dst"), "dst 로")
    t.key("ctrl-v")
    until(t, lambda: cat(t, "dst/tree/in/d.txt") == "deep\n" and cat(t, "dst/a.txt") == "one\n", "폴더째 여러 개 복사")
    t.expect(t.sh(f"readlink {D}/dst/tree/in/link").out.strip() == "d.txt", "링크는 링크로")
    t.expect(t.sh(f"test -f {D}/a.txt && test -d {D}/tree").ok, "원본은 그대로")


@test("탐색기: 잘라내기 · 붙여넣기로 옮기기 · 자기 안으로는 거절", suite="files")
def cut_paste(t):
    start(t, "echo m > mv.txt; mkdir -p box/inner")
    pick(t, "mv.txt")
    t.key("ctrl-x")
    pick(t, "box", n=2)
    until(t, lambda: title(t).startswith("box"), "box 로")
    t.key("ctrl-v")
    until(t, lambda: ls(t) == ["box"] and "mv.txt" in ls(t, D + "/box"), "옮겨졌다 (원래 자리에는 없다)")
    t.key("alt-up")
    time.sleep(1)
    pick(t, "box")
    t.key("ctrl-c")
    pick(t, "box", n=2)
    time.sleep(1)
    pick(t, "inner", n=2)
    until(t, lambda: title(t).startswith("inner"), "box/inner 로")
    t.key("ctrl-v")
    t.expect(label(t, "하위 폴더", 6), "자기 안으로는 이유를 말하고 거절")
    press(t, "확인")
    t.expect(ls(t, D + "/box/inner") == [], "아무것도 만들지 않았다")


@test("탐색기: 이름이 겹칠 때 — 취소 · 건너뛰기 · 둘 다 유지 · 바꾸기 · 폴더 병합", suite="files", timeout=240)
def conflict(t):
    start(t, "mkdir dst; echo new > c.txt; echo old > dst/c.txt; mkdir -p m dst/m; echo 1 > m/x; echo 2 > dst/m/y")
    pick(t, "c.txt")
    t.key("ctrl-c")
    pick(t, "dst", n=2)
    until(t, lambda: title(t).startswith("dst"), "dst 로")
    t.key("ctrl-v")
    t.expect(label(t, "이름이 같은 파일", 8), "충돌 창")
    t.shot("충돌")
    press(t, "취소")
    time.sleep(1)
    t.expect(cat(t, "dst/c.txt") == "old\n", "취소: 그대로")
    t.key("ctrl-v")
    press(t, name_re="파일 건너뛰기")
    time.sleep(1)
    t.expect(cat(t, "dst/c.txt") == "old\n" and ls(t, D + "/dst") == ["c.txt", "m"], "건너뛰기: 그대로")
    t.key("ctrl-v")
    press(t, name_re="둘 다 유지")
    until(t, lambda: len(ls(t, D + "/dst")) == 3, "둘 다 유지: 하나 더 생겼다")
    t.note(f"  이름: {ls(t, D + '/dst')}")
    t.expect(cat(t, "dst/c.txt") == "old\n", "둘 다 유지: 원래 것은 그대로")
    t.key("ctrl-v")
    press(t, name_re="파일 바꾸기")
    until(t, lambda: cat(t, "dst/c.txt") == "new\n", "바꾸기: 새 내용")
    t.key("alt-up")
    time.sleep(1)
    pick(t, "m")
    t.key("ctrl-c")
    pick(t, "dst", n=2)
    until(t, lambda: title(t).startswith("dst"), "다시 dst 로")
    t.key("ctrl-v")
    press(t, name_re="폴더 병합")
    until(t, lambda: ls(t, D + "/dst/m") == ["x", "y"], "병합: 양쪽 파일이 다 있다")


def _drop(t, x, y, ctrl=False):
    b = t.ui.find(app=F, role="table cell", name="zbox")
    if ctrl:
        t.q.keydown("ctrl")
        time.sleep(0.25)
    t.drag(x, y, b["x"] + 45, b["cy"], steps=25, hold=0.4)
    if ctrl:
        t.q.keyup("ctrl")


@test("탐색기: 끌어 놓기 — 옮기기 · Ctrl 로 복사 · 여러 개", suite="files")
def drag(t):
    start(t, "for i in 1 2 3 4; do echo $i > d$i.txt; done; mkdir zbox")
    _drop(t, *pick(t, "d1.txt"))
    until(t, lambda: "d1.txt" in ls(t, D + "/zbox") and "d1.txt" not in ls(t), "끌어서 폴더로 옮겼다")
    time.sleep(1)
    _drop(t, *pick(t, "d2.txt"), ctrl=True)
    until(t, lambda: "d2.txt" in ls(t, D + "/zbox"), "고른 것을 Ctrl+끌기")
    t.expect("d2.txt" in ls(t), "Ctrl+끌기는 복사 — 원본이 남는다")
    time.sleep(1)
    pick(t, "d3.txt")
    _drop(t, *pick(t, "d4.txt", mod="ctrl"), ctrl=True)
    until(t, lambda: ls(t, D + "/zbox") == ["d1.txt", "d2.txt", "d3.txt", "d4.txt"], "두 개를 골라 Ctrl+끌기 — 둘 다 복사")
    t.expect(ls(t) == ["d2.txt", "d3.txt", "d4.txt", "zbox"], "원본도 그대로")


# ── 이름 바꾸기 · 새로 만들기 ─────────────────────────────────
@test("탐색기: 이름 바꾸기 — 확장명은 안 고른다 · 확장명 바꾸면 묻는다 · 겹치면 · 못 쓰는 이름", suite="files")
def rename(t):
    start(t, "echo r > r.txt; echo o > other.txt")
    pick(t, "r.txt")
    t.key("f2")
    time.sleep(0.8)
    t.type("renamed\n")
    until(t, lambda: "renamed.txt" in ls(t), f"이름만 바뀌고 확장명은 남는다 ({ls(t)})")
    pick(t, "renamed.txt")
    t.key("f2")
    time.sleep(0.8)
    t.key("ctrl-a")
    t.type("renamed.md\n")
    t.expect(label(t, "확장명을 변경", 5), "확장명을 바꾸면 묻는다")
    press(t, "아니요")
    t.expect("renamed.txt" in ls(t), "아니요: 그대로")
    pick(t, "renamed.txt")
    t.key("f2")
    time.sleep(0.8)
    t.key("ctrl-a")
    t.type("other.txt\n")
    time.sleep(1.2)
    t.shot("겹침")
    t.expect(cat(t, "other.txt") == "o\n" and cat(t, "renamed.txt") == "r\n", "겹치는 이름: 둘 다 안 잃는다")
    t.expect(t.ui.find(app=F, role="button", name="확인"), "겹치면 알린다")
    press(t, "확인")
    t.key("esc")
    pick(t, "renamed.txt")
    t.key("f2")
    time.sleep(0.8)
    t.key("ctrl-a")
    t.type("a/b.txt\n")
    time.sleep(1.2)
    t.shot("못쓰는이름")
    t.expect(sorted(ls(t)) == ["other.txt", "renamed.txt"], "'/' 가 든 이름은 거절")
    t.expect(t.ui.find(app=F, role="button", name="확인"), "까닭을 알린다")


@test("탐색기: 새 폴더 · 새 텍스트 문서 · 이름 겹치면 (2)", suite="files")
def create(t):
    w = start(t)
    for _ in range(2):
        t.key("ctrl-shift-n")
        time.sleep(1.2)
        t.key("ret")
        time.sleep(0.6)
    t.expect(sorted(ls(t)) == ["새 폴더", "새 폴더 (2)"], f"새 폴더 두 개 ({ls(t)})")
    t.click(w["at"][0] + w["size"][0] - 120, w["at"][1] + w["size"][1] - 80, btn="right")
    menu(t, "새로 만들기", "텍스트 문서")
    time.sleep(1)
    t.key("ret")
    until(t, lambda: any(n.endswith(".txt") for n in ls(t)), f"빈 자리 메뉴 → 새 텍스트 문서 ({ls(t)})")


# ── 휴지통 · 지우기 ──────────────────────────────────────────
@test("탐색기: 휴지통 — 보내기 · 복원 · 영구 삭제 묻기 · 비우기", suite="files", timeout=240)
def trash(t):
    t.sh("gio trash --empty")
    start(t, "echo t > tt.txt; echo k > keep.txt; mkdir td; echo z > td/z")
    pick(t, "tt.txt")
    pick(t, "td", mod="ctrl")
    t.key("delete")
    until(t, lambda: ls(t) == ["keep.txt"], "파일과 폴더가 휴지통으로")
    t.key("ctrl-l")
    time.sleep(0.5)
    t.key("ctrl-a")
    t.type("trash:///\n")
    until(t, lambda: "휴지통" in title(t), "휴지통 열기")
    time.sleep(1)
    t.key("ctrl-shift-6")
    time.sleep(0.8)
    t.shot("휴지통")
    ctx(t, "td", "복원")
    until(t, lambda: cat(t, "td/z") == "z\n", "폴더 복원 — 안의 파일까지")
    pick(t, "tt.txt")
    t.key("delete")
    t.expect(label(t, "영구", 6), "휴지통에서 지우면 묻는다")
    press(t, "아니요")
    t.expect("tt.txt" in cells(t), "아니요: 남아 있다")
    pick(t, "tt.txt")
    t.key("delete")
    press(t, "예")
    until(t, lambda: t.sh("gio trash --list | wc -l").out.strip() == "0", "예: 없어졌다")
    t.key("alt-left")
    until(t, lambda: title(t).startswith("mmf"), "원래 폴더로")
    pick(t, "keep.txt")
    t.key("shift-delete")
    t.expect(label(t, "영구", 6), "Shift+Delete 는 묻는다")
    t.key("ret")
    time.sleep(1)
    t.expect("keep.txt" in ls(t), "기본 단추(Enter)는 '아니요'")
    pick(t, "keep.txt")
    t.key("delete")
    until(t, lambda: "keep.txt" not in ls(t), "다시 휴지통으로")
    t.key("ctrl-l")
    time.sleep(0.5)
    t.key("ctrl-a")
    t.type("trash:///\n")
    until(t, lambda: "keep.txt" in cells(t), "휴지통에 보인다")
    w = t.window(F)
    t.click(w["at"][0] + w["size"][0] - 120, w["at"][1] + w["size"][1] - 80, btn="right")
    menu(t, "휴지통 비우기")
    press(t, "예")
    until(t, lambda: t.sh("gio trash --list | wc -l").out.strip() == "0", "휴지통을 비웠다")


def _bg_menu(t):
    w = t.window(F)
    t.click(w["at"][0] + w["size"][0] - 120, w["at"][1] + w["size"][1] - 80, btn="right")
    time.sleep(0.6)
    return [m["name"] for m in t.ui.find(app=F, role="menu item", all=True) or []]


@test("탐색기: 되돌리기 — 삭제 · 이동 · 이름 바꾸기 · 복사 · 새 폴더, 다시 실행, 메뉴", suite="files", timeout=240)
def undo(t):
    t.sh("gio trash --empty")
    start(t, "echo u > u.txt; echo v > v.txt; mkdir zbox")
    names = _bg_menu(t)
    t.key("esc")
    t.expect("실행 취소" in names, f"한 일이 없으면 이름 없이 흐리게 ({names})")
    pick(t, "u.txt")
    t.key("delete")
    until(t, lambda: "u.txt" not in ls(t), "휴지통으로")
    t.key("ctrl-z")
    until(t, lambda: cat(t, "u.txt") == "u\n", "Ctrl+Z — 삭제를 되돌렸다")
    t.expect(label(t, "삭제를 되돌렸습니다", 4), "무엇을 되돌렸는지 알린다")
    t.key("ctrl-y")
    until(t, lambda: "u.txt" not in ls(t), "Ctrl+Y — 다시 삭제")
    t.key("ctrl-z")
    until(t, lambda: cat(t, "u.txt") == "u\n", "곧바로 또 되돌려도 찾는다")
    time.sleep(0.8)
    _drop(t, *pick(t, "v.txt"))
    until(t, lambda: ls(t, D + "/zbox") == ["v.txt"], "끌어서 옮겼다")
    names = _bg_menu(t)
    t.shot("메뉴")
    t.expect("실행 취소: 이동" in names, f"메뉴가 무엇인지 말한다 ({names[:8]})")
    menu(t, "실행 취소: 이동")
    until(t, lambda: cat(t, "v.txt") == "v\n" and ls(t, D + "/zbox") == [], "메뉴로 이동을 되돌렸다")
    pick(t, "v.txt")
    t.key("f2")
    time.sleep(0.8)
    t.type("renamed")
    t.key("ctrl-z")
    time.sleep(0.5)
    t.expect("v.txt" in ls(t) and "u.txt" in ls(t), "이름 칸에서 누른 Ctrl+Z 는 파일을 건드리지 않는다")
    t.key("esc")
    time.sleep(0.4)
    pick(t, "v.txt")
    t.key("f2")
    time.sleep(0.8)
    t.type("renamed\n")
    until(t, lambda: "renamed.txt" in ls(t), "이름을 바꿨다")
    t.key("ctrl-z")
    until(t, lambda: "v.txt" in ls(t) and "renamed.txt" not in ls(t), "이름 바꾸기를 되돌렸다")
    time.sleep(0.8)
    pick(t, "u.txt")
    t.key("ctrl-c", "ctrl-v")
    until(t, lambda: "u - 복사본.txt" in ls(t), "복사본")
    t.key("ctrl-z")
    until(t, lambda: "u - 복사본.txt" not in ls(t), "복사를 되돌렸다")
    t.expect("복사본" in t.sh("gio trash --list").out, "복사본은 아예 지우지 않고 휴지통에 있다")
    t.key("ctrl-shift-n")
    time.sleep(1.2)
    t.key("ret")
    until(t, lambda: "새 폴더" in ls(t), "새 폴더")
    time.sleep(0.6)
    t.key("ctrl-z")
    until(t, lambda: sorted(ls(t)) == ["u.txt", "v.txt", "zbox"], "새 폴더를 되돌렸다 — 처음과 같다")


@test("탐색기: 되돌리기 — 원래 자리에 같은 이름 · 그사이 사라진 것 · 다른 창에서 · 폴더째", suite="files", timeout=240)
def undo_hard(t):
    start(t, "mkdir -p zbox tree/a/b; echo 1 > m.txt; echo deep > tree/a/b/c; mkdir tree/empty")
    _drop(t, *pick(t, "m.txt"))
    until(t, lambda: ls(t, D + "/zbox") == ["m.txt"], "옮겼다")
    t.sh(f"echo other > {D}/m.txt")
    time.sleep(1)
    t.key("ctrl-z")
    t.expect(label(t, "이름이 같은 파일", 8), "원래 자리에 같은 이름이 있으면 묻는다")
    t.shot("겹침")
    press(t, name_re="둘 다 유지")
    until(t, lambda: len([n for n in ls(t) if n.startswith("m")]) == 2, "둘 다 남는다")
    t.expect(cat(t, "m.txt") == "other\n", "있던 것을 덮어쓰지 않는다")
    time.sleep(0.8)
    pick(t, "tree")
    t.key("delete")
    until(t, lambda: "tree" not in ls(t), "폴더째 삭제")
    t.key("ctrl-n")
    until(t, lambda: len(t.clients(F)) == 2, "다른 창")
    time.sleep(1.2)
    t.key("ctrl-z")
    until(t, lambda: cat(t, "tree/a/b/c") == "deep\n" and "empty" in ls(t, D + "/tree"), "다른 창에서 되돌려도 폴더째 돌아온다")
    t.key("ctrl-w")
    until(t, lambda: len(t.clients(F)) == 1, "그 창을 닫고")
    pick(t, "m.txt")
    t.key("delete")
    until(t, lambda: "m.txt" not in ls(t), "하나 삭제")
    t.sh("gio trash --empty")
    t.key("ctrl-z")
    t.expect(label(t, "찾을 수 없어", 8), "휴지통을 비웠으면 못 되돌린다고 말한다")
    press(t, "확인")
    t.expect(not label(t, "되돌렸습니다", 1), "못 했는데 했다고 하지 않는다")


@test("탐색기: 되돌리기 무작위 — 마구 섞은 작업을 모두 되돌리면 처음과 같은가", suite="files", timeout=400, slow=True)
def undo_fuzz(t):
    import os
    import random
    from mm import remote
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    remote.push(os.path.join(here, "mm", "agent", "undo_fuzz.py"), "/tmp/undo_fuzz.py")
    t.after(lambda: (t.root("umount /mnt/mmfz; rm -rf /var/tmp/mmfz.img /mnt/mmfz; true"), t.sh(f"rm -rf {D}-fz; gio trash --empty")))
    t.expect(t.root(f"umount /mnt/mmfz 2>/dev/null; mkdir -p /mnt/mmfz && truncate -s 200M /var/tmp/mmfz.img && mkfs.ext4 -qF /var/tmp/mmfz.img && "
                    f"mount -o loop /var/tmp/mmfz.img /mnt/mmfz && chown {USER} /mnt/mmfz").ok, "다른 디스크")
    seed = random.randrange(10 ** 6)
    for other in ("", "/mnt/mmfz"):
        r = t.sh(f"mkdir -p {D}-fz; python3 /tmp/undo_fuzz.py {D}-fz 20 {seed} {other} 2>&1 | tail -40", timeout=180)
        t.expect("✓" in r.out, f"{'디스크 둘' if other else '디스크 하나'} — {r.out.strip()[-1500:]}")


# ── 압축 ─────────────────────────────────────────────────────
@test("탐색기: 압축하고 풀기 — 한글 이름 · 폴더째 · 내용이 같은가", suite="files", timeout=240)
def zips(t):
    start(t, "mkdir -p src/안쪽; echo 가나다 > 'src/안쪽/한글 파일.txt'; head -c 300000 /dev/urandom > src/r.bin; : > src/empty")
    ctx(t, "src", "압축(ZIP) 파일로 보내기")
    until(t, lambda: "src.zip" in ls(t), "src.zip", 15)
    time.sleep(1)
    t.key("esc")
    t.expect(t.sh(f"cd {D}; python3 -c \"import zipfile;z=zipfile.ZipFile('src.zip');print(z.testzip(),sorted(z.namelist()))\"")
             .out.startswith("None"), "zip 이 온전하다")
    t.sh(f"mv {D}/src {D}/orig")
    time.sleep(1.5)
    ctx(t, "src.zip", "압축 풀기")
    t.shot("풀기창")
    press(t, "압축 풀기")
    until(t, lambda: t.sh(f"cd {D}; p=$(find . -name r.bin -not -path './orig/*' | head -1); diff -r orig $(dirname $p)").ok,
          "푼 것이 원본과 같다", 15)
    t.note(f"  푼 자리: {t.sh(f'cd {D}; find . -not -path ./orig* | sort').out.split()[:9]}")


@test("탐색기: 다른 데서 온 압축 — 윈도우 한글(CP949) zip · tar.gz · 7z · 밖으로 나가는 경로", suite="files", timeout=300)
def foreign_archives(t):
    start(t, r'''python3 - <<'P'
import zipfile, tarfile, io
z = zipfile.ZipFile("win.zip", "w")
i = zipfile.ZipInfo("X"*8 + ".txt"); z.writestr(i, "윈도우"); z.close()
b = open("win.zip", "rb").read().replace(b"X"*8, "한글문서".encode("cp949")); open("win.zip", "wb").write(b)
z = zipfile.ZipFile("slip.zip", "w"); z.writestr("../../mm-escaped.txt", "bad"); z.writestr("ok.txt", "ok"); z.close()
t = tarfile.open("t.tar.gz", "w:gz"); i = tarfile.TarInfo("tdir/t.txt"); i.size = 3; t.addfile(i, io.BytesIO(b"tar")); t.close()
P
mkdir s7; echo seven > s7/7.txt; bsdtar --format 7zip -cf seven.7z s7; rm -r s7''')
    for arc, find, want in (("win.zip", "한글문서.txt", "윈도우"), ("t.tar.gz", "t.txt", "tar"), ("seven.7z", "7.txt", "seven")):
        ctx(t, arc, "압축 풀기")
        press(t, "압축 풀기")
        until(t, lambda: t.sh(f"cat \"$(find {D} -name {Q(find)} | head -1)\"").out.strip() == want, f"{arc} → {find}", 12)
        time.sleep(1.5)
        for c in t.clients(F)[1:] if len(t.clients(F)) > 1 else []:
            t.note(f"  뜬 창: {c.get('title')}")
        t.sh(f"pkill -f '[/]usr/bin/sekai-files'; find {D} -mindepth 1 -maxdepth 1 -type d -exec rm -r {{}} +")
        t.launch(f"sekai-files {D}", F)
        time.sleep(1.8)
    ctx(t, "slip.zip", "압축 풀기")
    press(t, "압축 풀기")
    time.sleep(3)
    t.shot("탈출zip")
    esc = t.sh(f"find /home/{USER} -name mm-escaped.txt -not -path '{D}/*'; ls {D}/mm-escaped.txt 2>/dev/null").out.strip()
    t.sh(f"rm -f /home/{USER}/mm-escaped.txt")
    t.expect(not esc, f"../ 로 풀 폴더 밖에 쓰지 않는다 ({esc})")


# ── 찾기 · 속성 · 열기 ────────────────────────────────────────
@test("탐색기: 찾기 — 하위 폴더까지 · 지우면 돌아온다 · 파일 위치 열기", suite="files")
def search(t):
    start(t, "mkdir -p p/q; echo 1 > p/q/needle-one.txt; echo 2 > needle-two.md; echo 3 > other.txt")
    t.key("ctrl-f")
    time.sleep(0.5)
    t.type("needle")
    until(t, lambda: {"needle-one.txt", "needle-two.md"} <= set(cells(t)) and "other.txt" not in cells(t),
          f"하위 폴더의 것까지 찾는다 ({cells(t)})", 10)
    t.shot("찾기")
    ctx(t, "needle-one.txt", "파일 위치 열기")
    until(t, lambda: title(t).startswith("q"), "담긴 폴더로")
    t.expect(label(t, "1개 항목 선택", 4), "그 파일이 골라져 있다")


@test("탐색기: 속성 — 파일 크기 · 폴더 안 개수 · 실행 권한 없이 닫힘", suite="files")
def props(t):
    start(t, "head -c 12345 /dev/zero > size.bin; mkdir -p many/sub; for i in 1 2 3; do echo $i > many/$i; done; echo 4 > many/sub/4")
    pick(t, "size.bin")
    t.key("alt-ret")
    t.expect(t.wait(lambda: any("size.bin 속성" in c.get("title", "") for c in t.clients()), 6), "속성 창")
    time.sleep(0.8)
    t.shot("속성")
    t.expect(label(t, "12,345", 5), "정확한 크기 12,345")
    t.key("esc")
    t.expect(t.wait(lambda: not any("속성" in c.get("title", "") for c in t.clients()), 5), "Esc 로 닫힌다")
    pick(t, "many")
    t.key("alt-ret")
    t.expect(label(t, "파일 4개.*폴더 1개|4개.*1개", 8), "폴더 안: 파일 4개, 폴더 1개")
    t.shot("폴더속성")
    t.key("esc")


@test("탐색기: 파일 열기 — 글은 메모장, 그림은 사진", suite="files")
def opening(t):
    start(t, "echo hello > note.txt; cp /usr/share/icons/hicolor/48x48/apps/$(ls /usr/share/icons/hicolor/48x48/apps | grep png$ | head -1) pic.png")
    t.after(lambda: t.sh("pkill -f '[/]usr/bin/sekai-notepad'; pkill -f '[/]usr/bin/sekai-photos'; true"))
    pick(t, "note.txt", n=2)
    until(t, lambda: any("note" in c.get("title", "") and c.get("class") != F for c in t.clients()), "두 번 눌러 메모장", 12)
    t.sh("pkill -f '[/]usr/bin/sekai-notepad'; true")
    time.sleep(1)
    pick(t, "pic.png")
    t.key("ret")
    until(t, lambda: any("pic" in c.get("title", "") and c.get("class") != F for c in t.clients()), "Enter 로 사진", 12)


@test("탐색기: 경로 복사 · 터미널에서 열기", suite="files")
def path_terminal(t):
    start(t, "mkdir 'my dir'; echo p > 'my dir/p q.txt'")
    conf = f"/home/{USER}/.config/sekai/nenerobo.json"      # 지난 시험이 남긴 프로필(명령이 htop)이 기본일 수 있다
    t.sh(f"pkill -f '[/]usr/bin/sekai-terminal'; rm -f /tmp/mm-pwd; mv {conf} {conf}.mm 2>/dev/null; true")
    t.after(lambda: t.sh(f"mv {conf}.mm {conf} 2>/dev/null; true"))
    ctx(t, "my dir", "경로 복사")
    got = t.sh("timeout 3 wl-paste -n").out
    t.expect(f"{D}/my dir" in got, f"경로 복사 ({got!r})")
    ctx(t, "my dir", "터미널에서 열기")
    t.after(lambda: t.sh("pkill -f '[/]usr/bin/sekai-terminal'; pkill nenerobo; true"))
    t.expect(t.window("org.sekaios.Nenerobo", 12), "터미널 창")
    time.sleep(2)
    t.type("pwd > /tmp/mm-pwd\n")
    until(t, lambda: t.sh("cat /tmp/mm-pwd").out.strip() == f"{D}/my dir", "터미널이 그 폴더에서 열렸다")
    t.type("exit\n")


# ── 바깥에서 바뀐 것 · 권한 · 극단 ─────────────────────────────
@test("탐색기: 밖에서 바뀌면 따라간다 · 보던 폴더가 사라지면", suite="files")
def watching(t):
    start(t, "mkdir live; echo 1 > live/one", at=f"{D}/live")
    t.sh(f"echo 2 > {D}/live/two")
    until(t, lambda: "two" in cells(t), "새 파일이 저절로 나타난다")
    t.sh(f"mv {D}/live/two {D}/live/three; rm {D}/live/one")
    until(t, lambda: cells(t) == ["three"], f"이름 바뀜·지워짐도 ({cells(t)})")
    t.sh(f"rm -r {D}/live")
    until(t, lambda: not title(t).startswith("live"), "보던 폴더가 사라지면 나온다")
    t.note(f"  간 곳: {title(t)}")


@test("탐색기: 권한 없는 곳 — 못 읽는 폴더 · 못 쓰는 곳에 붙여넣기", suite="files")
def permissions(t):
    start(t, "echo s > s.txt; mkdir locked; chmod 000 locked")
    pick(t, "locked", n=2)
    time.sleep(1.5)
    t.shot("못읽음")
    t.expect(label(t, "권한|액세스", 5), "못 읽는 폴더는 까닭을 말한다")
    b = t.ui.find(app=F, role="button", name="확인")
    if b:
        t.click(b["cx"], b["cy"])
    t.sh("pkill -f '[/]usr/bin/sekai-files'; true")
    t.launch(f"sekai-files {D}", F)
    time.sleep(1.5)
    pick(t, "s.txt")
    t.key("ctrl-c")
    t.key("ctrl-l")
    time.sleep(0.5)
    t.key("ctrl-a")
    t.type("/usr/share\n")
    until(t, lambda: title(t).startswith("share"), "/usr/share 로")
    t.key("ctrl-v")
    time.sleep(2.5)
    t.shot("못쓰는곳")
    t.expect(not t.sh("test -e /usr/share/s.txt").ok, "쓰지 않았다")
    said = label(t, "권한|관리자|액세스|쓸 수 없", 4)
    if said:
        t.note(f"✓ 까닭: {said['name'][:80]}")
    else:
        t.finding("쓸 수 없는 폴더에 붙여넣으면 아무 말이 없다")


@test("탐색기: 이상한 이름 — 줄바꿈 · 빼기로 시작 · 이모지 · 깨진 글자 · 아주 긴 이름", suite="files")
def weird_names(t):
    start(t, r'''python3 - <<'P'
import os
for n in (b"-rf", b"new\nline.txt", "🎄트리.txt".encode(), b"bad\xff\xfe.txt", b"L"*250, b" lead", b"%41.txt", b"a&b<c>.txt"):
    open(n, "w").write("x")
os.mkdir("out")
P''')
    t.shot("목록")
    t.expect(label(t, "항목 9개", 5), "아홉 개가 다 보인다")
    pick(t, "out")
    t.key("ctrl-a")
    pick(t, "out", mod="ctrl")
    t.expect(label(t, "8개 항목 선택", 4), "폴더만 빼고 8개")
    t.key("ctrl-c")
    pick(t, "out", n=2)
    until(t, lambda: title(t).startswith("out"), "out 으로")
    t.key("ctrl-v")
    until(t, lambda: t.sh(f"cd {D}; python3 -c \"import os;print(len(os.listdir(b'out')), set(os.listdir(b'.'))-{{b'out'}}==set(os.listdir(b'out')))\"")
          .out.strip() == "8 True", "이름이 한 바이트도 안 바뀌고 복사됐다")
    t.key("ctrl-a")
    t.key("shift-delete")
    press(t, "예")
    until(t, lambda: t.sh(f"ls -A {D}/out | wc -l").out.strip() == "0", "모두 지워진다")
    t.expect(t.sh(f"ls -A {D} | grep -c .").out.strip() == "10", "바깥 것은 그대로 (줄바꿈 이름은 두 줄)")


@test("탐색기: 파일 5,000개 폴더 — 여는 시간 · 모두 고르기", suite="files")
def big_folder(t):
    t.sh(f"rm -rf {D}-big; mkdir {D}-big; cd {D}-big; python3 -c \"[open(f'file{{i:05d}}.txt','w').close() for i in range(5000)]\"")
    t.after(lambda: t.sh(f"rm -rf {D}-big"))
    start(t)
    t.key("ctrl-l")
    time.sleep(0.5)
    t.key("ctrl-a")
    t.type(f"{D}-big")
    t0 = time.time()
    t.key("ret")
    t.expect(label(t, "항목 5,?000개", 20), "5,000개가 다 읽혔다")
    s = time.time() - t0
    t.note(f"  {s:.1f}초")
    t.expect(s < 6, f"6초 안 ({s:.1f}초)")
    t.key("ctrl-a")
    t.expect(label(t, "5,?000개 항목 선택", 8), "모두 고르기")
    t.type("file04999")
    t.expect(label(t, "1개 항목 선택", 6), "글자를 쳐 끝으로")
    t.shot("끝")


@test("탐색기: 가득 찬 디스크에 복사 — 까닭을 말하고 반쪽 파일을 남기지 않는다", suite="files")
def disk_full(t):
    start(t, "head -c 60000000 /dev/urandom > big.bin; mkdir small")
    t.expect(t.root(f"mount -t tmpfs -o size=20m,uid=1000,mode=755 mmsmall {D}/small").ok, "20MB 짜리 디스크")
    t.after(lambda: t.root(f"umount {D}/small; true"))
    pick(t, "big.bin")
    t.key("ctrl-c")
    pick(t, "small", n=2)
    until(t, lambda: title(t).startswith("small"), "small 로")
    t.key("ctrl-v")
    said = label(t, "공간|여유|가득", 12)
    t.shot("가득")
    t.expect(said, "공간이 모자라다고 말한다")
    t.note(f"  {said['name'][:80]}")
    t.expect(t.ui.click(app=F, role="button", name_re="^(취소|건너뛰기|확인)$", timeout=5), "창을 닫는다")
    until(t, lambda: ls(t, D + "/small") == [], f"반쪽 파일이 남지 않는다 ({ls(t, D + '/small')})")
    t.expect(t.sh(f"stat -c %s {D}/big.bin").out.strip() == "60000000", "원본은 그대로")
    t.sh("pkill -f '[/]usr/bin/sekai-files'; true")
    time.sleep(1)


@test("탐색기: 큰 파일 복사 — 진행 창 · 도중에 취소하면 반쪽이 안 남는다", suite="files", timeout=240)
def copy_cancel(t):
    start(t, "mkdir slow; head -c 200000000 /dev/urandom > huge.bin")
    # 쓰기마다 40ms 를 기다리는 디스크 (dm-delay) — 빠른 디스크면 취소하기 전에 복사가 끝나 버린다
    r = t.root(f"modprobe dm-delay; truncate -s 600M /var/tmp/mm-slow.img && mkfs.ext4 -q /var/tmp/mm-slow.img && "
               f"L=$(losetup -f --show /var/tmp/mm-slow.img) && echo $L > /run/mm-loop && "
               f"dmsetup create mmslow --table \"0 $(blockdev --getsz $L) delay $L 0 0 $L 0 40\" && "
               f"mount -o sync /dev/mapper/mmslow {D}/slow && rmdir {D}/slow/lost+found; chown {USER} {D}/slow")
    t.expect(t.sh(f"mountpoint -q {D}/slow").ok, f"느린 디스크 ({r.err[-160:]})")
    t.after(lambda: (t.sh("pkill -f '[/]usr/bin/sekai-files'; true"), t.root(
        f"umount {D}/slow; dmsetup remove --retry mmslow; losetup -d $(cat /run/mm-loop); rm -f /var/tmp/mm-slow.img /run/mm-loop; true")))
    pick(t, "huge.bin")
    t.key("ctrl-c")
    pick(t, "slow", n=2)
    until(t, lambda: "볼륨" in title(t) or title(t).startswith("slow"), "slow 로")
    t.key("ctrl-v")
    c = t.ui.wait(app=F, role="button", name_re="취소", timeout=10)
    t.shot("진행")
    t.expect(c, "진행 창과 취소 단추")
    t.click(c["cx"], c["cy"])
    size = t.sh(f"stat -c %s {D}/slow/huge.bin").out.strip()
    t.expect(size != "200000000", f"복사 도중에 취소했다 (그때 {size or '이미 지워짐'})")
    until(t, lambda: ls(t, D + "/slow") == [], f"취소하면 반쪽이 안 남는다 ({ls(t, D + '/slow')})", 20)
    until(t, lambda: len(t.clients(F)) == 1, "진행 창이 닫혔다")
    t.expect(t.sh(f"stat -c %s {D}/huge.bin").out.strip() == "200000000", "원본은 그대로")


@test("탐색기: 홈 · 내 PC · 왼쪽 창으로 이동", suite="files")
def pages(t):
    start(t, details=False)
    for name, want in (("내 PC", "내 PC"), ("홈", "홈"), ("다운로드", "다운로드"), ("휴지통", "휴지통")):
        n = t.ui.wait(app=F, role="list item", name=name, timeout=5)
        t.expect(n, f"왼쪽 창의 {name}")
        t.click(n["cx"], n["cy"])
        until(t, lambda: want in title(t), f"{name} 으로")
        time.sleep(0.6)
        t.shot(name.replace(" ", ""))
    un = t.ui.unnamed(F) or []
    if un:
        t.finding(f"이름 없는 단추 {len(un)}개: {str(un)[:200]}")


def _tip(t, x, y, rx, timeout=5):
    """마우스를 올려 두면 뜨는 풍선의 글 — rx 가 든 것이 뜰 때까지. 풍선 창은 접근성 정보에 없어 탐색기의 개발용
    기록(SEKAI_DEBUG)을 읽는다 — 그래서 _debug 로 띄운 뒤에만"""
    t.sh(f": > {LOG}")
    for d in (30, 15, 5, 0):
        t.q.move(x - d, y)
        time.sleep(0.05)

    def last():
        ls_ = [ln.split("풍선 ", 1)[1] for ln in t.sh(f"cat {LOG}").out.splitlines() if "풍선 " in ln]
        return ls_[-1] if ls_ and rx in ls_[-1] else None
    return t.wait(last, timeout)


LOG = "/tmp/mm-files.log"


def _debug(t, setup="", at=D):
    """start 와 같다 — 풍선 글을 적게 띄운다"""
    start(t, setup, details=False)
    t.sh("pkill -f '[/]usr/bin/sekai-files'; true")
    t.gone(F, 5)
    t.sh(f"(SEKAI_DEBUG=1 setsid sekai-files {at} > {LOG} 2>&1 < /dev/null &)")
    t.expect(t.window(F, 15), "탐색기 창 (기록 켬)")
    time.sleep(1.5)
    t.key("ctrl-shift-6")
    time.sleep(0.8)


def _lit(t, n, before):
    """그 칸의 바탕이 마우스를 올리기 전과 달라졌나 (칸 왼쪽 위 안쪽 한 점)"""
    from PIL import Image
    x, y = int(n["x"]) + 6, int(n["y"]) + 12
    import os
    a, b = (Image.open(os.path.join(t.outdir, "shots", f)).convert("RGB").getpixel((x, y)) for f in (before, t.shot("올림")))
    return a, b


@test("탐색기: 홈·내 PC·왼쪽 창 — 마우스를 올리면 밝아지고, 올려 두면 정보가 뜬다", suite="files")
def home_hover(t):
    # 최근 항목 하나 · 안에 든 것을 아는 폴더 하나
    m = t.sh("xdg-user-dir MUSIC").out.strip()
    t.expect(m and m != f"/home/{USER}", f"음악 폴더 ({m})")
    t.sh(f"mkdir -p {m}/mm-가 {m}/mm-나; echo 1 > {m}/mm-노래.txt")
    t.after(lambda: t.sh(f"rm -rf {m}/mm-*"))
    _debug(t, "head -c 2345 /dev/zero > recent-one.txt")
    t.sh(f"""python3 - <<'P'
import gi; gi.require_version('Gtk','3.0')
from gi.repository import Gtk, GLib
Gtk.RecentManager.get_default().add_item('file://{D}/recent-one.txt')
GLib.timeout_add(700, Gtk.main_quit); Gtk.main()
P""")
    h = t.ui.wait(app=F, role="list item", name="홈", timeout=5)
    t.click(h["cx"], h["cy"])
    until(t, lambda: "홈" in title(t), "홈")
    time.sleep(1)
    ns = [x for x in t.ui.find(app=F, role="label", name="음악", all=True) or [] if x.get("cx") is not None]
    n = max(ns, key=lambda x: x["x"])
    before = t.shot("전")
    s = _tip(t, n["x"] + 20, n["cy"], "폴더 2개")
    t.shot("즐겨찾기")
    t.expect(s and "mm-가" in s and "파일 1개: mm-노래.txt" in s and f"위치: {m}" in s, f"즐겨찾기 폴더의 풍선 ({s!r})")
    a, b = _lit(t, dict(n, x=n["x"] - 60), before)
    t.expect(a != b, f"즐겨찾기 칸이 밝아진다 ({a} → {b})")
    r = t.ui.wait(app=F, role="table cell", name="recent-one.txt", timeout=6)
    t.expect(r, "최근 항목에 있다")
    s = _tip(t, r["x"] + 60, r["cy"], "2.3 KB")
    t.shot("최근")
    t.expect(s and "항목 종류: 텍스트 문서" in s and f"위치: {D}" in s, f"최근 항목의 풍선 ({s!r})")
    ns = [x for x in t.ui.find(app=F, role="list item", name="음악", all=True) or [] if x.get("cx") is not None]
    s = _tip(t, min(x["cx"] for x in ns), ns[0]["cy"], "폴더 2개")
    t.expect(s, f"왼쪽 창 폴더의 풍선 ({s!r})")
    p = t.ui.wait(app=F, role="list item", name="내 PC", timeout=5)
    t.click(p["cx"], p["cy"])
    until(t, lambda: "내 PC" in title(t), "내 PC")
    time.sleep(1.2)
    d = max((x for x in t.ui.find(app=F, role="label", name_re="로컬 디스크", all=True) or [] if x.get("cx") is not None),
            key=lambda x: x["x"])
    s = _tip(t, d["x"] + 40, d["cy"], "전체 크기")
    t.shot("드라이브")
    t.expect(s and "사용 가능한 공간" in s and "파일 시스템" in s, f"드라이브의 풍선 ({s!r})")


@test("탐색기: 창 단추 — 마우스를 올린 칸이 창 맨 위와 오른쪽 끝까지 찬다", suite="files")
def captions(t):
    import os
    from PIL import Image
    w = start(t, details=False)
    x0, y0, ww = w["at"][0], w["at"][1], w["size"][0]
    b = t.ui.find(app=F, role="button", name="닫기")
    t.q.move(b["cx"] - 60, b["cy"])
    time.sleep(0.2)
    t.q.move(b["cx"], b["cy"])
    time.sleep(0.6)
    im = Image.open(os.path.join(t.outdir, "shots", t.shot("닫기"))).convert("RGB")

    def red(x, y):
        r, g, bl = im.getpixel((x, y))
        return r > 150 and g < 90 and bl < 90
    top = [red(b["cx"], y0 + d) for d in (1, 2, 4)]
    t.expect(top[1] and top[2], f"맨 위까지 빨갛다 ({[im.getpixel((b['cx'], y0 + d)) for d in (0, 1, 2, 4)]})")
    t.expect(red(x0 + ww - 3, b["cy"]), "오른쪽 끝까지")
    t.expect(not red(x0 + ww - 1, y0 - 1) and not red(x0 + ww, y0), "둥근 모서리 밖으로 나오지 않는다")
    t.click(x0 + ww - 12, y0 + 3)
    t.expect(t.gone(F, 5), "오른쪽 위 구석을 눌러도 닫힌다")


@test("탐색기: 폴더 화면의 폴더 풍선 — 안에 든 것 · 빈 폴더 · 권한 없는 폴더", suite="files")
def folder_tips(t):
    _debug(t, "mkdir -p full/sub1 empty locked; for i in 1 2 3 4 5; do echo > full/f$i.txt; done; chmod 000 locked")
    for name, rx in (("full", "폴더 1개: sub1"), ("empty", "비어 있음"), ("locked", "권한이 없습니다")):
        c = t.ui.find(app=F, role="table cell", name=name)
        s = _tip(t, c["x"] + 45, c["cy"], rx)
        t.expect(s and s.startswith(name), f"{name} ({s!r})")
        if name == "full":
            t.shot("폴더")
            t.expect("파일 5개: f1.txt, f2.txt, f3.txt …" in s, "이름은 세 개까지")
    t.sh(f"chmod 755 {D}/locked")
