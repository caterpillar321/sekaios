/*
 * sekai-winshot — 창 하나를 캡처해 작게 줄인 그림을 내보낸다 (작업 표시줄 창 미리보기·작업 보기).
 *
 *   sekai-winshot <창 주소(16진)> <최대 너비> <최대 높이>       Hyprland(WorldLink) — hyprland-toplevel-export-v1
 *   sekai-winshot ext:<identifier> <최대 너비> <최대 높이>      표준 — ext-foreign-toplevel-list 의 identifier 로
 *                                                             ext-image-copy-capture (labwc 등 wlroots 합성기)
 *
 * 표준 출력: "SWS1 <너비> <높이>\n" 다음에 RGBA 바이트 (너비*높이*4).
 * 가려진 창·다른 데스크톱의 창·최소화한 창도 찍힌다. 실패하면 아무것도 쓰지 않고 1 로 끝난다.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <wayland-client.h>

#include "hyprland-toplevel-export-v1-client-protocol.h"
#include "ext-foreign-toplevel-list-v1-client-protocol.h"
#include "ext-image-capture-source-v1-client-protocol.h"
#include "ext-image-copy-capture-v1-client-protocol.h"

/* v2 요청(capture_toplevel_with_wlr_toplevel_handle)이 가리키는 인터페이스 — 쓰지 않으니 이름만 */
const struct wl_interface zwlr_foreign_toplevel_handle_v1_interface = {
    "zwlr_foreign_toplevel_handle_v1", 3, 0, NULL, 0, NULL};

static struct wl_shm *shm;
static struct hyprland_toplevel_export_manager_v1 *mgr;
static struct ext_foreign_toplevel_list_v1 *tl_list;
static struct ext_foreign_toplevel_image_capture_source_manager_v1 *src_mgr;
static struct ext_image_copy_capture_manager_v1 *copy_mgr;

static struct {
    int      have_buffer, buffer_done, ready, failed;
    uint32_t format, width, height, stride, flags;
} fr;

static void reg_global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t ver) {
    (void)d;
    if (strcmp(iface, wl_shm_interface.name) == 0)
        shm = wl_registry_bind(r, name, &wl_shm_interface, 1);
    else if (strcmp(iface, hyprland_toplevel_export_manager_v1_interface.name) == 0)
        mgr = wl_registry_bind(r, name, &hyprland_toplevel_export_manager_v1_interface, ver < 2 ? ver : 2);
    else if (strcmp(iface, ext_foreign_toplevel_list_v1_interface.name) == 0)
        tl_list = wl_registry_bind(r, name, &ext_foreign_toplevel_list_v1_interface, 1);
    else if (strcmp(iface, ext_foreign_toplevel_image_capture_source_manager_v1_interface.name) == 0)
        src_mgr = wl_registry_bind(r, name, &ext_foreign_toplevel_image_capture_source_manager_v1_interface, 1);
    else if (strcmp(iface, ext_image_copy_capture_manager_v1_interface.name) == 0)
        copy_mgr = wl_registry_bind(r, name, &ext_image_copy_capture_manager_v1_interface, 1);
}
static void reg_remove(void *d, struct wl_registry *r, uint32_t name) { (void)d; (void)r; (void)name; }
static const struct wl_registry_listener reg_listener = {reg_global, reg_remove};

/* 형식 → 한 픽셀 바이트 수와 메모리에서 R·G·B·A 의 자리 (A 없으면 -1). 모르는 형식이면 0
 *   labwc(wlroots 장면 캡처)는 3바이트 BGR888 만 내주기도 한다 */
