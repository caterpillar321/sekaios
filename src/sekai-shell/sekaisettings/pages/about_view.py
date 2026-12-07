"""설정 › 시스템 정보 — 화면.

줄마다 "이름 ······· 값" 이던 목록(넓은 창에서 가운데가 텅 비고, 무엇이 중요한지 안 보였다)을 바꿨다 (2026-12-07):
  머리 카드   기기 모양 틀 안에 지금 바탕화면 · PC 이름(크게) · 모델 · [이름 바꾸기] · 작은 띠(SekaiOS 판·빌드)
              뒤에 Origami 처럼 45° 로 겹친 종이 띠를 민트로 은은하게 (반짝임·3D 없이)
  장치 사양   종이 타일 격자 — 갈래마다 작은 색 점, 저장소·배터리는 막대. [복사]
  SekaiOS     같은 격자 — 판·빌드·설치한 날·기반·커널·셸·화면 합성기. [복사] · 다음 로그인 합성기 고르기
  도구        아이콘 타일 (시스템 모니터·터미널·업데이트·복구·이벤트 뷰어)
정보 모으기는 about.py 의 함수들 + 여기 — 모두 짧은 명령(lspci·lscpu·lsblk·sekai-hyprctl)이라 그리면서 부른다.
"""
import json
import math
import os
import platform
import re
import shutil
import subprocess

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

from ..util import human_bytes, spawn  # noqa: E402
from ..widgets import Page, combo, row  # noqa: E402

# 갈래 색 점 — 머티리얼 색을 어두운 바탕에 맞게 눅인 것 (settings.css .dot-*)
GENERIC = re.compile(r"^(system product name|system manufacturer|to be filled.*|default string|o\.e\.m\.?|"
                     r"not applicable|none|unknown|\s*)$", re.I)
VENDORS = {"asustek computer inc.": "ASUS", "lenovo": "Lenovo", "hp": "HP", "hewlett-packard": "HP",
           "dell inc.": "Dell", "micro-star international co., ltd.": "MSI", "gigabyte technology co., ltd.": "GIGABYTE",
           "asrock": "ASRock", "samsung electronics co., ltd.": "Samsung", "lg electronics": "LG",
           "acer": "Acer", "microsoft corporation": "Microsoft", "apple inc.": "Apple", "framework": "Framework",
           "qemu": "QEMU", "innotek gmbh": "VirtualBox", "vmware, inc.": "VMware"}
LAPTOP_CHASSIS = {"8", "9", "10", "11", "14", "30", "31", "32"}


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def _run(cmd, timeout=3):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _vendor(v):
    low = v.lower().strip()
    for k, short in VENDORS.items():
        if low.startswith(k):
            return short
    return v.replace(" Corporation", "").replace(" Inc.", "").strip()


def model():
    """제조사 + 모델 — 조립 PC 면 메인보드 (예: ASUS ExpertBook P5405CSA · ASUS ROG STRIX B650E-I)"""
    d = "/sys/class/dmi/id/"
    v, p = _read(d + "sys_vendor"), _read(d + "product_name")
    if p and not GENERIC.match(p):
        vv = _vendor(v) if v and not GENERIC.match(v) else ""
        return f"{vv} {p}".strip() if vv and not p.lower().startswith(vv.lower()) else p
    bv, bn = _read(d + "board_vendor"), _read(d + "board_name")
    if bn and not GENERIC.match(bn):
        return f"{_vendor(bv)} {bn}".strip() + " 메인보드"
    return "알 수 없는 PC"


def is_laptop():
    return _read("/sys/class/dmi/id/chassis_type") in LAPTOP_CHASSIS or os.path.isdir("/sys/class/power_supply/BAT0")


def cpu_cores():
    """(코어, 스레드)"""
    out = _run(["lscpu", "-p=CORE,CPU"])
    cores, cpus = set(), set()
    for line in out.splitlines():
        if line and not line.startswith("#"):
            c, u = (line.split(",") + ["", ""])[:2]
            cores.add(c)
            cpus.add(u)
    return (len(cores) or os.cpu_count() or 0), (len(cpus) or os.cpu_count() or 0)


