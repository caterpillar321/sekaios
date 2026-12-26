"""고장 난 드라이브 — 탐색기의 연결 실패 안내·읽기 전용으로 열기·고치고 열기 (sekaifiles/mountfix · sekai-volfix).

디스크는 커널의 scsi_debug 로 만든다 (램 위의 가짜 SCSI 디스크 — 오류를 처리하고 기록하는 커널은 진짜다).
  읽기 오류: opts=2 면 4660 섹터 · 쓰기 오류: debugfs 의 error 에 WRITE(10) 실패를 넣는다 (커널 6.7~)
  응답 없음: opts=4 every_nth=1 이면 모든 명령을 무시한다 — 커널이 30초 뒤 포기한다
VM 에서만 — 실기에서는 건너뛴다."""
import time

from mm import config
from mm.runner import test

FILES = "org.sekaios.Files"
LABEL = "MMDRIVE"
S = "/sys/bus/pseudo/drivers/scsi_debug"
FIND = "lsblk -Sdnro NAME,MODEL | awk '/scsi_debug/{print $1}'"

# NTFS 의 "제대로 닫히지 않음" 표시를 켠다 — $Volume(MFT 3번)의 $VOLUME_INFORMATION 플래그 1, 거울($MFTMirr)에도
DIRTY = r'''
import os, struct, sys
show = len(sys.argv) > 2
f = open(sys.argv[1], "rb" if show else "r+b"); b = f.read(512)
mft, mir = struct.unpack("<QQ", b[48:64]); c = struct.unpack("<H", b[11:13])[0] * b[13]
for base in (mft, mir):
    o = base * c + 3 * 1024; f.seek(o); r = bytearray(f.read(1024)); p = struct.unpack("<H", r[20:22])[0]
    assert r[:4] == b"FILE"
    while struct.unpack("<I", r[p:p+4])[0] != 0x70:
        p += struct.unpack("<I", r[p+4:p+8])[0]
    p += struct.unpack("<H", r[p+20:p+22])[0] + 10
    if show:
        print("dirty" if r[p] & 1 else "clean"); break
    r[p] |= 1; f.seek(o); f.write(r)
if not show:
    f.flush(); os.fsync(f.fileno())
'''


def _py(t, dev, arg=""):
    r = t.root(f"cat > /run/mm-dirty.py <<'X'\n{DIRTY}\nX\npython3 /run/mm-dirty.py {dev} {arg} && blockdev --flushbufs {dev}")
    t.expect(r.ok, f"NTFS 표시 다루기 {arg} ({r.err.strip()[-120:]})")
    return r.out.strip()


def _hash(t, dev):
    return t.root(f"blockdev --flushbufs {dev}; dd if={dev} bs=1M iflag=direct status=none | sha256sum").out.split()[0]


def _unplug(t):
    t.root(f"echo 0 > {S}/every_nth; echo 0 > {S}/opts; umount /dev/$({FIND}) 2>/dev/null; true")
    ok = t.wait(lambda: t.root("rmmod scsi_debug 2>/dev/null; ! test -d /sys/module/scsi_debug").ok, 8)
    t.root("rm -f /run/mm-dirty.py; systemctl start udisks2")
    return ok


def _drive(t):
    """더티 NTFS 디스크를 하나 "꽂는다" — /dev/sdX"""
    if config.REAL:
        t.skip("가짜 디스크를 만드는 시험 — VM 에서만")
    t.expect(_unplug(t), "지난 가짜 디스크를 뺐다")
    t.after(lambda: (t.close(FILES), _unplug(t)))
    # 준비하는 동안 자동 연결이 끼어들지 않게 멈춰 두고, 다 되면 다시 꽂은 것처럼 알린다 (_plug)
    r = t.root(f"systemctl stop udisks2; modprobe scsi_debug dev_size_mb=64 removable=1 && sleep 1; d=$({FIND}); "
               f"mkfs.ntfs -Q -F -L {LABEL} /dev/$d >/dev/null 2>&1; echo $d")
    d = r.out.strip()
    t.expect(d.startswith("sd"), f"가짜 디스크 ({d or r.err[-120:]})")
    dev = f"/dev/{d}"
    _py(t, dev)
    t.expect(_py(t, dev, "show") == "dirty", "더티 표시를 켰다")
    return dev


def _plug(t, dev):
    t.root(f"systemctl start udisks2; udevadm trigger --settle {dev}")
    time.sleep(1)


def _open(t):
    """내 PC 에서 그 드라이브를 두 번 누른다"""
    t.expect(t.launch("sekai-files computer:///", FILES), "탐색기 (내 PC)")
    t.expect(t.ui.wait(app=FILES, name_re=LABEL, timeout=15), "내 PC 에 드라이브가 보인다")
    time.sleep(1)
    ns = [x for x in t.ui.find(app=FILES, name_re=LABEL, all=True) or [] if x.get("cx") is not None]
    n = max(ns, key=lambda x: x["cx"])                  # 왼쪽 창이 아니라 본문 쪽
    t.click(n["cx"], n["cy"], n=2)


def _dialog(t, text, timeout=15):
    """안내 창이 뜨면 그 단추 이름들"""
    ok = t.ui.wait(app=FILES, role="label", name_re=text, timeout=timeout)
    t.shot("안내")
    t.expect(ok, f"안내 창: {text}")
    return [b["name"] for b in t.ui.find(app=FILES, role="button", all=True) or [] if b.get("name")]


