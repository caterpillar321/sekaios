"""방화벽 — 설정 › 방화벽과 "허용할까요?" 창(fwprompt)이 함께 쓰는 것: firewalld D-Bus 읽기, 연결을 기다리는 앱 찾기.
바꾸기는 언제나 /usr/libexec/sekai/sekai-firewall (pkexec)."""
import ipaddress
import os
import re
import subprocess

from gi.repository import GLib

from . import dbg

HELPER = "/usr/libexec/sekai/sekai-firewall"


def _out(cmd, timeout=6):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           env=dict(os.environ, LANG="C.UTF-8", LC_ALL="C.UTF-8"))
        return r.returncode, r.stdout.strip()
    except Exception as e:
        dbg("[방화벽] 실행 실패", cmd, e)
        return 1, ""


FW_BUS, FW_PATH = "org.fedoraproject.FirewallD1", "/org/fedoraproject/FirewallD1"


def _fw_call(method, args=None, iface="org.fedoraproject.FirewallD1.zone"):
    """firewalld 의 D-Bus 읽기 함수를 직접 — firewall-cmd 는 실행마다 설정 변경 권한부터 청해 인증 창을 띄웠다.
    읽기(info)는 polkit 규칙(50-sekai-firewall-info.rules)이 로그인한 사람에게 허용한다. 인증을 묻지 않는다"""
    from gi.repository import Gio
    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    r = bus.call_sync(FW_BUS, FW_PATH, iface, method, args, None, Gio.DBusCallFlags.NONE, 4000, None)
    return r.unpack()[0]


def _ephemeral():
    """임시 포트 범위 (커널이 나가는 연결에 붙여 주는 번호)"""
    try:
        with open("/proc/sys/net/ipv4/ip_local_port_range") as f:
            lo, hi = (int(x) for x in f.read().split()[:2])
        return lo, hi
    except (OSError, ValueError):
        return 32768, 60999


# 기기 찾기(mDNS·LLMNR·SSDP) — 앱마다 묻지 않는다. 네트워크 프로필이 정한다 (개인 = 열림, 공용 = 닫힘).
#   브라우저가 크롬캐스트 등을 찾느라 여는 것에 "허용할까요?"를 띄우지 않게
DISCOVERY_UDP = {5353, 5355, 1900}


_LOOP4 = "7F"                     # 127.x.x.x — /proc/net/tcp 의 주소는 낮은 바이트가 앞 (0100007F = 127.0.0.1)
_LOOP6 = ("00000000000000000000000001000000", "0000000000000000FFFF0000")   # ::1 · ::ffff:127.x (끝 8자리가 v4)


def _is_loopback(addr):
    """ss 의 주소가 이 컴퓨터 안(루프백)인가 — 127.x · ::1 · ::ffff:127.x (IPv6 소켓에 묶은 IPv4 루프백, 자바가 이렇게 연다).
    글자 비교만 하다 ::ffff:127.0.0.1 을 놓쳐 안드로이드 스튜디오 내부 포트에 "허용할까요?" 가 떴다 (2026-12-04)"""
    a = addr.split("%", 1)[0].strip("[]")
    try:
        ip = ipaddress.ip_address(a)
    except ValueError:
        return False
    return ip.is_loopback or (ip.version == 6 and ip.ipv4_mapped is not None and ip.ipv4_mapped.is_loopback)


def listen_signature():
    """지금 밖에서 들어오는 연결을 기다리는 포트들 — {(proto, port)} (127.0.0.1·::1 만 빼고).
    프로그램을 띄우지 않고 /proc/net 만 읽는다 — 몇 초마다 보는 값이 바뀌었을 때만 listening_apps(ss 등)를 부르려고"""
    out = set()
    lo, hi = _ephemeral()
    for proto, f, want in (("tcp", "tcp", "0A"), ("tcp", "tcp6", "0A"), ("udp", "udp", "07"), ("udp", "udp6", "07")):
        try:
            with open(f"/proc/net/{f}") as fh:
                next(fh, None)
                for line in fh:
                    parts = line.split()
                    if len(parts) < 4 or parts[3] != want:
                        continue
                    addr, _, port = parts[1].partition(":")
                    if len(addr) == 8 and addr.endswith(_LOOP4):
                        continue
                    if addr == _LOOP6[0] or (addr.startswith(_LOOP6[1]) and addr.endswith(_LOOP4)):
                        continue
                    port = int(port, 16)
                    if proto == "udp" and (lo <= port <= hi or port in DISCOVERY_UDP):
                        continue                 # listening_apps 와 같게 — 나가는 쪽 UDP 는 브라우저가 수시로 열고 닫는다
                    out.add((proto, port))
        except (OSError, ValueError):
            pass
    return frozenset(out)