def gpus():
    """그래픽 이름들 — lspci 의 [상품명] 을 쓰고 제조사를 앞에 (예: NVIDIA GeForce RTX 5090, Intel Arc Graphics 140V)"""
    names = []
    for line in _run(["lspci", "-mm"]).splitlines():
        parts = re.findall(r'"([^"]*)"', line)
        if len(parts) < 3 or not re.search(r"VGA|3D|Display", parts[0]):
            continue
        vend, dev = parts[1], parts[2]
        m = re.search(r"\[([^\]]+)\]", dev)
        name = m.group(1) if m else dev
        short = "AMD" if "AMD" in vend or "ATI" in vend else _vendor(vend).split()[0]
        if not name.lower().startswith(short.lower()):
            name = f"{short} {name}"
        if name not in names:
            names.append(name)
    return names


# 모니터 EDID 제조사 → 흔히 부르는 이름 (EDID 는 회사 정식 이름이나 PNP 코드 이름을 준다)
MONITOR_MAKERS = {"microstep": "MSI", "hp inc.": "HP", "hewlett packard": "HP", "samsung electric company": "Samsung",
                  "lg electronics": "LG", "goldstar company ltd": "LG", "dell inc.": "Dell", "ancor communications inc": "ASUS",
                  "asustek computer inc": "ASUS", "acer technologies": "Acer", "lenovo group limited": "Lenovo",
                  "beijing oriental electronics": "BOE", "boe": "BOE", "au optronics": "AUO", "sharp corporation": "Sharp",
                  "chimei innolux corporation": "Innolux", "gigabyte technology co., ltd.": "GIGABYTE",
                  "benq corporation": "BenQ", "viewsonic corporation": "ViewSonic", "philips consumer electronics company": "Philips"}


def _monitor_name(m):
    make, model = (m.get("make") or "").strip(), (m.get("model") or "").strip()
    if not make and not model:
        return m.get("description") or m.get("name") or ""
    short = MONITOR_MAKERS.get(make.lower(), make)
    if model.lower().startswith(short.lower()):
        short = ""
    # 노트북 패널은 모델이 0x0BC7 같은 번호뿐 — "BOE 패널" 로
    if re.fullmatch(r"0x[0-9A-Fa-f]{4}", model):
        return f"{short} 내장 화면".strip()
    return f"{short} {model}".strip()


def displays():
    """[(이름, '2560 × 1600 · 144Hz · 160%')]"""
    tool = shutil.which("sekai-hyprctl") or shutil.which("hyprctl")
    if not tool:
        return []
    try:
        mons = json.loads(_run([tool, "-j", "monitors"]) or "[]")
    except ValueError:
        return []
    out = []
    for m in mons:
        sc = float(m.get("scale") or 1)
        txt = f"{m.get('width')} × {m.get('height')} · {round(float(m.get('refreshRate') or 60))}Hz · {round(sc * 100)}%"
        out.append((_monitor_name(m), txt))
    return out


def battery_health():
    """배터리 건강도 % (설계 용량 대비) — 모르면 None"""
    for d in sorted(os.listdir("/sys/class/power_supply")) if os.path.isdir("/sys/class/power_supply") else []:
        base = f"/sys/class/power_supply/{d}/"
        if _read(base + "type") != "Battery" or _read(base + "scope") == "Device":
            continue
        for full, design in (("energy_full", "energy_full_design"), ("charge_full", "charge_full_design")):
            a, b = _read(base + full), _read(base + design)
            if a.isdigit() and b.isdigit() and int(b) > 0:
                return min(100, round(int(a) * 100 / int(b)))
    return None


def root_disk_model():
    src = _run(["findmnt", "-no", "SOURCE", "/"]).strip().split("[")[0]
    if not src:
        return ""
    pk = _run(["lsblk", "-no", "PKNAME", src]).strip().splitlines()
    dev = "/dev/" + pk[0] if pk and pk[0] else src
    m = _run(["lsblk", "-ndo", "MODEL", dev]).strip()
    # 모델 꼬리의 부품 번호는 뺀다 — "WD PC SN5000S SDEQNSJ-1T00-1002" → "WD PC SN5000S"
    words = m.split()
    while len(words) > 2 and re.search(r"[-_].*\d|^\w{7,}\d", words[-1]):
        words.pop()
    return " ".join(words)