static int fmt_info(uint32_t f, int *bpp, int *ri, int *gi, int *bi, int *ai) {
    switch (f) {
    case WL_SHM_FORMAT_ARGB8888: *bpp = 4; *ri = 2; *gi = 1; *bi = 0; *ai = 3; return 1;
    case WL_SHM_FORMAT_XRGB8888: *bpp = 4; *ri = 2; *gi = 1; *bi = 0; *ai = -1; return 1;
    case WL_SHM_FORMAT_ABGR8888: *bpp = 4; *ri = 0; *gi = 1; *bi = 2; *ai = 3; return 1;
    case WL_SHM_FORMAT_XBGR8888: *bpp = 4; *ri = 0; *gi = 1; *bi = 2; *ai = -1; return 1;
    case WL_SHM_FORMAT_BGR888:   *bpp = 3; *ri = 0; *gi = 1; *bi = 2; *ai = -1; return 1;
    case WL_SHM_FORMAT_RGB888:   *bpp = 3; *ri = 2; *gi = 1; *bi = 0; *ai = -1; return 1;
    default: return 0;
    }
}
static int shm_ok(uint32_t f) {
    int b, r, g, bl, a;
    return fmt_info(f, &b, &r, &g, &bl, &a);
}

static void f_buffer(void *d, struct hyprland_toplevel_export_frame_v1 *f, uint32_t format, uint32_t w, uint32_t h,
                     uint32_t stride) {
    (void)d; (void)f;
    if (fr.have_buffer && shm_ok(fr.format))
        return;                              /* 이미 쓸 수 있는 형식을 받았다 */
    fr.format = format; fr.width = w; fr.height = h; fr.stride = stride;
    fr.have_buffer = 1;
}
static void f_damage(void *d, struct hyprland_toplevel_export_frame_v1 *f, uint32_t x, uint32_t y, uint32_t w,
                     uint32_t h) { (void)d; (void)f; (void)x; (void)y; (void)w; (void)h; }
static void f_flags(void *d, struct hyprland_toplevel_export_frame_v1 *f, uint32_t flags) {
    (void)d; (void)f;
    fr.flags = flags;
}
static void f_ready(void *d, struct hyprland_toplevel_export_frame_v1 *f, uint32_t a, uint32_t b, uint32_t c) {
    (void)d; (void)f; (void)a; (void)b; (void)c;
    fr.ready = 1;
}
static void f_failed(void *d, struct hyprland_toplevel_export_frame_v1 *f) {
    (void)d; (void)f;
    fr.failed = 1;
}
static void f_dmabuf(void *d, struct hyprland_toplevel_export_frame_v1 *f, uint32_t fmt, uint32_t w, uint32_t h) {
    (void)d; (void)f; (void)fmt; (void)w; (void)h;
}
static void f_buffer_done(void *d, struct hyprland_toplevel_export_frame_v1 *f) {
    (void)d; (void)f;
    fr.buffer_done = 1;
}
static const struct hyprland_toplevel_export_frame_v1_listener frame_listener = {
    f_buffer, f_damage, f_flags, f_ready, f_failed, f_dmabuf, f_buffer_done};

/* 제한 시간 안에 조건이 될 때까지 이벤트 처리 */
static int wait_for(struct wl_display *dpy, int *flag, int ms) {
    struct pollfd p = {.fd = wl_display_get_fd(dpy), .events = POLLIN};
    while (!*flag && !fr.failed) {
        while (wl_display_prepare_read(dpy) != 0)
            wl_display_dispatch_pending(dpy);
        wl_display_flush(dpy);
        int n = poll(&p, 1, ms);
        if (n <= 0) {
            wl_display_cancel_read(dpy);
            return -1;
        }
        if (wl_display_read_events(dpy) < 0)
            return -1;
        wl_display_dispatch_pending(dpy);
    }
    return fr.failed ? -1 : 0;
}

/* ── 표준: ext-foreign-toplevel-list → ext-image-copy-capture ─────────── */

static const char *want_ident;
static struct ext_foreign_toplevel_handle_v1 *want_handle;

