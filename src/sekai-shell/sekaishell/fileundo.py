"""파일 작업 되돌리기 · 다시 실행 (Ctrl+Z · Ctrl+Y) — 윈도우 탐색기처럼.

fileops 의 작업이 끝날 때마다 "실제로 한 일"을 한 묶음으로 적는다. 되돌리면 그 반대가 다시 적힌다:
  M  옮겨짐 [(원래, 지금)]     이동 · 이름 바꾸기                    → 지금 자리에서 원래 자리로 옮긴다 (다시 M)
  N  생김   [지금]             복사 · 새로 만들기 · 압축 · 복원       → 휴지통으로 (T) — 아예 지우지 않는다
  T  버려짐 [(원래, 고유 번호)] 휴지통으로                            → 휴지통에서 원래 자리로 (N)
  D  없어짐 [폴더] · E  다시 만듦 [폴더]   합치며 사라진 원래 폴더 — 서로 반대 (E 는 비어 있을 때만 지운다)
그래서 다시 실행도 같은 코드다 — 되돌리며 적힌 것을 되돌린다.

안전: 덮어쓰지 않는다. 원래 자리에 같은 이름이 있으면 복사할 때와 같은 창(바꾸기 · 건너뛰기 · 둘 다 유지)이 묻는다.
  그사이 사라진 것은 건너뛰고 알린다. 도중에 취소한 작업도 한 데까지는 되돌릴 수 있다.
되돌릴 수 없는 것: 영구 삭제 · 휴지통 비우기 · "파일 바꾸기"로 덮어쓴 옛 파일 (되돌릴 때 그렇다고 알린다).

프로세스 안에서만 산다 — 탐색기 창들은 한 프로세스라 어느 창에서 한 일이든 어느 창에서나 되돌린다.
    can_undo() · can_redo() -> "이동" 같은 이름 또는 None
    undo(parent, done) · redo(parent, done)      done(ok, results, 이름) — 할 것이 없거나 되돌리는 중이면 부르지 않고 False
"""
import os

import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

from . import fileops as F  # noqa: E402

DEPTH = 50
LABELS = {"copy": "복사", "move": "이동", "trash": "삭제", "restore": "복원", "rename": "이름 바꾸기",
          "new": "새로 만들기", "compress": "압축"}

_undo, _redo = [], []           # [(작업 이름, 한 일 [(종류, …)], 덮어쓴 것이 있나)]
_busy = False


def _push(stack, kind, steps, lossy=False):
    if steps:
        stack.append((kind, list(steps), lossy))
        del stack[:-DEPTH]


def record(kind, steps, lossy=False):
    """새로 한 일 — fileops 가 부른다. 다시 실행할 것은 여기서 끊긴다"""
    if kind in LABELS and steps:
        _push(_undo, kind, steps, lossy)
        _redo.clear()


def can_undo():
    return LABELS[_undo[-1][0]] if _undo and not _busy else None


def can_redo():
    return LABELS[_redo[-1][0]] if _redo and not _busy else None


def undo(parent, done=None):
    return _run(_undo, _redo, parent, done, "되돌리는")


def redo(parent, done=None):
    return _run(_redo, _undo, parent, done, "다시 실행하는")


def _run(src, dst, parent, done, verb):
    global _busy
    if _busy or not src:
        return False
    _busy = True
    kind, steps, lossy = src.pop()
    label = LABELS[kind]
    job = F.Job("undo", parent)
    job.journal = False
    job.title = f"{label}{F.josa(label, '을')} {verb} 중"
    left = list(steps)              # 아직 못 한 것 — 도중에 취소하면 도로 넣어 둔다

    def finished(ok, results):
        global _busy
        _busy = False
        _push(dst, kind, job.steps)
        if not ok:
            _push(src, kind, left, lossy)
        if done is not None:
            done(ok, results, label)
    job.done_cb = finished
    job.start(lambda j: _reverse(j, steps, left, lossy))
    return True


# ── 작업 스레드 ──────────────────────────────────────────────
def _reverse(job, steps, left, lossy):
    job.total_items = len(steps)
    title = job.title
    gone = []
    for typ, fn in (("MDE", _move_back), ("N", _throw), ("T", _take_out)):
        mine = [s for s in steps if s[0] in typ]
        if mine:
            fn(job, mine, left, gone)
            job.title = title
    if gone:
        names = [F.display_text(f.get_basename() or "") for f in gone]
        job.notes.append(f"'{names[0]}'{F.josa(names[0], '은')} 찾을 수 없어 건너뛰었습니다." if len(names) == 1 else
                         f"항목 {len(names):,}개를 찾을 수 없어 건너뛰었습니다.")
        job.notes.append("그사이 옮겨졌거나, 이름이 바뀌었거나, 지워졌을 수 있습니다.")
    if lossy:
        job.notes.append("덮어쓴 옛 파일은 되살릴 수 없습니다.")
    return bool(job.steps)                  # 하나도 못 했으면 "되돌렸습니다"라고 하지 않는다


