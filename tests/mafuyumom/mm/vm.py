"""시험용 VM — 골든 이미지 위에 실행마다 새 덧씌우기 디스크를 만들어 띄우고, 끝나면 버린다.

  골든 이미지: 검증된 상태의 SekaiOS VM 디스크 사본 (mafuyumom golden --from <svm 폴더>)
  실행:        golden/disk.qcow2 를 바탕으로 run/disk.qcow2 (덧씌우기) — 시험이 무엇을 바꿔도 골든은 그대로
"""
import glob
import json
import os
import shutil
import signal
import subprocess
import time

from . import config, remote
from .qmp import QMP

RUN_DISK = os.path.join(config.RUN, "disk.qcow2")
RUN_VARS = os.path.join(config.RUN, "OVMF_VARS.fd")
PIDF = os.path.join(config.RUN, "qemu.pid")
QMP_SOCK = os.path.join(config.RUN, "qmp.sock")
SERIAL = os.path.join(config.RUN, "serial.log")


def log(*a):
    print("  ·", *a, flush=True)


# ── 골든 이미지 ──────────────────────────────────────────
def golden_info():
    if config.REAL:
        return {"from": f"실기 {config.REAL}", "made": "-"}
    try:
        with open(os.path.join(config.GOLDEN, "info.json")) as f:
            return json.load(f)
    except OSError:
        return None


def make_golden(src_dir):
    """src_dir(svm.sh 의 VM 폴더 — disk.qcow2 · OVMF_VARS.fd)을 골든으로 복사한다. 원본 VM 은 꺼져 있어야 한다"""
    pidf = os.path.join(src_dir, "qemu.pid")
    if os.path.exists(pidf):
        try:
            os.kill(int(open(pidf).read()), 0)
            raise SystemExit(f"원본 VM 이 켜져 있습니다 — 끄고 다시 하세요 ({src_dir})")
        except (ProcessLookupError, ValueError):
            pass
    os.makedirs(config.GOLDEN, exist_ok=True)
    log("골든 디스크를 만드는 중 (압축 복사)…")
    tmp = os.path.join(config.GOLDEN, "disk.qcow2.tmp")
    subprocess.run(["qemu-img", "convert", "-O", "qcow2", os.path.join(src_dir, "disk.qcow2"), tmp], check=True)
    os.replace(tmp, os.path.join(config.GOLDEN, "disk.qcow2"))
    shutil.copy(os.path.join(src_dir, "OVMF_VARS.fd"), os.path.join(config.GOLDEN, "OVMF_VARS.fd"))
    with open(os.path.join(config.GOLDEN, "info.json"), "w") as f:
        json.dump({"from": src_dir, "made": time.strftime("%Y-%m-%d %H:%M:%S")}, f, ensure_ascii=False)
    log("골든 이미지 준비됨:", config.GOLDEN)


# ── 실행 VM ──────────────────────────────────────────────
def running():
    if config.REAL:
        return True                          # 실기 모드 — 그 PC 는 늘 "켜져 있다" (fresh·start·stop 은 하지 않는다)
    try:
        os.kill(int(open(PIDF).read()), 0)
        return True
    except (OSError, ValueError):
        return False


def fresh():
    """골든 위에 새 덧씌우기 디스크"""
    if config.REAL:
        return
    if running():
        stop(force=True)
    if not os.path.exists(os.path.join(config.GOLDEN, "disk.qcow2")):
        raise SystemExit("골든 이미지가 없습니다 — 먼저: mafuyumom golden --from ~/.cache/sekai-svm-btrfs")
    os.makedirs(config.RUN, exist_ok=True)
    for f in glob.glob(os.path.join(config.RUN, "*")):
        os.remove(f)
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-b", os.path.join(config.GOLDEN, "disk.qcow2"),
                    "-F", "qcow2", RUN_DISK], check=True)
    shutil.copy(os.path.join(config.GOLDEN, "OVMF_VARS.fd"), RUN_VARS)