static void h_closed(void *d, struct ext_foreign_toplevel_handle_v1 *h) { (void)d; (void)h; }
static void h_done(void *d, struct ext_foreign_toplevel_handle_v1 *h) { (void)d; (void)h; }
static void h_title(void *d, struct ext_foreign_toplevel_handle_v1 *h, const char *t) { (void)d; (void)h; (void)t; }
static void h_app_id(void *d, struct ext_foreign_toplevel_handle_v1 *h, const char *a) { (void)d; (void)h; (void)a; }
static void h_identifier(void *d, struct ext_foreign_toplevel_handle_v1 *h, const char *ident) {
    (void)d;
    if (!want_handle && strcmp(ident, want_ident) == 0)
        want_handle = h;
}
static const struct ext_foreign_toplevel_handle_v1_listener handle_listener = {
    .closed = h_closed, .done = h_done, .title = h_title, .app_id = h_app_id, .identifier = h_identifier};

static void l_toplevel(void *d, struct ext_foreign_toplevel_list_v1 *l, struct ext_foreign_toplevel_handle_v1 *h) {
    (void)d; (void)l;
    ext_foreign_toplevel_handle_v1_add_listener(h, &handle_listener, NULL);
}
static void l_finished(void *d, struct ext_foreign_toplevel_list_v1 *l) { (void)d; (void)l; }
static const struct ext_foreign_toplevel_list_v1_listener list_listener = {
    .toplevel = l_toplevel, .finished = l_finished};

static void s_buffer_size(void *d, struct ext_image_copy_capture_session_v1 *s, uint32_t w, uint32_t h) {
    (void)d; (void)s;
    fr.width = w; fr.height = h;
}
static void s_shm_format(void *d, struct ext_image_copy_capture_session_v1 *s, uint32_t format) {
    (void)d; (void)s;
    if (!(fr.have_buffer && shm_ok(fr.format)) && shm_ok(format)) {
        fr.format = format;
        fr.have_buffer = 1;
    }
}
static void s_dmabuf_device(void *d, struct ext_image_copy_capture_session_v1 *s, struct wl_array *dev) {
    (void)d; (void)s; (void)dev;
}
static void s_dmabuf_format(void *d, struct ext_image_copy_capture_session_v1 *s, uint32_t f, struct wl_array *m) {
    (void)d; (void)s; (void)f; (void)m;
}
/* 첫 done 은 크기 0×0·형식 없이 올 수 있다 — wlroots 의 창(장면 노드) 캡처 원본은 한 번 그려 본 뒤에야
 * 크기를 알고 constraints 를 다시 보낸다. 그때까지 기다린다 (P5405 에서 미리보기가 늘 아이콘이던 까닭, 2026-12-12) */
static void s_done(void *d, struct ext_image_copy_capture_session_v1 *s) {
    (void)d; (void)s;
    if (fr.width && fr.height && fr.have_buffer)
        fr.buffer_done = 1;
}
static void s_stopped(void *d, struct ext_image_copy_capture_session_v1 *s) { (void)d; (void)s; fr.failed = 1; }
static const struct ext_image_copy_capture_session_v1_listener session_listener = {
    .buffer_size = s_buffer_size, .shm_format = s_shm_format, .dmabuf_device = s_dmabuf_device,
    .dmabuf_format = s_dmabuf_format, .done = s_done, .stopped = s_stopped};

static void x_transform(void *d, struct ext_image_copy_capture_frame_v1 *f, uint32_t t) {
    (void)d; (void)f;
    if (t == WL_OUTPUT_TRANSFORM_FLIPPED_180)
        fr.flags = 1;                           /* 위아래 뒤집힘 — 아래 flip 과 같은 뜻 */
}
static void x_damage(void *d, struct ext_image_copy_capture_frame_v1 *f, int32_t x, int32_t y, int32_t w, int32_t h) {
    (void)d; (void)f; (void)x; (void)y; (void)w; (void)h;
}
static void x_presentation_time(void *d, struct ext_image_copy_capture_frame_v1 *f, uint32_t a, uint32_t b,
                                uint32_t c) { (void)d; (void)f; (void)a; (void)b; (void)c; }
static void x_ready(void *d, struct ext_image_copy_capture_frame_v1 *f) { (void)d; (void)f; fr.ready = 1; }
static void x_failed(void *d, struct ext_image_copy_capture_frame_v1 *f, uint32_t reason) {
    (void)d; (void)f; (void)reason;
    fr.failed = 1;
}
static const struct ext_image_copy_capture_frame_v1_listener xframe_listener = {
    .transform = x_transform, .damage = x_damage, .presentation_time = x_presentation_time,
    .ready = x_ready, .failed = x_failed};

