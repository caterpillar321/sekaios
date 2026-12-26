#!/usr/bin/env python3
"""되돌리기 무작위 시험 — VM 안에서 사용자로 (화면 없이 fileops · fileundo 만).

    undo_fuzz.py 폴더 [판 수] [씨앗] [다른 디스크의 폴더]

판마다: 무작위 나무를 만들고 → 이동·복사·이름 바꾸기·새로 만들기·삭제를 여러 번 → 끝 모습을 찍고
  → 모두 되돌려 처음과 똑같은지 → 모두 다시 실행해 끝과 똑같은지 → 다시 모두 되돌려 처음과 똑같은지.
비교는 이름·종류·내용·링크 대상까지. 다른 디스크를 주면 디스크를 건너는 이동(복사한 뒤 지우기)도 섞는다."""
import os
import random
import shutil
import sys

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib  # noqa: E402

from sekaishell import fileops as F, fileundo as U  # noqa: E402

ROOT = os.path.abspath(sys.argv[1])
ROUNDS = int(sys.argv[2]) if len(sys.argv) > 2 else 20
SEED = int(sys.argv[3]) if len(sys.argv) > 3 else 1
ROOTS = [ROOT] + sys.argv[4:5]
NAMES = ["a", "b", "가", "나 다.txt", "x.tar.gz", "-rf", "e🎄", ".hid", "c.txt", "d"]
R = random.Random(SEED)


def conflict(self, name, s, d, keep, nested=False):
    """묻는 창 대신 무작위로 답한다 — 덮어쓰기는 뺀다 (되돌려도 옛 파일은 없다)"""
    both = s["dir"] and d["dir"]
    return R.choice(["merge", "merge", "skip", "keep"] if both else ["skip", "keep"])


def error(self, err, name, what, reason=None, can_retry=True):
    raise SystemExit(f"뜻밖의 오류: {what} {name}: {err or reason}")


F.Job.conflict, F.Job.error = conflict, error
F.Job._maybe_show = lambda self: False       # 진행 창 없이
F.notice = lambda *a, **k: print("  알림:", a[2:])


def snap():
    out = {}
    for i, root in enumerate(ROOTS):
        for d, ds, fs in os.walk(root):
            ds[:] = [n for n in ds if not (d == root and (n == "lost+found" or n.startswith(".Trash")))]
            for n in ds + fs:
                p = os.path.join(d, n)
                k = (i, os.path.relpath(p, root))
                if os.path.islink(p):
                    out[k] = "→" + os.readlink(p)
                elif os.path.isdir(p):
                    out[k] = "폴더"
                else:
                    with open(p, "rb") as f:
                        out[k] = f.read()
    return out


def everything():
    fs, ds = [], list(ROOTS)
    for root in ROOTS:
        for d, sub, files in os.walk(root):
            sub[:] = [n for n in sub if not (d == root and (n == "lost+found" or n.startswith(".Trash")))]
            fs += [os.path.join(d, n) for n in sub + files]
            ds += [os.path.join(d, n) for n in sub if not os.path.islink(os.path.join(d, n))]
    return fs, ds


def grow(d, depth=0):
    for n in R.sample(NAMES, R.randint(1, 5)):
        p = os.path.join(d, n)
        k = R.random()
        if k < 0.45 and depth < 3:
            os.mkdir(p)
            if R.random() < 0.8:
                grow(p, depth + 1)
        elif k < 0.55:
            os.symlink(R.choice(["a", "/없음", ".."]), p)
        else:
            with open(p, "wb") as f:
                f.write(os.urandom(R.randint(0, 40)))


def wait(start):
    loop, got = GLib.MainLoop(), []

    def done(*a):
        got.append(a)
        loop.quit()
    if start(done) is False:
        return None
    if not got:
        GLib.timeout_add_seconds(60, lambda: (print("60초 넘게 안 끝남"), os._exit(3)))
        loop.run()
    return got[0]


def one():
    fs, ds = everything()
    if not fs:
        return "없음"
    g = Gio.File.new_for_path
    what = R.choice(["move", "move", "move", "copy", "copy", "rename", "new", "trash", "trash"])
    if what in ("move", "copy"):
        dest = R.choice(ds)
        src = []
        for p in R.sample(fs, min(len(fs), R.randint(1, 3))):
            if (dest + "/").startswith(p + "/") or any(p.startswith(q + "/") or q.startswith(p + "/") for q in src):
                continue
            if any(os.path.basename(p) == os.path.basename(q) for q in src):
                continue
            src.append(p)
        if src:
            wait(lambda cb: getattr(F, what)([g(p) for p in src], g(dest), None, cb))
        return f"{what} {src} → {dest}"
    if what == "rename":
        p = R.choice(fs)
        n = R.choice(NAMES + ["새 이름", "Z"])
        F.rename(g(p), n)
        return f"rename {p} → {n}"
    if what == "new":
        d = R.choice(ds)
        (F.new_folder if R.random() < 0.5 else F.new_text_file)(g(d))
        return f"new {d}"
    src = []
    for p in R.sample(fs, min(len(fs), R.randint(1, 3))):
        if not any(p.startswith(q + "/") or q.startswith(p + "/") for q in src):
            src.append(p)
    wait(lambda cb: F.trash([g(p) for p in src], None, cb))
    return f"trash {src}"


def compare(what, want, log):
    got = snap()
    if got == want:
        return
    print(f"✗ {what} — 다르다 (씨앗 {SEED})")
    for k in sorted(set(want) | set(got), key=str):
        if want.get(k) != got.get(k):
            print("   ", k, "있어야:", str(want.get(k))[:40], "| 지금:", str(got.get(k))[:40])
    print("  한 일:\n   ", "\n    ".join(log))
    sys.exit(1)


def drain(fn):
    n = 0
    while (U.can_undo if fn is U.undo else U.can_redo)():
        wait(lambda cb: fn(None, cb))
        n += 1
        if n > 200:
            raise SystemExit("끝나지 않는다")
    return n


total = 0
for rnd in range(ROUNDS):
    for r in ROOTS:
        for n in os.listdir(r):
            p = os.path.join(r, n)
            if n == "lost+found" or n.startswith(".Trash"):
                continue
            shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.unlink(p)
        grow(r)
    U._undo.clear(), U._redo.clear()
    first, log = snap(), []
    for _ in range(R.randint(1, 12)):
        log.append(one())
    last, k = snap(), len(U._undo)
    n1 = drain(U.undo)
    compare(f"{rnd}판: 모두 되돌린 뒤", first, log)
    n2 = drain(U.redo)
    compare(f"{rnd}판: 모두 다시 실행한 뒤", last, log)
    drain(U.undo)
    compare(f"{rnd}판: 다시 모두 되돌린 뒤", first, log)
    assert n1 == n2 == k, (n1, n2, k)
    total += k
print(f"✓ {ROUNDS}판, 작업 {total}번 — 되돌리기·다시 실행 모두 똑같다")