def _press(t, name):
    t.expect(t.ui.click(app=FILES, role="button", name=name), f"[{name}] 을 눌렀다")


def _mount_opts(t, dev, timeout=15):
    return t.wait(lambda: t.sh(f"findmnt -nro OPTIONS {dev}").out.strip(), timeout)


@test("고장 드라이브: 더티 NTFS → 고치고 열기", suite="drives")
def dirty_repair(t):
    dev = _drive(t)
    _plug(t, dev)
    _open(t)
    btns = _dialog(t, "제대로 닫히지 않은 채")
    t.expect("고치고 열기" in btns and "읽기 전용으로 열기" in btns, f"단추 {btns}")
    _press(t, "고치고 열기")
    t.auth()
    o = _mount_opts(t, dev)
    t.expect(o and o.startswith("rw"), f"고친 뒤 쓰기로 열렸다 ({o})")
    t.shot("열림")


@test("고장 드라이브: 오류 난 디스크는 고치기를 권하지 않고, 읽기 전용은 쓰지 않는다", suite="drives")
def ioerror_readonly(t):
    dev = _drive(t)
    before = _hash(t, dev)
    t.root(f"echo 2 > {S}/opts; dd if={dev} of=/dev/null bs=512 skip=4660 count=1 iflag=direct; echo 0 > {S}/opts")
    _plug(t, dev)
    _open(t)
    btns = _dialog(t, "읽기·쓰기 오류가 나고")
    t.expect("고치고 열기" not in btns, f"고치기를 권하지 않는다 {btns}")
    _press(t, "읽기 전용으로 열기")
    o = _mount_opts(t, dev)
    t.expect(o and o.startswith("ro"), f"읽기 전용으로 열렸다 ({o})")
    t.shot("읽기전용")
    t.close(FILES)
    t.expect(t.root(f"umount {dev}").ok, "연결을 풀었다")
    t.expect(_hash(t, dev) == before, "디스크가 한 글자도 바뀌지 않았다")


@test("고장 드라이브: 고치는 도중 쓰기 오류 → 멈추고 알린다", suite="drives")
def repair_write_error(t):
    dev = _drive(t)
    _plug(t, dev)
    _open(t)
    _dialog(t, "제대로 닫히지 않은 채")
    r = t.root("mountpoint -q /sys/kernel/debug || mount -t debugfs none /sys/kernel/debug; "
               "e=$(ls /sys/kernel/debug/scsi_debug/*/error | head -1); echo '2 -1000 0x2a 0 0 0x2 0x3 0x0c 0x0' > $e && cat $e")
    t.expect(r.ok, f"쓰기 오류를 넣었다 ({(r.out or r.err).strip()[-120:]})")
    _press(t, "고치고 열기")
    t.auth()
    btns = _dialog(t, "읽기·쓰기 오류가 나고", timeout=30)
    t.expect("고치고 열기" not in btns, f"다시 고치기를 권하지 않는다 {btns}")
    t.expect(not t.sh("pgrep -x ntfsfix").ok, "ntfsfix 가 남아 있지 않다")
    t.expect(not t.sh(f"findmnt -nro TARGET {dev}").out.strip(), "디스크를 열지 않았다")
    log = t.root(f"journalctl -k -b -o cat | grep 'dev {dev[5:]}' | grep -c WRITE").out.strip()
    t.expect(log not in ("", "0"), f"커널이 쓰기 오류를 남겼다 ({log}줄)")


@test("고장 드라이브: 고치는 도중 디스크가 응답을 멈춤 → 끝난 척하지 않는다", suite="drives", timeout=300, slow=True)
def repair_hang(t):
    dev = _drive(t)
    _plug(t, dev)
    _open(t)
    _dialog(t, "제대로 닫히지 않은 채")
    t.root(f"sync; echo 3 > /proc/sys/vm/drop_caches; echo 4 > {S}/opts; echo 1 > {S}/every_nth")
    _press(t, "고치고 열기")
    t.auth()
    t0 = time.time()
    time.sleep(3)
    t.shot("기다리는중")
    # 디스크가 끝내 답하지 않으면 '응답하지 않습니다', 커널이 포기한 오류로 고치기가 끝났으면 '읽기·쓰기 오류'
    w = t.ui.wait(app=FILES, role="label", name_re="응답하지 않습니다|읽기·쓰기 오류가 나고", timeout=100)
    t.shot("안내")
    t.expect(w, "1분 남짓 안에 맞는 안내 창이 떴다")
    t.expect(not t.ui.find(app=FILES, role="label", name_re="고치는 중…"), "'고치는 중' 알림이 사라졌다")
    left = t.sh("ps -eo stat,comm | grep -E 'ntfs(fix|-3g)'").out.strip()
    t.note(f"{time.time() - t0:.0f}초 뒤: {w['name']} | 남은 것: {left or '없음'}")
    if left:
        t.expect("응답하지 않습니다" in w["name"], "아직 남아 있으면 그렇게 말한다")
    t.expect(not t.sh(f"findmnt -nro TARGET {dev}").out.strip(), "디스크를 열지 않았다")