static int emit(const uint8_t *px, int maxw, int maxh, int flip);

static int capture_ext(struct wl_display *dpy, const char *ident, int maxw, int maxh) {
    if (!shm || !tl_list || !src_mgr || !copy_mgr)
        return 1;
    want_ident = ident;
    ext_foreign_toplevel_list_v1_add_listener(tl_list, &list_listener, NULL);
    wl_display_roundtrip(dpy);                   /* 창 목록 */
    wl_display_roundtrip(dpy);                   /* 창마다 identifier */
    if (!want_handle)
        return 1;
    struct ext_image_capture_source_v1 *src =
        ext_foreign_toplevel_image_capture_source_manager_v1_create_source(src_mgr, want_handle);
    struct ext_image_copy_capture_session_v1 *session =
        ext_image_copy_capture_manager_v1_create_session(copy_mgr, src, 0);
    ext_image_copy_capture_session_v1_add_listener(session, &session_listener, NULL);
    if (wait_for(dpy, &fr.buffer_done, 2000) < 0 || !fr.have_buffer || !fr.width || !fr.height)
        return 1;
    int bpp = 4, ri = 0, gi = 1, bi = 2, ai = -1;
    fmt_info(fr.format, &bpp, &ri, &gi, &bi, &ai);
    fr.stride = fr.width * (uint32_t)bpp;      /* 픽셀 크기로 나누어떨어져야 한다 (3바이트에 4바이트 맞춤 X) */
    size_t size = (size_t)fr.stride * fr.height;
    int    fd   = memfd_create("sekai-winshot", MFD_CLOEXEC);
    if (fd < 0 || ftruncate(fd, (off_t)size) < 0)
        return 1;
    uint8_t *px = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (px == MAP_FAILED)
        return 1;
    struct wl_shm_pool *pool = wl_shm_create_pool(shm, fd, (int32_t)size);
    struct wl_buffer   *buf  = wl_shm_pool_create_buffer(pool, 0, (int32_t)fr.width, (int32_t)fr.height,
                                                         (int32_t)fr.stride, fr.format);
    struct ext_image_copy_capture_frame_v1 *frame = ext_image_copy_capture_session_v1_create_frame(session);
    ext_image_copy_capture_frame_v1_add_listener(frame, &xframe_listener, NULL);
    ext_image_copy_capture_frame_v1_attach_buffer(frame, buf);
    ext_image_copy_capture_frame_v1_damage_buffer(frame, 0, 0, (int32_t)fr.width, (int32_t)fr.height);
    ext_image_copy_capture_frame_v1_capture(frame);
    if (wait_for(dpy, &fr.ready, 2000) < 0)
        return 1;
    return emit(px, maxw, maxh, fr.flags & 1);
}

