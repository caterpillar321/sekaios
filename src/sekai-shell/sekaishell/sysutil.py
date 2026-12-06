"""SekaiOS 공용 — 명령 실행·Hyprland IPC·색 변환 (설정 저장소·설정 앱·셸이 함께 쓴다).

예전에는 설정 앱(sekaisettings.util)에만 있어, 공용 모듈이 설정 앱 패키지를 불러야 했다 (카나데 층 위반)."""
import json
import os
import shlex
import shutil
import subprocess
import tempfile

from . import dbg


def run(cmd, timeout=5, check=False):
    """명령을 실행하고 stdout 을 돌려준다. 실패하면 빈 문자열."""
    if isinstance(cmd, str):
        cmd = shlex.split(cmd)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if check and p.returncode != 0:
            dbg("실패", cmd, p.stderr.strip())
        return p.stdout
    except Exception as e:
        dbg("예외", cmd, e)
        return ""


def spawn(cmd):
    """백그라운드로 띄우고 잊는다 (설정 창이 닫혀도 살아남게)."""
    if isinstance(cmd, str):
        cmd = shlex.split(cmd)
    try:
        subprocess.Popen(cmd, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception as e:
        dbg("spawn 실패", cmd, e)
        return False


def run_async(cmd, on_done):
    """명령을 백그라운드로 돌리고 끝나면 메인 스레드에서 on_done(성공, 출력, 오류)를 부른다.
    화면이 멈추지 않는다 (관리자 확인(polkit) 창을 기다리는 동안에도). 시작조차 못 하면 곧바로 실패로."""
    from gi.repository import Gio, GLib
    if isinstance(cmd, str):
        cmd = shlex.split(cmd)
    try:
        proc = Gio.Subprocess.new(cmd, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE)
    except GLib.Error as e:
        dbg("실행 실패", cmd, e)
        msg = e.message                   # e 는 except 를 벗어나면 사라진다
        GLib.idle_add(lambda: (on_done(False, "", msg), False)[1])
        return

    def finished(p, res):
        try:
            _ok, out, err = p.communicate_utf8_finish(res)
        except GLib.Error as e:
            out, err = "", e.message
        good = p.get_successful()
        if not good:
            dbg("실패", cmd, (err or "").strip())
        on_done(good, out or "", err or "")
    proc.communicate_utf8_async(None, None, finished)


def failure_reason(err, fallback="실패했습니다"):
    """명령의 오류 출력 → 사람이 읽을 한 줄. polkit 인증을 닫으면 '취소'로"""
    e = (err or "").strip()
    low = e.lower()
    if not e:
        return fallback
    if "not authorized" in low or "authentication" in low or "access denied" in low or "dismissed" in low:
        return "관리자 인증이 취소되어 바꾸지 않았습니다"
    return e.splitlines()[-1]


# ── Hyprland IPC ────────────────────────────────────────────
def hyprctl(*args, js=False):
    # Hyprland 가 아닌 wlroots 합성기(labwc 시제품)면 표준 도구로 흉내 — sekaishell.wlrctl
    from . import wlrctl
    if wlrctl.active():
        return wlrctl.hyprctl([str(a) for a in args], js=js)
    cmd = ["hyprctl"]
    if js:
        cmd.append("-j")
    cmd += [str(a) for a in args]
    out = run(cmd)
    if not js:
        return out.strip()
    try:
        return json.loads(out)
    except Exception:
        return None


def keyword(key, value):
    """설정 값을 즉시 반영. 성공하면 True."""
    out = hyprctl("keyword", key, str(value))
    okay = out.strip() == "ok"
    if not okay:
        dbg("keyword 실패", key, value, out.strip())
    return okay


# ── 색 변환 ─────────────────────────────────────────────────
def hex_to_rgba(hexstr, alpha=1.0):
    """'#00e5ff' → 'rgba(00e5ffcc)'  (Hyprland 표기)"""
    h = hexstr.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    a = max(0, min(255, int(round(alpha * 255))))
    return f"rgba({h[:6]}{a:02x})"


def human_bytes(n):
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if n < 1024 or unit == "TiB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024.0


# ── 파일 ────────────────────────────────────────────────────
def atomic_write(path, text):
    """같은 폴더의 고유한 임시 파일에 다 쓰고(fsync) 바꿔치기 — 읽는 쪽은 언제나 온전한 파일만 본다.
    임시 파일 이름을 고정(…tmp)하면 두 프로그램이 동시에 저장할 때 서로의 반쯤 쓴 파일을
    바꿔치기해 JSON 이 깨졌다 (깨진 설정은 다음 실행 때 기본값으로 돌아간다)."""
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix="." + os.path.basename(path) + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


# ── 화면 전원 (DPMS) — 합성기에 맞춰 ───────────────────────────────────
#   Hyprland(WorldLink)는 hyprctl dispatch dpms, 그 밖(labwc)은 표준 wlr-output-power-management 를 쓰는 wlopm.
#   (labwc 는 SekaiOS 패치로 입력이 오면 꺼 둔 화면을 켠다 — Hyprland 의 mouse_move_enables_dpms 처럼)
def dpms_cmd(on):
    """셸 명령 한 줄 (swayidle 의 timeout/resume 에 넣는다)"""
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or not shutil.which("wlopm"):
        return f"hyprctl dispatch dpms {'on' if on else 'off'}"
    return f"wlopm --{'on' if on else 'off'} '*'"


def dpms(on):
    subprocess.run(["sh", "-c", dpms_cmd(on)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)


def screens_on():
    """모든 화면이 켜져 있나 (모르면 True)"""
    try:
        if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or not shutil.which("wlopm"):
            out = subprocess.run(["hyprctl", "-j", "monitors"], capture_output=True, text=True, timeout=3).stdout
            return all(m.get("dpmsStatus", True) for m in json.loads(out))
        out = subprocess.run(["wlopm"], capture_output=True, text=True, timeout=3).stdout
        return all(not ln.split()[-1:] == ["off"] for ln in out.splitlines() if ln.strip())
    except Exception:
        return True