def _dec_size(b):
    """제조사 표기처럼 10진 (1 TB · 500 GB · 256 GB)"""
    for unit, n in (("TB", 10 ** 12), ("GB", 10 ** 9)):
        if b >= n * 0.95:
            v = b / n
            return f"{v:.0f} {unit}" if v >= 10 or abs(v - round(v)) < 0.05 else f"{v:.1f} {unit}"
    return f"{b // 10 ** 6} MB"


def drives():
    """디스크마다 {model, kind, size, sys, letter, used, total} — 내장 먼저, USB 뒤로. 루프·zram·광학 드라이브는 뺀다"""
    try:
        data = json.loads(_run(["lsblk", "-J", "-b", "-o",
                                "NAME,MODEL,SIZE,TYPE,TRAN,ROTA,RM,MOUNTPOINTS,FSUSED,FSSIZE"]) or "{}")
    except ValueError:
        return []
    out = []
    for d in data.get("blockdevices") or []:
        if d.get("type") != "disk" or not int(d.get("size") or 0) or d.get("name", "").startswith(("zram", "loop")):
            continue
        model = (d.get("model") or "").strip()
        tran = d.get("tran") or ""
        ssd = "ssd" in model.lower() or "nvme" in (tran or "") or not d.get("rota")
        if tran == "nvme":
            kind = "NVMe SSD"
        elif tran == "usb":
            kind = "USB " + ("SSD" if "ssd" in model.lower() else ("HDD" if d.get("rota") and "ssd" not in model.lower()
                                                                    else "저장 장치"))
        else:
            kind = "SATA SSD" if ssd else "하드 디스크"
        if not model or model.lower() in ("generic", "usb", "mass storage"):
            model = "USB 저장 장치" if tran == "usb" else "디스크"
        used = total = 0
        mounts, sysd, letter = [], False, ""
        for c in [d] + list(d.get("children") or []):
            mps = [m for m in (c.get("mountpoints") or []) if m]
            if not mps:
                continue
            mounts += mps
            if c.get("fssize"):
                used += int(c.get("fsused") or 0)
                total += int(c.get("fssize") or 0)
            for m in mps:
                if m == "/":
                    sysd = True
                mm = re.fullmatch(r"/mnt/([a-z])", m)
                if mm:
                    letter = mm.group(1).upper() + ":"
        out.append({"model": model, "kind": kind, "size": int(d["size"]), "sys": sysd, "letter": letter,
                    "used": used, "total": total, "usb": tran == "usb", "mounted": bool(mounts)})
    out.sort(key=lambda x: (not x["sys"], x["usb"], -x["size"]))
    return out


def shell_version():
    """sekai-shell 0.2.0+20261207.1855-sekai1 → '0.2.0 · 2026-12-07 판'"""
    v = _run(["dpkg-query", "-W", "-f=${Version}", "sekai-shell"]).strip()
    m = re.match(r"([\d.]+)\+(\d{4})(\d{2})(\d{2})", v)
    return f"{m.group(1)} · {m.group(2)}-{m.group(3)}-{m.group(4)} 판" if m else (v or "-")


# ── 그리기 조각 ─────────────────────────────────────────

def _lbl(text, cls=None, wrap=False, sel=False, chars=22):
    w = Gtk.Label(label=text, xalign=0)
    w.set_line_wrap(wrap)
    if wrap:
        # 줄을 바꿀 수 있게 — 긴 글(모델·CPU 이름)이 최소 너비를 키우면 창보다 넓어져 오른쪽이 잘렸다
        w.set_line_wrap_mode(2)                         # Pango.WrapMode.WORD_CHAR
        w.set_width_chars(min(chars, 12))
        w.set_max_width_chars(chars)
    if sel:
        w.set_selectable(True)
        w.set_can_focus(False)
    if cls:
        for c in cls.split():
            w.get_style_context().add_class(c)
    return w


