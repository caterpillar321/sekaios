/* SekaiOS — GTK3 파일 고르기 창 손보기 (GTK_MODULES 로 모든 GTK3 앱에 붙는다)
 *
 * GTK3 의 저장 창은 [저장] 을 누를 때 "마지막으로 초점이 있던 곳" 을 본다. 파일 목록에서 폴더를 한 번 누른 뒤면
 * 저장하지 않고 그 폴더로 들어가는데, 목록의 빈 곳을 눌러도 고름이 풀리지 않아 왼쪽 목록을 눌러야 빠져나왔다
 * (2026-12-16, 브라우저 저장 창). 그래서 목록의 빈 곳을 누르면 고름을 풀고 초점을 이름 칸으로 옮긴다 —
 * 그 뒤의 [저장] 은 이름 칸의 이름으로 저장한다. GTK3 자체는 고치지 않는다 (데비안 업데이트와 부딪히지 않게).
 *
 * 붙는 곳: 창이 화면에 나타날 때(map) GtkFileChooserWidget 이면 그 안의 파일 목록(GtkTreeView)에 누름 처리기를 단다.
 */
#include <gtk/gtk.h>
#include <stdlib.h>
#include <string.h>

/* SEKAI_FC_DEBUG=1 이면 무엇에 붙었는지 · 누름을 어떻게 처리했는지 stderr 로 */
#define DBG(...) do { if (getenv("SEKAI_FC_DEBUG")) g_printerr("sekai-filechooser: " __VA_ARGS__); } while (0)

static GtkWidget *find_widget(GtkWidget *w, GType type, const char *type_name);

struct find_ctx {
    GType type;
    const char *type_name;
    GtkWidget *found;
};

static void find_cb(GtkWidget *child, gpointer data)
{
    struct find_ctx *c = data;
    if (c->found)
        return;
    c->found = find_widget(child, c->type, c->type_name);
}

/* 안쪽 자식(템플릿 자식)까지 — gtk_container_forall 은 내부 자식도 돈다 */
static GtkWidget *find_widget(GtkWidget *w, GType type, const char *type_name)
{
    if (type && G_TYPE_CHECK_INSTANCE_TYPE(w, type))
        return w;
    if (type_name && strcmp(G_OBJECT_TYPE_NAME(w), type_name) == 0)
        return w;
    if (!GTK_IS_CONTAINER(w))
        return NULL;
    struct find_ctx c = { type, type_name, NULL };
    gtk_container_forall(GTK_CONTAINER(w), find_cb, &c);
    return c.found;
}

static gboolean on_list_press(GtkWidget *w, GdkEventButton *ev, gpointer chooser)
{
    GtkTreeView *tv = GTK_TREE_VIEW(w);
    DBG("press type=%d button=%u bin=%d x=%.0f y=%.0f\n", ev->type, ev->button,
        ev->window == gtk_tree_view_get_bin_window(tv), ev->x, ev->y);
    if (ev->type != GDK_BUTTON_PRESS || ev->button != 1)
        return FALSE;
    if (ev->window != gtk_tree_view_get_bin_window(tv))
        return FALSE;                                   /* 열 머리(이름 · 크기 …) 누름은 그대로 */
    if (gtk_tree_view_get_path_at_pos(tv, (gint)ev->x, (gint)ev->y, NULL, NULL, NULL, NULL))
        return FALSE;                                   /* 항목 위 — GTK 그대로 */
    gtk_tree_selection_unselect_all(gtk_tree_view_get_selection(tv));
    /* 저장 창이면 이름 칸이 보인다 — 거기로 초점 (열기 창엔 이름 칸이 숨어 있다) */
    GtkWidget *entry = find_widget(GTK_WIDGET(chooser), 0, "GtkFileChooserEntry");
    if (entry && gtk_widget_get_mapped(entry))
        gtk_widget_grab_focus(entry);
    return TRUE;
}

static gboolean map_hook(GSignalInvocationHint *ih, guint n, const GValue *params, gpointer data)
{
    (void)ih; (void)data;
    if (n < 1)
        return TRUE;
    GObject *obj = g_value_get_object(&params[0]);
    if (obj && GTK_IS_FILE_CHOOSER_WIDGET(obj))
        DBG("map %s\n", G_OBJECT_TYPE_NAME(obj));
    if (!obj || !GTK_IS_FILE_CHOOSER_WIDGET(obj) || g_object_get_data(obj, "sekai-filechooser"))
        return TRUE;
    GtkWidget *tv = find_widget(GTK_WIDGET(obj), GTK_TYPE_TREE_VIEW, NULL);
    if (!tv)
        return TRUE;
    g_object_set_data(obj, "sekai-filechooser", GINT_TO_POINTER(1));
    DBG("attached to %s (%s) in %s\n", G_OBJECT_TYPE_NAME(tv), gtk_buildable_get_name(GTK_BUILDABLE(tv)) ?: "-",
        G_OBJECT_TYPE_NAME(obj));
    g_signal_connect(tv, "button-press-event", G_CALLBACK(on_list_press), obj);
    return TRUE;                                        /* 훅은 계속 둔다 (다음 창도) */
}

G_MODULE_EXPORT void gtk_module_init(gint *argc, gchar ***argv)
{
    (void)argc; (void)argv;
    /* 모듈은 gtk_init 도중에 불려 GtkWidget 클래스가 아직 없다 — 먼저 만들지 않으면 "map" 신호를 못 찾는다
     * (g_signal_add_emission_hook: assertion 'signal_id > 0' failed) */
    g_type_class_ref(GTK_TYPE_WIDGET);
    g_signal_add_emission_hook(g_signal_lookup("map", GTK_TYPE_WIDGET), 0, map_hook, NULL, NULL);
}