def listening_apps():
    """밖에서 들어오는 연결을 기다리는 내 앱들 — [{id, name, ports}] (127.0.0.1·::1 에만 묶인 것은 빼고).
    임시 포트 범위의 UDP 는 뺀다 — 브라우저가 서버에 붙을 때(QUIC·WebRTC) 쓰는 나가는 쪽 소켓이라
    방화벽을 열지 않아도 응답은 들어온다. 그런데도 물어서 유튜브 하나에 "허용할까요?"가 두 번씩 떴다"""
    lo, hi = _ephemeral()
    _, out = _out(["ss", "-ltnupH"])
    apps = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 6:
            continue
        proto = "tcp" if parts[0].startswith("tcp") else "udp"
        local = parts[4]
        addr, _, port = local.rpartition(":")
        if not port.isdigit() or _is_loopback(addr):
            continue
        if proto == "udp" and (lo <= int(port) <= hi or int(port) in DISCOVERY_UDP):
            continue
        m = re.search(r'users:\(\("([^"]+)",pid=(\d+)', line)
        if not m:
            continue                                     # 다른 사용자(관리자)의 프로세스 — 이름을 볼 수 없다
        name, pid = m.group(1), m.group(2)
        a = apps.setdefault(name, {"name": name, "ports": [], "pids": set()})
        a["pids"].add(pid)
        p = f"{port}/{proto}"
        if p not in a["ports"]:
            a["ports"].append(p)
    out = []
    for name, a in apps.items():
        app_id = re.sub(r"[^a-z0-9.-]", "-", name.lower()).strip("-.")[:40] or "app"
        try:
            exe = os.readlink(f"/proc/{next(iter(a['pids']))}/exe")
        except OSError:
            exe = name
        out.append({"id": app_id, "name": _pretty_name(name, a["pids"]), "ports": sorted(a["ports"])[:16], "exe": exe})
    return sorted(out, key=lambda x: x["name"].lower())


def _pretty_name(proc, pids):
    """프로세스 이름 → 시작 메뉴의 앱 이름 (실행 파일이 같은 .desktop 이 있으면). 없으면 프로세스 이름"""
    try:
        from gi.repository import Gio
        exe = os.path.basename(os.readlink(f"/proc/{next(iter(pids))}/exe"))
        for info in Gio.AppInfo.get_all():
            ex = (info.get_executable() or "")
            if ex and os.path.basename(ex) in (exe, proc):
                return re.sub(r"[\x00-\x1f<>&\"']", "", info.get_display_name() or proc)[:60] or proc
    except Exception:
        pass
    return re.sub(r"[\x00-\x1f<>&\"']", "", proc)[:60] or "앱"


def running():
    return _out(["systemctl", "is-active", "firewalld.service"])[1] == "active"


def zone_ports(zone):
    """그 존에서 열린 포트 — 서비스의 포트까지 펼쳐서 {"8765/tcp", …}"""
    out = set()
    try:
        out |= {f"{p}/{proto}" for p, proto in _fw_call("getPorts", GLib.Variant("(s)", (zone,)))}
        for svc in _fw_call("getServices", GLib.Variant("(s)", (zone,))):
            cfg = _fw_call("getServiceSettings2", GLib.Variant("(s)", (svc,)), iface="org.fedoraproject.FirewallD1")
            out |= {f"{p}/{proto}" for p, proto in cfg.get("ports", [])}
    except Exception as e:
        dbg("[방화벽] 존을 읽지 못함", zone, e)
    return out


def app_service(app_id):
    """허용한 앱(sekai-app-<id>)의 (포트 집합, "home"|"all") — 없으면 None.
    모든 네트워크 허용이면 공용 존에도 들어 있다 (sekai-firewall app add)"""
    svc = f"sekai-app-{app_id}"
    try:
        cfg = _fw_call("getServiceSettings2", GLib.Variant("(s)", (svc,)), iface="org.fedoraproject.FirewallD1")
        ports = {f"{p}/{proto}" for p, proto in cfg.get("ports", [])}
        where = "all" if svc in _fw_call("getServices", GLib.Variant("(s)", ("public",))) else "home"
        return ports, where
    except Exception:
        return None


def public_connections():
    """지금 연결된 네트워크 중 공용(public)인 것 — [(uuid, 이름)]. 존을 안 정한 연결도 공용"""
    out = []
    _, txt = _out(["nmcli", "-t", "-f", "UUID,DEVICE,NAME", "connection", "show", "--active"])
    for line in txt.splitlines():
        parts = line.split(":", 2)
        if len(parts) < 3 or not parts[0] or parts[1] in ("", "lo"):
            continue
        z = _out(["nmcli", "-g", "connection.zone", "connection", "show", "uuid", parts[0]])[1].strip()
        if z not in ("home",):
            out.append((parts[0], parts[2].replace("\\:", ":")))
    return out


def active_zones():
    """지금 연결된 네트워크들의 존 — 비어 있으면(존을 안 정한 연결) public"""
    zones = set()
    _, out = _out(["nmcli", "-t", "-f", "UUID,DEVICE", "connection", "show", "--active"])
    for line in out.splitlines():
        uuid, _, dev = line.partition(":")
        if not uuid or dev in ("", "lo"):
            continue
        z = _out(["nmcli", "-g", "connection.zone", "connection", "show", "uuid", uuid])[1].strip()
        zones.add(z if z in ("public", "home") else "public")
    return zones or {"public"}
