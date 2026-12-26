"""커널 기록에서 디스크의 입출력 오류 세기 — sekai-volcheck · sekai-volfix 가 함께 쓴다 (관리자 권한).
탐색기 쪽(sekaifiles/mountfix.py)에도 같은 규칙이 있다 — 고치면 둘 다."""
import os
import re
import subprocess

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
