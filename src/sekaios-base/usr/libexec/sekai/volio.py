"""커널 기록에서 디스크의 입출력 오류 세기 — sekai-volcheck · sekai-volfix(관리자 권한)와
파일 탐색기(sekaifiles/mountfix.py, 사용자 권한)가 함께 쓴다."""
import os
import re
import subprocess
import tempfile
import time

ENV = dict(os.environ, LANG="C.UTF-8", LC_ALL="C.UTF-8", PATH="/usr/sbin:/usr/bin:/sbin:/bin")


def disk_of(dev):
    name = os.path.basename(os.path.realpath(dev))
    m = re.fullmatch(r"((?:nvme\d+n|mmcblk)\d+)p\d+|((?:sd|vd|xvd|hd)[a-z]+)\d+", name)
    return (m[1] or m[2]) if m else name


def count_io_errors(lines, disk):
    """마지막으로 꽂힌 뒤의 오류 수 (sda 라는 이름은 다음 디스크가 물려받는다)"""
    d = re.escape(disk)
    attached = re.compile(rf"\[{d}\] Attached SCSI|\b{d}: mmc\d+:")
    bad = re.compile(rf"(?:I/O error|critical (?:target|medium|space allocation) error|Buffer I/O error)\b.*\bdev {d}(?:p?\d+)?\b")
    n = 0
    for line in lines:
        if attached.search(line):
            n = 0
        elif bad.search(line):
            n += 1
    return n


def io_errors(dev):
    """오류 수 — 커널 기록을 못 읽으면 None (모르는 것을 '오류 없음'으로 치지 않는다)"""
    disk = disk_of(dev)
    if disk.startswith("sr"):
        return 0
    try:
        r = subprocess.run(["journalctl", "-k", "-b", "-q", "--no-pager", "-o", "cat"],
                           env=ENV, capture_output=True, text=True, errors="replace", timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = r.stdout.splitlines()
    return count_io_errors(lines, disk) if r.returncode == 0 and lines else None


def _stop(p):
    """끝내기 — 정말 끝났으면 True (디스크가 답하지 않으면 SIGKILL 도 커널 안에서 기다린다)"""
    for sig, wait in ((p.terminate, 2), (p.kill, 3)):
        sig()
        try:
            p.wait(wait)
            return True
        except subprocess.TimeoutExpired:
            pass
    return False


def guarded(cmd, dev, end):
    """cmd 를 돌리며 디스크를 지켜본다 — (끝난 값 | None, 표준 출력, 멈춘 까닭 None | "ioerror" | "stuck").
    디스크를 건드리는 일은 여는 것 하나까지 모두 이것으로 — 답하지 않는 디스크는 open() 만으로도 몇 분씩 붙잡아, 지켜봐야 할
    도우미가 먼저 멈췄다 (2026-12-26 VM). end: 여기까지 안 끝나면 응답이 없는 것으로 (time.monotonic)"""
    with tempfile.TemporaryFile() as f:
        p = subprocess.Popen(cmd, env=ENV, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.DEVNULL)
        while True:
            try:
                rc = p.wait(1)
            except subprocess.TimeoutExpired:
                rc = None
            late = rc is None and time.monotonic() > end
            if io_errors(dev) or late:
                if rc is None and not _stop(p):
                    return None, "", "stuck"
                return None, "", "stuck" if late else "ioerror"
            if rc is not None:
                f.seek(0)
                return rc, f.read().decode("utf-8", "replace"), None