int main(int argc, char **argv) {
    if (argc != 4) {
        fprintf(stderr, "사용법: %s <창 주소> <최대 너비> <최대 높이>\n", argv[0]);
        return 2;
    }
    const char *ident = strncmp(argv[1], "ext:", 4) == 0 ? argv[1] + 4 : NULL;
    uint64_t addr = ident ? 0 : strtoull(argv[1], NULL, 16);
    int      maxw = atoi(argv[2]), maxh = atoi(argv[3]);
    if ((!addr && !(ident && *ident)) || maxw <= 0 || maxh <= 0)
        return 2;

    struct wl_display *dpy = wl_display_connect(NULL);
    if (!dpy)
        return 1;
    struct wl_registry *reg = wl_display_get_registry(dpy);
    wl_registry_add_listener(reg, &reg_listener, NULL);
    wl_display_roundtrip(dpy);
    if (ident)
        return capture_ext(dpy, ident, maxw, maxh);
    if (!shm || !mgr)
        return 1;

    struct hyprland_toplevel_export_frame_v1 *frame =
        hyprland_toplevel_export_manager_v1_capture_toplevel(mgr, 0, (uint32_t)(addr & 0xFFFFFFFF));
    hyprland_toplevel_export_frame_v1_add_listener(frame, &frame_listener, NULL);
    if (wait_for(dpy, &fr.buffer_done, 2000) < 0 || !fr.have_buffer || !shm_ok(fr.format))
        return 1;

    size_t size = (size_t)fr.stride * fr.height;
    int    fd   = memfd_create("sekai-winshot", MFD_CLOEXEC);
    if (fd < 0 || ftruncate(fd, (off_t)size) < 0)
        return 1;
    uint8_t *px = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (px == MAP_FAILED)
        return 1;
    struct wl_shm_pool *pool = wl_shm_create_pool(shm, fd, (int32_t)size);
    struct wl_buffer   *buf  = wl_shm_pool_create_buffer(pool, 0, (int32_t)fr.width, (int32_t)fr.height,
                                                         (int32_t)fr.stride, fr.format);
    hyprland_toplevel_export_frame_v1_copy(frame, buf, 1);
    if (wait_for(dpy, &fr.ready, 2000) < 0)
        return 1;
    return emit(px, maxw, maxh, fr.flags & HYPRLAND_TOPLEVEL_EXPORT_FRAME_V1_FLAGS_Y_INVERT);
}

/* 비율을 지키며 줄여(칸 평균) 표준 출력으로 — fr 의 형식·크기를 쓴다 */
static int emit(const uint8_t *px, int maxw, int maxh, int flip) {
    /* 비율을 지키며 줄인다 (칸 평균) */
    double s = (double)maxw / fr.width;
    if ((double)maxh / fr.height < s)
        s = (double)maxh / fr.height;
    if (s > 1)
        s = 1;
    int ow = (int)(fr.width * s + 0.5), oh = (int)(fr.height * s + 0.5);
    if (ow < 1) ow = 1;
    if (oh < 1) oh = 1;
    int bpp = 4, ri = 0, gi = 1, bi = 2, ai = -1;
    if (!fmt_info(fr.format, &bpp, &ri, &gi, &bi, &ai))
        return 1;

    uint8_t *out = malloc((size_t)ow * oh * 4);
    if (!out)
        return 1;
    for (int oy = 0; oy < oh; oy++) {
        uint32_t y0 = (uint32_t)((double)oy * fr.height / oh), y1 = (uint32_t)((double)(oy + 1) * fr.height / oh);
        if (y1 <= y0) y1 = y0 + 1;
        for (int ox = 0; ox < ow; ox++) {
            uint32_t x0 = (uint32_t)((double)ox * fr.width / ow), x1 = (uint32_t)((double)(ox + 1) * fr.width / ow);
            if (x1 <= x0) x1 = x0 + 1;
            uint64_t acc[4] = {0}, n = 0;
            for (uint32_t y = y0; y < y1 && y < fr.height; y++) {
                const uint8_t *row = px + (size_t)(flip ? fr.height - 1 - y : y) * fr.stride;
                for (uint32_t x = x0; x < x1 && x < fr.width; x++) {
                    const uint8_t *p = row + (size_t)x * bpp;
                    acc[0] += p[ri];
                    acc[1] += p[gi];
                    acc[2] += p[bi];
                    acc[3] += ai >= 0 ? p[ai] : 255;
                    n++;
                }
            }
            uint8_t *o = out + ((size_t)oy * ow + ox) * 4;
            for (int k = 0; k < 4; k++)
                o[k] = n ? (uint8_t)(acc[k] / n) : 0;
        }
    }

    printf("SWS1 %d %d\n", ow, oh);
    fflush(stdout);
    size_t left = (size_t)ow * oh * 4;
    const uint8_t *w = out;
    while (left) {
        ssize_t k = write(STDOUT_FILENO, w, left);
        if (k < 0) {
            if (errno == EINTR)
                continue;
            return 1;
        }
        w += k; left -= (size_t)k;
    }
    return 0;
}