def _kvm_access():
    """/dev/kvm 은 uaccess 장치라 logind 가 화면 세션(서버면 gdm 로그인 화면)에 맞춰 ACL 을 다시 쓴다 — 넣어 둔 내 권한이
    시험 도중에 지워져, 다시 부팅하는 시험(전원 단추 등)에서 qemu 가 "Permission denied" 로 멈췄다. 띄우기 직전마다 다시 넣는다"""
    if os.access("/dev/kvm", os.R_OK | os.W_OK):
        return
    subprocess.run(["sudo", "-n", "setfacl", "-m", f"u:{os.environ.get('USER') or os.getlogin()}:rw", "/dev/kvm"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def start():
    if config.REAL:
        return
    _kvm_access()
    subprocess.run([
        "qemu-system-x86_64", "-name", "mafuyumom", "-enable-kvm", "-cpu", "host", "-smp", "4", "-m", "8192",
        "-machine", "q35",
        "-drive", f"if=pflash,format=raw,readonly=on,file={config.OVMF_CODE}",
        "-drive", f"if=pflash,format=raw,file={RUN_VARS}",
        "-drive", f"file={RUN_DISK},if=none,id=hd0,format=qcow2", "-device", "virtio-blk-pci,drive=hd0,bootindex=1",
        "-device", f"virtio-vga,xres={config.SCREEN[0]},yres={config.SCREEN[1]}",
        "-device", "qemu-xhci", "-device", "usb-tablet", "-device", "usb-kbd",
        "-netdev", f"user,id=n0,hostfwd=tcp:127.0.0.1:{config.SSH_PORT}-:22,hostfwd=tcp:127.0.0.1:{config.PROBE_PORT}-:8765",
        "-device", "virtio-net-pci,netdev=n0",
        "-audiodev", "none,id=snd0", "-device", "ich9-intel-hda", "-device", "hda-output,audiodev=snd0",
        "-display", "none", "-vnc", f"127.0.0.1:{config.VNC}",
        "-qmp", f"unix:{QMP_SOCK},server=on,wait=off", "-serial", f"file:{SERIAL}",
        "-daemonize", "-pidfile", PIDF], check=True)


def stop(force=False):
    if config.REAL or not running():
        return
    pid = int(open(PIDF).read())
    if not force:
        try:
            q = QMP(QMP_SOCK).connect(5)
            q.cmd("system_powerdown")
            q.close()
            for _ in range(40):
                if not running():
                    return
                time.sleep(1)
        except Exception:
            pass
    os.kill(pid, signal.SIGTERM)
    for _ in range(20):
        if not running():
            return
        time.sleep(0.5)


def qmp():
    if config.REAL:
        from .realio import RealIO
        return RealIO().connect()
    return QMP(QMP_SOCK).connect()


def wait_ssh(timeout=180):
    end = time.time() + timeout
    while time.time() < end:
        if remote.alive():
            return True
        time.sleep(3)
    return False


def wait_greeter(timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        if remote.run("pgrep -f sekai-greete[r] >/dev/null", session=False, timeout=10).ok:
            return True
        time.sleep(2)
    return False


def session_up():
    return remote.run('pgrep -f "/usr/bin/sekai-pane[l]" >/dev/null', session=False, timeout=10).ok


# 합성기와 상관없는 hyprctl (pid 가 0 이하면 죽이지 않는다 — kill(0) 은 자기 프로세스 그룹 전체다)
H = "$(command -v sekai-hyprctl || echo hyprctl)"


def close_all_windows(timeout=10):
    """열린 창을 모두 닫는다 — --reuse 로 이어 돌릴 때 지난 판의 창이 입력을 가로채지 않게"""
    remote.run(H + " -j clients | python3 -c 'import json,sys,os,signal\n"
               "for c in json.load(sys.stdin):\n"
               "    try: c[\"pid\"] > 0 and os.kill(c[\"pid\"], signal.SIGTERM)\n"
               "    except Exception: pass'", timeout=20)
    end = time.time() + timeout
    while time.time() < end:
        if remote.run(H + " clients").out.strip() == "no open windows":
            return True
        time.sleep(0.5)
    return False


def locked():
    return remote.run('pgrep -f "/usr/bin/sekai-loc[k]" >/dev/null', session=False, timeout=10).ok


def unlock(q, timeout=20):
    """잠금 화면이면 암호를 쳐 푼다 — 실기는 시험 사이·조사하는 동안 자리 비움으로 잠긴다. 잠긴 채 돌리면 모든 클릭이
    잠금 화면으로 가 엉뚱한 실패가 났다 (12-07 sekai-pc: 작업 표시줄 우클릭 메뉴 시험이 잠금 화면에 대고 돌았다)"""
    if not locked():
        return True
    q.key("esc")                             # 화면이 꺼져 있으면 깨우기 (암호 칸에 글자가 들어가지 않게 Esc)
    time.sleep(1.5)
    q.type(config.PASSWORD)
    q.key("ret")
    end = time.time() + timeout
    while time.time() < end:
        if not locked():
            time.sleep(1.5)
            return True
        time.sleep(1)
    return False


def login(q, timeout=120):
    """로그인 화면에서 암호를 쳐 들어간다 — 작업 표시줄이 뜰 때까지. 이미 들어가 있는데 잠겨 있으면 푼다"""
    if session_up():
        return unlock(q)
    if not wait_greeter():
        return False
    time.sleep(3)
    q.type(config.PASSWORD)
    q.key("ret")
    end = time.time() + timeout
    while time.time() < end:
        if session_up():
            time.sleep(6)                    # 작업 표시줄·바탕화면이 자리 잡게
            return True
        time.sleep(2)
    return False


# ── S3 절전을 거친 VM ──
#   QEMU 6.2 + OVMF 에서 S3 로 잠들었다 깬 VM 은 (1) 화면(virtio-vga)이 QEMU 쪽에서 되살아나지 않아 캡처가
#   "Display output is not active" 로 까맣고 (2) 다시 부팅하면 펌웨어로 돌아가지 못하고 멈춘다 (system_reset 도
#   듣지 않는다 — 제품이 아니라 시험 환경 문제). 절전 시험(s9_laptop)은 끝나면 곧바로 QEMU 를 같은 디스크로
#   새로 띄운다(cold_restart). 그 사이에 멈춰도 표시(s3-used)가 남아 다시 부팅 대신 새로 띄운다.
S3_MARK = os.path.join(config.RUN, "s3-used")


def mark_s3():
    open(S3_MARK, "w").close()


def s3_used():
    return os.path.exists(S3_MARK)


def cold_restart(q):
    """디스크를 비우고(sync) QEMU 를 끈 뒤 같은 디스크로 다시 띄워 로그인. q 는 새 QEMU 에 다시 붙는다"""
    if config.REAL:
        return reboot_and_login(q)
    remote.root("sync", timeout=30)
    q.close()
    stop(force=True)
    os.remove(S3_MARK)
    start()
    q.connect()
    time.sleep(10)
    return wait_ssh() and login(q)


def reboot_and_login(q):
    """다시 부팅하고 로그인 — QMP 연결은 그대로 쓴다 (QEMU 는 한 번에 한 연결만 받아, 새로 열면 멈춘다)"""
    if s3_used():
        return cold_restart(q)
    remote.root("systemctl reboot", timeout=10)
    time.sleep(15)
    if not wait_ssh():
        return False
    return login(q)


def boot_id():
    r = remote.run("cat /proc/sys/kernel/random/boot_id", session=False, timeout=10)
    return r.out.strip() if r.ok else None


def wait_rebooted(q, old_boot, timeout=600):
    """시험이 화면에서 다시 시작을 눌렀을 때 — 새로 부팅될 때까지(boot_id 가 바뀔 때까지) 기다렸다가 로그인"""
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(5)
        b = boot_id()
        if b and b != old_boot:
            return login(q)
        if s3_used() and not b and time.time() > end - timeout + 60:
            return cold_restart(q)               # 화면에서 누른 다시 시작이 S3 탓에 멈췄다
    return False


def versions():
    r = remote.run("dpkg-query -W -f='${Package} ${Version}\\n' sekai-de sekai-shell sekaios-base worldlink worldlink-legacy 2>/dev/null",
                   session=False)
    return dict(l.split(" ", 1) for l in r.out.splitlines() if " " in l)


# ── 최신 패키지 ──
def newest(pattern):
    """packages/ 에서 그 이름의 가장 새 판 — MM_PKGDIRS(콜론으로 구분)가 있으면 그 폴더들도 (브랜치 시험판을 게시 폴더에
    넣지 않고 시험할 때: MM_PKGDIRS=local/tiling-debs:local/tiling-debs/shell)"""
    dirs = [os.path.join(config.REPO, "packages")] + [
        d if os.path.isabs(d) else os.path.join(config.REPO, d) for d in os.environ.get("MM_PKGDIRS", "").split(":") if d]
    files = [f for d in dirs for f in glob.glob(os.path.join(d, pattern))]
    if not files:
        return None
    def ver(p):
        return os.path.basename(p).split("_")[1]
    best = files[0]
    for f in files[1:]:
        if subprocess.run(["dpkg", "--compare-versions", ver(f), "gt", ver(best)]).returncode == 0:
            best = f
    return best


def install_latest(q):
    """packages/ 의 최신 SekaiOS·WorldLink 패키지를 깔고 다시 부팅해 로그인 (mafuyumom · shinei 가 함께 쓴다)"""
    pats = ["sekai-de_*_all.deb", "sekai-shell_*_all.deb", "sekaios-base_*_all.deb", "worldlink_*_amd64.deb",
            "sekaicomp_*_all.deb", "hyprland_*_all.deb", "hyprbars_*_amd64.deb", "hyprexpo_*_amd64.deb",
            "aquamarine_*_amd64.deb",                       # 합성기 백엔드 — 우리 패치가 얹힌다 (patches/aquamarine)
            "sekai-wine-11.0_*_amd64.deb"]
    debs = [d for d in (newest(p) for p in pats) if d]
    print("  · 최신 패키지:", ", ".join(os.path.basename(d) for d in debs), flush=True)
    remote.run("mkdir -p /tmp/mm-debs; rm -f /tmp/mm-debs/*", session=False)
    for d in debs:
        remote.push(d, "/tmp/mm-debs/")
    r = remote.root("DEBIAN_FRONTEND=noninteractive apt-get install -y -q --allow-downgrades /tmp/mm-debs/*.deb "
                    "> /tmp/mm-debs/log 2>&1; echo rc=$?", timeout=900)
    if "rc=0" not in r.out:
        print(remote.root("tail -20 /tmp/mm-debs/log").out)
        raise SystemExit("패키지 설치 실패")
    print("  · 설치됨 — 다시 부팅", flush=True)
    if not reboot_and_login(q):
        raise SystemExit("다시 부팅한 뒤 로그인하지 못했습니다")