def _accent(store):
    a = (store.get("appearance") or {}).get("accent") or "#39c5bb"
    try:
        a = a.lstrip("#")
        return tuple(int(a[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except (ValueError, IndexError):
        return (0.22, 0.77, 0.73)


def _paper_strips(area, cr, rgb):
    """머리 카드 뒤 — Origami 처럼 45° 로 겹친 종이 띠 셋 (민트 둘·중성 하나), 종이 밑그림자 살짝"""
    w, h = area.get_allocated_width(), area.get_allocated_height()
    r = 10
    cr.new_sub_path()                                    # 카드 둥근 모서리에 맞춰 자른다
    cr.arc(w - r, r, r, -math.pi / 2, 0)
    cr.arc(w - r, h - r, r, 0, math.pi / 2)
    cr.arc(r, h - r, r, math.pi / 2, math.pi)
    cr.arc(r, r, r, math.pi, 1.5 * math.pi)
    cr.close_path()
    cr.clip()
    strips = [(0.62, 0.20, (*rgb, 0.10)), (0.74, 0.12, (1, 1, 1, 0.035)), (0.84, 0.16, (*rgb, 0.16))]
    for x0, width, col in strips:
        a, b = w * x0, w * (x0 + width)
        # 종이 밑그림자 — 띠의 왼쪽 가장자리를 따라 짧게
        cr.set_source_rgba(0, 0, 0, 0.18)
        cr.move_to(a - 6, h)
        cr.line_to(a - 6 + h, 0)
        cr.line_to(a + h, 0)
        cr.line_to(a, h)
        cr.close_path()
        cr.fill()
        cr.set_source_rgba(*col)
        cr.move_to(a, h)
        cr.line_to(a + h, 0)
        cr.line_to(b + h, 0)
        cr.line_to(b, h)
        cr.close_path()
        cr.fill()
    return False


def _wallpaper_thumb(store, w, h):
    path = (store.get("wallpaper") or {}).get("path") or ""
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file(path)
    except (GLib.Error, TypeError):
        return None
    sw, sh = pb.get_width(), pb.get_height()
    s = max(w / sw, h / sh)
    tw, th = max(w, round(sw * s)), max(h, round(sh * s))
    pb = pb.scale_simple(tw, th, GdkPixbuf.InterpType.BILINEAR)
    return pb.new_subpixbuf((tw - w) // 2, (th - h) // 2, w, h)


def _device(store, laptop):
    """기기 모양 틀 — 화면(지금 바탕화면) + 노트북 받침 또는 모니터 받침대"""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    box.set_valign(Gtk.Align.CENTER)
    screen = Gtk.Box()
    screen.get_style_context().add_class("device-screen")
    scale = box.get_scale_factor() or 1
    pb = _wallpaper_thumb(store, 144 * scale, 90 * scale)
    if pb is not None:
        surf = Gdk.cairo_surface_create_from_pixbuf(pb, scale, None)
        img = Gtk.Image.new_from_surface(surf)
    else:
        img = Gtk.Box()
        img.set_size_request(144, 90)
    screen.add(img)
    box.pack_start(screen, False, False, 0)
    if laptop:
        base = Gtk.Box()
        base.get_style_context().add_class("device-base")
        base.set_size_request(170, 7)
        base.set_halign(Gtk.Align.CENTER)
        box.pack_start(base, False, False, 0)
    else:
        neck = Gtk.Box()
        neck.get_style_context().add_class("device-neck")
        neck.set_size_request(18, 14)
        neck.set_halign(Gtk.Align.CENTER)
        foot = Gtk.Box()
        foot.get_style_context().add_class("device-foot")
        foot.set_size_request(76, 5)
        foot.set_halign(Gtk.Align.CENTER)
        box.pack_start(neck, False, False, 0)
        box.pack_start(foot, False, False, 0)
    return box


def _chip(text, cls="chip"):
    c = _lbl(text, cls)
    return c


def _hero(page, store, osr, build):
    # 카드 바탕은 바깥 상자(CSS), 종이 띠는 안쪽 상자의 그리기에서 자식(글자·단추)보다 먼저 — 띠가 글자 밑으로 깔린다
    ov = Gtk.Box()
    ov.get_style_context().add_class("about-hero")
    rgb = _accent(store)
    content = Gtk.Box(spacing=24)
    content.get_style_context().add_class("about-hero-in")
    content.connect("draw", lambda a, cr: _paper_strips(a, cr, rgb))
    content.pack_start(_device(store, is_laptop()), False, False, 0)
    txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    txt.set_valign(Gtk.Align.CENTER)
    name = _lbl(platform.node(), "about-name", wrap=True, sel=True, chars=24)
    txt.pack_start(name, False, False, 0)
    txt.pack_start(_lbl(model(), "about-model", wrap=True, sel=True, chars=36), False, False, 0)
    chips = Gtk.FlowBox()
    chips.set_selection_mode(Gtk.SelectionMode.NONE)
    chips.set_min_children_per_line(2)
    chips.set_max_children_per_line(4)
    chips.set_column_spacing(6)
    chips.set_row_spacing(6)
    chips.set_halign(Gtk.Align.START)
    chips.set_margin_top(8)
    chips.add(_chip(osr.get("PRETTY_NAME", "SekaiOS"), "chip chip-accent"))
    if build:
        chips.add(_chip(f"빌드 {build}"))       # 지금 판의 빌드 (업데이트로 올라간다)
    for child in chips.get_children():
        child.set_can_focus(False)
    txt.pack_start(chips, False, False, 0)
    b_rename = Gtk.Button(label="PC 이름 바꾸기")
    b_rename.get_style_context().add_class("flat-btn")
    b_rename.get_style_context().add_class("hero-link")
    b_rename.set_halign(Gtk.Align.START)
    b_rename.set_margin_top(6)
    b_rename.connect("clicked", lambda *_: _rename_dialog(page, name))
    txt.pack_start(b_rename, False, False, 0)
    content.pack_start(txt, True, True, 0)
    ov.pack_start(content, True, True, 0)
    return ov


def _rename_dialog(page, name_label):
    win = page.get_toplevel()
    d = Gtk.Dialog(title="PC 이름 바꾸기", transient_for=win if isinstance(win, Gtk.Window) else None, modal=True)
    d.add_button("취소", Gtk.ResponseType.CANCEL)
    ok = d.add_button("바꾸기", Gtk.ResponseType.OK)
    ok.get_style_context().add_class("accent-btn")
    box = d.get_content_area()
    box.set_spacing(10)
    box.set_border_width(18)
    box.add(_lbl("다른 기기가 네트워크에서 이 PC 를 볼 때 쓰는 이름입니다.\n영문 글자·숫자·하이픈(-)만, 63자까지.", "row-sub", wrap=True))
    e = Gtk.Entry(text=platform.node())
    e.set_activates_default(True)
    box.add(e)
    d.set_default_response(Gtk.ResponseType.OK)
    msg = _lbl("", "row-sub")
    box.add(msg)

    def valid(*_):
        ok.set_sensitive(bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,62}", e.get_text())))
    e.connect("changed", valid)
    valid()
    d.show_all()
    if d.run() == Gtk.ResponseType.OK:
        new = e.get_text()
        # 관리자 인증 — 호스트 이름과 /etc/hosts 의 127.0.1.1 줄을 함께 (안 바꾸면 sudo 가 "unable to resolve host" 를 낸다).
        #   이름은 위 검사로 영문·숫자·하이픈뿐이라 셸에 넘겨도 안전하다
        cmd = ["pkexec", "/bin/sh", "-c",
               'hostnamectl hostname "$1" && sed -i "s/^127\\.0\\.1\\.1[[:space:]].*/127.0.1.1\\t$1/" /etc/hosts', "sh", new]
        try:
            ok_run = subprocess.run(cmd, capture_output=True, timeout=120).returncode == 0
        except (OSError, subprocess.SubprocessError):
            ok_run = False
        if ok_run:
            name_label.set_text(new)
    d.destroy()


def _card(title, copy_text=None):
    """종이 카드 — 머리(제목 + [복사]) 와 타일 격자를 돌려준다"""
    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    card.get_style_context().add_class("spec-card")
    head = Gtk.Box(spacing=8)
    head.get_style_context().add_class("spec-card-head")
    head.pack_start(_lbl(title, "spec-card-title"), True, True, 0)
    if copy_text is not None:
        b = Gtk.Button()
        inner = Gtk.Box(spacing=6)
        inner.pack_start(Gtk.Image.new_from_icon_name("edit-copy-symbolic", Gtk.IconSize.BUTTON), False, False, 0)
        lb = Gtk.Label(label="복사")
        inner.pack_start(lb, False, False, 0)
        b.add(inner)
        b.get_style_context().add_class("flat-btn")

        def copied(*_):
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(copy_text(), -1)
            lb.set_text("복사했습니다")
            GLib.timeout_add(1800, lambda: (lb.set_text("복사"), False)[1])
        b.connect("clicked", copied)
        head.pack_end(b, False, False, 0)
    card.pack_start(head, False, False, 0)
    grid = _Tiles(2)
    grid.get_style_context().add_class("spec-grid")
    card.pack_start(grid, False, False, 0)
    return card, grid


class _Tiles(Gtk.Grid):
    """타일 격자 — 열 너비는 같고, 줄 높이는 그 줄의 타일만큼 (FlowBox 동질은 모든 타일을 가장 큰 것에 맞춰 빈 칸이 컸다).
    창이 넓으면 한 칸 더 (wide 너비 이상이면 cols + 1). 마지막 줄은 남은 폭을 나눠 채운다 — 기기마다 타일 수가 달라
    (데스크톱 모니터 하나 4개 · 노트북 5개) 마지막 줄에 하나만 덩그러니 남거나 빈칸이 생겼다 (사용자: "짜치지 않나").
    그래서 줄마다 타일 수를 고르게 나눈다 (_relayout)"""
    def __init__(self, cols, wide=980):
        super().__init__(column_spacing=8, row_spacing=8, column_homogeneous=True)
        self.base, self.cols, self.wide, self.items = cols, cols, wide, []
        self.connect("size-allocate", self._on_alloc)

    def put(self, w):
        w.set_hexpand(True)
        self.items.append(w)
        self._relayout()

    def _on_alloc(self, _w, alloc):
        want = self.base + 1 if alloc.width >= self.wide else self.base
        if want != self.cols:
            self.cols = want
            GLib.idle_add(self._relayout)               # 배치 도중에 자식을 옮기지 않게

    def _relayout(self):
        """줄 수를 먼저 정하고(타일 수 ÷ 열 수 올림) 타일을 줄마다 고르게 나눈다 — 4개 2+2 · 5개 3+2 · 7개 3+2+2.
        마지막 줄만 채우면 4개가 3+1, 7개가 3+3+1 로 하나가 덩그러니 남았다 (사용자 지적). 격자는 12칸 — 한 줄에
        1·2·3·4·6개 어느 것이든 나누어떨어진다"""
        for w in self.get_children():
            self.remove(w)
        n, c = len(self.items), self.cols
        if not n:
            return False
        rows = -(-n // c)
        base, extra = divmod(n, rows)
        counts = [base + 1 if r < extra else base for r in range(rows)]
        unit, i = 12, 0
        for r, k in enumerate(counts):
            span = unit // k
            for j in range(k):
                w = self.items[i]
                i += 1
                left = j * span
                self.attach(w, left, r, unit - left if j == k - 1 else span, 1)
        return False


def _spec(grid, dot, cap, val, sub=None, frac=None):
    """타일 하나 — 색 점 · 갈래 이름(작게) · 값(크게) · 덧말 · 막대(0..1)"""
    t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
    t.get_style_context().add_class("spec")
    top = Gtk.Box(spacing=7)
    d = Gtk.Box()
    d.set_size_request(8, 8)
    d.set_valign(Gtk.Align.CENTER)
    d.get_style_context().add_class("dot")
    d.get_style_context().add_class(f"dot-{dot}")
    top.pack_start(d, False, False, 0)
    top.pack_start(_lbl(cap, "spec-cap"), False, False, 0)
    t.pack_start(top, False, False, 0)
    v = _lbl(val, "spec-val", wrap=True, sel=True, chars=26)
    t.pack_start(v, False, False, 0)
    if sub:
        t.pack_start(_lbl(sub, "spec-sub", wrap=True, chars=30), False, False, 0)
    if frac is not None:
        bar = Gtk.LevelBar()
        bar.set_value(max(0.0, min(1.0, frac)))
        bar.get_style_context().add_class("spec-bar")
        bar.set_margin_top(4)
        t.pack_start(bar, False, False, 0)
    grid.put(t)


def _tool(grid, icon, title, sub, cmd):
    b = Gtk.Button()
    b.get_style_context().add_class("tool-tile")
    box = Gtk.Box(spacing=12)
    img = Gtk.Image.new_from_icon_name(icon[0], Gtk.IconSize.DND)
    th = Gtk.IconTheme.get_default()
    for n in icon:
        if th.has_icon(n):
            img = Gtk.Image.new_from_icon_name(n, Gtk.IconSize.DND)
            break
    img.set_pixel_size(28)
    box.pack_start(img, False, False, 0)
    txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
    txt.set_valign(Gtk.Align.CENTER)
    txt.pack_start(_lbl(title, "tool-title"), False, False, 0)
    txt.pack_start(_lbl(sub, "tool-sub", wrap=True, chars=24), False, False, 0)
    box.pack_start(txt, True, True, 0)
    box.pack_end(Gtk.Image.new_from_icon_name("go-next-symbolic", Gtk.IconSize.BUTTON), False, False, 0)
    b.add(box)
    b.connect("clicked", lambda *_: spawn(cmd))
    grid.put(b)


# ── 페이지 ──────────────────────────────────────────────

def build(store, about):
    """about: about.py 모듈 (정보 함수 _os_release·_cpu·_meminfo·image_build·_compositor·합성기 고르기)"""
    osr = about._os_release()
    build_no = about.image_build()                  # 처음 설치한 이미지 (/etc/sekai/build)
    os_b = about.os_build()                         # 지금 판 — 업데이트로 올라간다
    p = Page("시스템 정보")
    p.add_widget(_hero(p, store, osr, os_b))

    # ── 장치 사양 ──
    lines = []
    cores, threads = cpu_cores()
    mem = about._meminfo()
    gl = gpus()
    disp = displays()
    bat = None
    try:
        from sekaishell import power
        bat = power.battery()
    except Exception:
        pass
    health = battery_health() if bat else None
    du = None
    try:
        du = shutil.disk_usage("/")
    except OSError:
        pass

    card, grid = _card("장치 사양", lambda: "\n".join(lines))
    cpu = about._cpu()
    _spec(grid, "blue", "프로세서", cpu, f"{cores}코어 · {threads}스레드" if cores else None)
    lines += [f"장치 이름\t{platform.node()}", f"모델\t{model()}", f"프로세서\t{cpu} ({cores}코어 {threads}스레드)"]
    _spec(grid, "purple", "메모리", human_bytes(mem), "설치된 RAM")
    lines.append(f"메모리\t{human_bytes(mem)}")
    if gl:
        _spec(grid, "green", "그래픽", "\n".join(gl))
        lines.append("그래픽\t" + ", ".join(gl))
    for i, (dn, dt) in enumerate(disp[:3]):
        _spec(grid, "orange", "화면" if len(disp) == 1 else f"화면 {i + 1}", dt, dn or None)
        lines.append(f"화면\t{dt} {dn}".rstrip())
    # 내장 디스크만 — USB 로 붙인 외장(DAS·외장 SSD)은 꽂았다 빼는 것이라 PC 사양이 아니다 (사용자: "das 의 디스크도
    #   보여주는거 맞음?"). 외장은 나중에 저장소 설정에서
    drv = [x for x in drives() if not x["usb"]]
    # 저장소는 아래 드라이브 카드가 디스크마다 보여 준다 — 여기에 요약 타일을 또 두면 같은 이야기를 두 번 했다 (사용자 지적).
    #   드라이브를 못 읽었을 때만 시스템 디스크 사용량을 여기에
    if not drv and du:
        _spec(grid, "cyan", "저장소", f"{human_bytes(du.used)} / {human_bytes(du.total)}", f"남은 공간 {human_bytes(du.free)}",
              frac=du.used / du.total if du.total else None)
    if bat:
        st = {"charging": "충전 중", "discharging": "배터리 사용 중", "full": "가득 참", "plugged": "전원 연결됨"}.get(
            bat.get("state"), "")
        sub = " · ".join(x for x in (st, f"건강도 {health}%" if health else "") if x)
        _spec(grid, "yellow", "배터리", f"{bat['pct']}%", sub or None, frac=bat["pct"] / 100)
        lines.append(f"배터리\t{bat['pct']}%" + (f" (건강도 {health}%)" if health else ""))
    p.add_widget(card)

    # ── 드라이브 — 디스크마다 (윈도우 C:·D: 처럼 문자가 있으면 같이, 연결 안 된 디스크도) ──
    if drv:
        dl = []
        card, grid = _card("드라이브", lambda: "\n".join(dl))
        for x in drv:
            tags = [x["kind"], _dec_size(x["size"])]
            if x["sys"]:
                tags.append("SekaiOS 시스템")
            if x["letter"] and not x["sys"]:
                pass                                    # 드라이브 문자는 타일 머리에 이미 (D:)
            if x["total"]:
                sub = " · ".join(tags) + f"\n{human_bytes(x['used'])} / {human_bytes(x['total'])} 사용"
                frac = x["used"] / x["total"]
            else:
                sub = " · ".join(tags) + ("\n연결 안 됨" if not x["mounted"] else "")
                frac = None
            _spec(grid, "cyan", x["letter"] or ("시스템" if x["sys"] else "드라이브"), x["model"], sub, frac=frac)
            dl.append(f"{(x['letter'] + ' ') if x['letter'] else ''}{x['model']}\t{' · '.join(tags)}" + (f" · {human_bytes(x['used'])}/{human_bytes(x['total'])}"
                                                           if x["total"] else ""))
        lines += [f"드라이브\t{d}" for d in dl]
        p.add_widget(card)

    # ── SekaiOS ──
    olines = []
    card, grid = _card("SekaiOS", lambda: "\n".join(olines))
    ver = osr.get("VERSION", "-")
    code = osr.get("VERSION_CODENAME", "")
    _spec(grid, "mint", "버전", ver.split(" (")[0] + (f" · 빌드 {os_b}" if os_b else ""),
          f"코드네임 {code.capitalize()}" if code else None)
    olines += [f"이름\t{osr.get('PRETTY_NAME', 'SekaiOS')}", f"버전\t{ver}", f"빌드\t{os_b or '-'}"]
    if build_no:
        b = build_no.replace(" (개발용)", "")
        date = ""
        try:
            date = dict(ln.strip().split("=", 1) for ln in open("/etc/sekai/build", encoding="utf-8")
                        if "=" in ln).get("DATE", "")
        except OSError:
            pass
        _spec(grid, "mint", "설치한 이미지", f"빌드 {b}" + (" · 개발용" if "개발용" in build_no else ""),
              f"{date} 에 구움" if date else None)
        olines.append(f"빌드\t{build_no}" + (f" ({date})" if date else ""))
    base = "Debian %s (%s)" % (osr.get("DEBIAN_VERSION_ID", "?"), osr.get("DEBIAN_VERSION_CODENAME", "?"))
    _spec(grid, "red", "기반", base, "데비안 안정판 위에 SekaiOS 를 얹었습니다")
    _spec(grid, "gray", "커널", platform.release())
    sv = shell_version()
    _spec(grid, "mint", "데스크톱", "SekaiOS 셸", sv)
    comp = about._compositor()
    _spec(grid, "teal", "화면 합성기", comp.split(" (")[0], comp[comp.find("(") + 1:-1] if "(" in comp else None)
    olines += [f"기반\t{base}", f"커널\t{platform.release()}", f"데스크톱\tSekaiOS 셸 {sv}", f"화면 합성기\t{comp}"]
    p.add_widget(card)

    if shutil.which("labwc") and os.path.isdir("/usr/share/sekai/labwc"):
        s = p.section()
        row(s, "다음 로그인에 쓸 합성기", "WorldLink 가 뜨지 못하면 레거시로 다시 띄웁니다 — 바꾸면 다시 로그인할 때부터",
            icon=["preferences-system-windows", "wayland", "preferences-desktop-effects", "video-display"],
            control=combo([("worldlink", "WorldLink (기본)"), ("worldlink-legacy", "WorldLink 레거시 (Hyprland 기반)")],
                          about._chosen_compositor(), about._choose_compositor))

    # ── 도구 ──
    tl = _lbl("관련 도구", "section-title")
    p.add_widget(tl)
    tools = _Tiles(2, wide=640)
    _tool(tools, ["utilities-system-monitor", "xfce4-taskmanager"], "작업 관리자", "실행 중인 앱과 자원 사용량", "sekai-taskmgr")
    _tool(tools, ["utilities-terminal", "terminal"], "터미널", "명령줄",
          store.get("apps", "terminal", "sekai-terminal"))
    _tool(tools, ["system-software-update", "software-update-available"], "업데이트", "새 판 확인과 설치",
          "sekai-settings --page=update")
    _tool(tools, ["document-revert", "edit-undo", "system-restore"], "복구", "이전 상태로 되돌리기",
          "sekai-settings --page=recovery")
    _tool(tools, ["logviewer", "utilities-log-viewer", "text-x-log"], "이벤트 뷰어", "시스템 기록",
          "sekai-admin --page=events")
    p.add_widget(tools)
    return p