def _info(job, f):
    try:
        return F._qinfo(f, F.SCAN_ATTRS, job.cancellable)
    except GLib.Error:
        job.checkpoint()                    # 취소한 것이면 Cancelled
        return None


def _make_parent(job, folder):
    """원래 폴더가 없어졌으면 다시 만든다 — 못 만들면 False"""
    while True:
        try:
            folder.make_directory_with_parents(job.cancellable)
            return True
        except GLib.Error as e:
            job.checkpoint()
            if F._is(e, Gio.IOErrorEnum.EXISTS):
                return True
            if job.error(e, F.display_text(folder.get_basename() or "/"), "mkdir") == "skip":
                return False


def _move_back(job, steps, left, gone):
    job.scanning = False
    mover = F._Mover(job, True)
    job._policy["dir"] = "merge"            # 일부만 옮겨진 폴더 — 남아 있는 원래 폴더와 합친다
    for step in reversed(steps):
        job.checkpoint()
        if step[0] in "DE":
            _folder(job, step)
            left.remove(step)
            continue
        _t, orig, now = step
        info = _info(job, now)
        home = orig.get_parent()
        if info is None:
            gone.append(now)
            job.item_done(1, 0)
        elif now.get_parent().equal(home) and (not F._lexists(orig) or
                                               now.get_basename().casefold() == orig.get_basename().casefold()):
            f, err = F.rename_quiet(now, orig.get_basename())
            if err:
                job.notes.append(f"'{F.display_text(now.get_basename())}': {err}")
            else:
                job.steps.append(("M", now, f))
                job.results.append(f)
            job.item_done(1, 0)
        elif _make_parent(job, home):
            mover._top_counts, mover._top_shallow = (1, 0), True
            dst, _all = mover.transfer(now, info, home, orig.get_basename(), top=True)
            if dst is not None:
                job.results.append(dst)
        left.remove(step)


def _folder(job, step):
    """합치며 없어진 폴더를 다시 만들거나(D), 되돌리며 만든 폴더를 비어 있으면 지운다(E)"""
    typ, f = step
    try:
        if typ == "D":
            f.make_directory_with_parents(job.cancellable)
        else:
            f.delete(job.cancellable)
        job.steps.append(("E" if typ == "D" else "D", f))
    except GLib.Error:
        job.checkpoint()                    # 이미 있거나, 그사이 다른 것이 들었다 — 그대로 둔다
    job.item_done(1, 0)


def _throw(job, steps, left, gone):
    there = []
    for step in steps:
        if _info(job, step[1]) is None:
            gone.append(step[1])
            left.remove(step)
        else:
            there.append(step)
    if there:
        try:
            F._trash_job(job, [s[1] for s in there])    # 휴지통을 못 쓰는 곳이면 영구 삭제할지 묻는다
        finally:                                        # 취소 · "아니요" — 남은 것은 다음에 다시 되돌릴 수 있게
            for s in there:
                if not F._lexists(s[1]):
                    left.remove(s)


def _take_out(job, steps, left, gone):
    found = _match(steps)
    todo = []
    for i, step in enumerate(steps):
        if i in found:
            todo.append(found[i])
        else:
            gone.append(step[1])
    if todo:
        job.total_items -= len(todo)                    # _restore_job 이 스스로 센다
        try:
            F._restore_job(job, todo)
        except F.Cancelled:
            for step in steps:
                if F._lexists(step[1]):
                    left.remove(step)
            raise
    for step in steps:
        left.remove(step)


def _match(steps):
    """버린 것마다 휴지통 안의 실제 파일 — 파일 고유 번호(inode)로. gvfs 의 trash:/// 는 쓰지 않는다: 버리고 되살리고
    다시 버리기가 잇달으면 목록이 옛것이라 못 찾았다. 번호라서 같은 자리에서 여러 번 버린 것도 헷갈리지 않는다"""
    want = {s[2]: i for i, s in enumerate(steps)}
    out = {}
    for d in dict.fromkeys(d for s in steps for d in F.trash_dirs_for(s[1].get_path())):
        try:
            with os.scandir(os.path.join(d, "files")) as it:
                for e in it:
                    st = e.stat(follow_symlinks=False)
                    i = want.get((st.st_dev, st.st_ino))
                    if i is not None and F._local_trash_origin(e.path)[0] == steps[i][1].get_path():
                        out[i] = Gio.File.new_for_path(e.path)
        except OSError:
            continue
    return out
