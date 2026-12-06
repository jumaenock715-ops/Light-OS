#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <poll.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <wayland-client.h>
#include "wlr-foreign-toplevel-management-unstable-v1-client-protocol.h"

#define MAX_WINDOWS 256
#define ACTIVE_STATE 2u

struct window_entry {
    struct zwlr_foreign_toplevel_handle_v1 *handle;
    uint64_t id;
    char app_id[512];
    char title[1024];
    bool active;
    bool used;
};
struct client_state {
    struct wl_display *display;
    struct zwlr_foreign_toplevel_manager_v1 *manager;
    struct wl_seat *seat;
    struct window_entry windows[MAX_WINDOWS];
    uint64_t next_id;
    bool running;
};

static void json_string(const char *value) {
    putchar('"');
    for (const unsigned char *p = (const unsigned char *)(value ? value : ""); *p; ++p) {
        switch (*p) {
        case '"': fputs("\\\"", stdout); break;
        case '\\': fputs("\\\\", stdout); break;
        case '\b': fputs("\\b", stdout); break;
        case '\f': fputs("\\f", stdout); break;
        case '\n': fputs("\\n", stdout); break;
        case '\r': fputs("\\r", stdout); break;
        case '\t': fputs("\\t", stdout); break;
        default: if (*p < 0x20) printf("\\u%04x", *p); else putchar(*p);
        }
    }
    putchar('"');
}
static void emit_window(const struct window_entry *w) {
    printf("{\"event\":\"window\",\"id\":\"%llu\",\"app_id\":",
           (unsigned long long)w->id);
    json_string(w->app_id);
    fputs(",\"title\":", stdout);
    json_string(w->title);
    printf(",\"active\":%s}\n", w->active ? "true" : "false");
    fflush(stdout);
}
static void window_title(void *data, struct zwlr_foreign_toplevel_handle_v1 *handle,
                         const char *title) {
    struct window_entry *w = data; (void)handle;
    snprintf(w->title, sizeof(w->title), "%s", title ? title : "");
}
static void window_app_id(void *data, struct zwlr_foreign_toplevel_handle_v1 *handle,
                          const char *app_id) {
    struct window_entry *w = data; (void)handle;
    snprintf(w->app_id, sizeof(w->app_id), "%s", app_id ? app_id : "");
}
static void window_output_enter(void *data, struct zwlr_foreign_toplevel_handle_v1 *handle,
                                struct wl_output *output) {
    (void)data; (void)handle; (void)output;
}
static void window_output_leave(void *data, struct zwlr_foreign_toplevel_handle_v1 *handle,
                                struct wl_output *output) {
    (void)data; (void)handle; (void)output;
}
static void window_state(void *data, struct zwlr_foreign_toplevel_handle_v1 *handle,
                         struct wl_array *states) {
    struct window_entry *w = data; (void)handle;
    w->active = false;
    uint32_t *state;
    wl_array_for_each(state, states) if (*state == ACTIVE_STATE) w->active = true;
}
static void window_done(void *data, struct zwlr_foreign_toplevel_handle_v1 *handle) {
    struct window_entry *w = data; (void)handle;
    emit_window(w);
}
static void window_closed(void *data, struct zwlr_foreign_toplevel_handle_v1 *handle) {
    struct window_entry *w = data; (void)handle;
    printf("{\"event\":\"closed\",\"id\":\"%llu\"}\n", (unsigned long long)w->id);
    fflush(stdout);
    w->used = false;
    w->handle = NULL;
    zwlr_foreign_toplevel_handle_v1_destroy(handle);
}
static void window_parent(void *data, struct zwlr_foreign_toplevel_handle_v1 *handle,
                          struct zwlr_foreign_toplevel_handle_v1 *parent) {
    (void)data; (void)handle; (void)parent;
}
static const struct zwlr_foreign_toplevel_handle_v1_listener window_listener = {
    .title = window_title, .app_id = window_app_id,
    .output_enter = window_output_enter, .output_leave = window_output_leave,
    .state = window_state, .done = window_done, .closed = window_closed,
    .parent = window_parent,
};
static void manager_toplevel(void *data, struct zwlr_foreign_toplevel_manager_v1 *manager,
                             struct zwlr_foreign_toplevel_handle_v1 *handle) {
    struct client_state *s = data; (void)manager;
    struct window_entry *w = NULL;
    for (size_t i = 0; i < MAX_WINDOWS; ++i)
        if (!s->windows[i].used) { w = &s->windows[i]; break; }
    if (!w) { zwlr_foreign_toplevel_handle_v1_destroy(handle); return; }
    memset(w, 0, sizeof(*w));
    w->used = true; w->handle = handle; w->id = ++s->next_id;
    if (zwlr_foreign_toplevel_handle_v1_add_listener(handle, &window_listener, w) < 0) {
        w->used = false; w->handle = NULL;
        zwlr_foreign_toplevel_handle_v1_destroy(handle);
    }
}
static void manager_finished(void *data, struct zwlr_foreign_toplevel_manager_v1 *manager) {
    struct client_state *s = data; (void)manager;
    s->manager = NULL; s->running = false;
    zwlr_foreign_toplevel_manager_v1_destroy(manager);
}
static const struct zwlr_foreign_toplevel_manager_v1_listener manager_listener = {
    .toplevel = manager_toplevel, .finished = manager_finished,
};
static void registry_global(void *data, struct wl_registry *registry, uint32_t name,
                            const char *interface, uint32_t version) {
    struct client_state *s = data;
    if (strcmp(interface, wl_seat_interface.name) == 0 && !s->seat) {
        uint32_t v = version < 5 ? version : 5;
        s->seat = wl_registry_bind(registry, name, &wl_seat_interface, v);
    } else if (strcmp(interface, zwlr_foreign_toplevel_manager_v1_interface.name) == 0 && !s->manager) {
        uint32_t v = version < 3 ? version : 3;
        s->manager = wl_registry_bind(registry, name,
            &zwlr_foreign_toplevel_manager_v1_interface, v);
        if (s->manager)
            zwlr_foreign_toplevel_manager_v1_add_listener(s->manager, &manager_listener, s);
    }
}
static void registry_remove(void *data, struct wl_registry *registry, uint32_t name) {
    (void)data; (void)registry; (void)name;
}
static const struct wl_registry_listener registry_listener = {
    .global = registry_global, .global_remove = registry_remove,
};
static void handle_command(struct client_state *s, const char *line) {
    unsigned long long requested = 0;
    if (sscanf(line, "focus %llu", &requested) != 1 || !s->seat) return;
    for (size_t i = 0; i < MAX_WINDOWS; ++i) {
        struct window_entry *w = &s->windows[i];
        if (w->used && w->id == (uint64_t)requested && w->handle) {
            zwlr_foreign_toplevel_handle_v1_activate(w->handle, s->seat);
            wl_display_flush(s->display);
            return;
        }
    }
    printf("{\"event\":\"focus_error\",\"id\":\"%llu\"}\n", requested);
    fflush(stdout);
}
int main(void) {
    struct client_state s = {0}; s.running = true;
    s.display = wl_display_connect(NULL);
    if (!s.display) { fputs("Wayland connection unavailable\n", stderr); return 2; }
    struct wl_registry *registry = wl_display_get_registry(s.display);
    if (!registry || wl_registry_add_listener(registry, &registry_listener, &s) < 0 ||
        wl_display_roundtrip(s.display) < 0 || !s.manager) {
        fputs("foreign-toplevel protocol unavailable\n", stderr);
        if (registry) wl_registry_destroy(registry);
        wl_display_disconnect(s.display); return 3;
    }
    if (wl_display_roundtrip(s.display) < 0 || wl_display_roundtrip(s.display) < 0) {
        wl_registry_destroy(registry); wl_display_disconnect(s.display); return 3;
    }
    char input[256];
    while (s.running) {
        wl_display_dispatch_pending(s.display);
        wl_display_flush(s.display);
        struct pollfd fds[2] = {
            {.fd = wl_display_get_fd(s.display), .events = POLLIN},
            {.fd = STDIN_FILENO, .events = POLLIN},
        };
        int result = poll(fds, 2, -1);
        if (result < 0) { if (errno == EINTR) continue; break; }
        if (fds[0].revents & (POLLERR | POLLHUP | POLLNVAL)) break;
        if (fds[0].revents & POLLIN) if (wl_display_dispatch(s.display) < 0) break;
        if (fds[1].revents & POLLIN) {
            if (!fgets(input, sizeof(input), stdin)) break;
            handle_command(&s, input);
        }
        if (fds[1].revents & (POLLHUP | POLLERR)) break;
    }
    for (size_t i = 0; i < MAX_WINDOWS; ++i)
        if (s.windows[i].used && s.windows[i].handle)
            zwlr_foreign_toplevel_handle_v1_destroy(s.windows[i].handle);
    if (s.manager) {
        zwlr_foreign_toplevel_manager_v1_stop(s.manager);
        zwlr_foreign_toplevel_manager_v1_destroy(s.manager);
    }
    if (s.seat) wl_seat_destroy(s.seat);
    wl_registry_destroy(registry);
    wl_display_flush(s.display); wl_display_disconnect(s.display);
    return 0;
}
