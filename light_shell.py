#!/usr/bin/python3
"""Light OS panel, application launcher and host Quick Settings."""
from __future__ import annotations
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from ctypes import CDLL

CDLL("libgtk4-layer-shell.so.0")
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk
from gi.repository import Gtk4LayerShell as LayerShell

from light_android import AndroidSessionManager, WaydroidAdapter
from light_settings import SessionSettings
from light_theme import ACCENT_PRESETS, build_css

ANDROID_ICON = Gio.ThemedIcon.new_from_names(
    ["phone-symbolic", "application-x-executable-symbolic", "application-x-executable"])


WORKSPACE_NAME_SLOTS = {
    "lightos-workspace-1": 1,
    "lightos-workspace-2": 2,
    "lightos-workspace-3": 3,
    "lightos-workspace-4": 4,
}


def command_exists(name: str) -> bool:
    return shutil.which(name) is not None


def run_command(argv: list[str], callback, timeout: float = 4) -> None:
    """Run a host command without blocking GTK's main loop."""
    try:
        process = subprocess.Popen(argv, text=True, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, start_new_session=True)
    except OSError as exc:
        callback(False, str(exc))
        return
    deadline = GLib.get_monotonic_time() + int(timeout * 1_000_000)

    def poll_process() -> bool:
        if process.poll() is None and GLib.get_monotonic_time() >= deadline:
            process.kill()
        if process.poll() is None:
            return GLib.SOURCE_CONTINUE
        stdout, stderr = process.communicate()
        if process.returncode == 0:
            callback(True, stdout.strip())
        else:
            callback(False, (stderr or stdout).strip() or
                     f"Command exited with status {process.returncode}")
        return GLib.SOURCE_REMOVE

    GLib.timeout_add(50, poll_process)


class LightShell(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(application_id="org.lightos.LightShell", flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.panel = self.launcher = self.quick = self.app_list = self.search = None
        self.launch_status = self.wifi_button = self.clock_label = None
        self.window_box = self.workspace_box = None
        self.workspace_buttons: dict[int, Gtk.Button] = {}
        self.panel_records: dict[str, dict] = {}
        self.monitor_model = None
        self.window_signature: tuple = ()
        self.window_widgets: dict[str, list[tuple]] = {}
        self.settings = SessionSettings()
        self.css_provider: Gtk.CssProvider | None = None
        self.android_adapter = WaydroidAdapter(dispatch=lambda fn: GLib.idle_add(fn))
        self.android = AndroidSessionManager(self.android_adapter)
        self.android_adapter.subscribe(self._on_android_adapter_event)
        self.android.subscribe(self._on_android_session_change)
        self.settings.subscribe(self._on_setting_changed)
        self.windows: dict[str, dict] = {}
        self.window_tracker = None
        self.window_tracker_watch = None
        self.window_tracker_buffer = ""
        self.window_tracker_retry_source = None
        self.window_tracker_retry_attempt = 0
        self.workspace_refresh_pending = False
        self.wifi_refresh_pending = False
        self.apps: list[Gio.AppInfo] = []
        self.recent_ids: list[str] = []
        self.view_mode = "apps"
        self.state_dir = os.path.join(os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state")), "light-os")
        self.recent_path = os.path.join(self.state_dir, "recent-apps.json")
        self.workspace_identity_path = os.path.join(self.state_dir, "workspace-identities.json")
        self.workspace_slots: dict[str, int] = {}
        self.workspace_group_outputs: dict[int, tuple[str, ...]] = {}
        self._load_workspace_identities()

    def do_activate(self) -> None:
        if self.panel_records:
            for record in self.panel_records.values():
                record["panel"].present()
            return
        if not LayerShell.is_supported():
            print("Light Shell requires Wayland wlr-layer-shell support.", file=sys.stderr)
            self.quit()
            return
        self._install_css()
        display = Gdk.Display.get_default()
        self.monitor_model = display.get_monitors() if display is not None else None
        monitors = []
        if self.monitor_model is not None:
            monitors = [self.monitor_model.get_item(i) for i in range(self.monitor_model.get_n_items())]
        if not monitors:
            monitors = [None]
        self._build_panel(monitors[0])
        for monitor in monitors[1:]:
            self._build_additional_panel(monitor)
        self._build_launcher()
        self._build_quick_settings()
        for record in self.panel_records.values():
            record["panel"].present()
        if self.monitor_model is not None:
            self.monitor_model.connect("items-changed", self._monitors_changed)
        self._update_clock()
        GLib.timeout_add_seconds(15, self._update_clock)
        self._refresh_wifi()
        GLib.timeout_add_seconds(10, self._refresh_wifi)
        self._start_window_tracker()
        self._refresh_android()
        GLib.timeout_add_seconds(30, self._refresh_android)
        self._refresh_workspaces()
        GLib.timeout_add_seconds(2, self._refresh_workspaces)
        # CI uses the same production widgets and app discovery, but opens the
        # launcher automatically so its contents can be verified in a screenshot.
        if os.environ.get("LIGHT_OS_TEST_MODE") == "1":
            GLib.timeout_add(1800, self._open_launcher_for_test)

    def _open_launcher_for_test(self) -> bool:
        if self.launcher is not None:
            self.launcher.popup()
        marker = os.environ.get("LIGHT_OS_TEST_MARKER")
        if marker:
            try:
                with open(marker, "w", encoding="utf-8") as result:
                    result.write("panel=constructed\nlauncher=constructed\n")
            except OSError as exc:
                print(f"Could not write graphical test marker: {exc}", file=sys.stderr)
        return GLib.SOURCE_REMOVE

    def _install_css(self) -> None:
        self.css_provider = Gtk.CssProvider()
        self._apply_theme()
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display, self.css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def _apply_theme(self) -> None:
        if self.css_provider is not None:
            css = build_css(self.settings.dark_mode, self.settings.accent_color)
            self.css_provider.load_from_data(css.encode("utf-8"))

    def _on_setting_changed(self, key: str, _value) -> None:
        if key in ("darkMode", "accentColor"):
            self._apply_theme()
            self._refresh_theme_controls()

    def _layer_window(self, window: Gtk.Window, namespace: str) -> None:
        LayerShell.init_for_window(window)
        LayerShell.set_namespace(window, namespace)
        LayerShell.set_layer(window, LayerShell.Layer.TOP)
        LayerShell.set_keyboard_mode(window, LayerShell.KeyboardMode.ON_DEMAND)

    def _build_panel(self, monitor=None) -> None:
        self.panel = Gtk.ApplicationWindow(application=self)
        self.panel.set_title("Light Shell")
        self.panel.set_default_size(900, 68)
        self.panel.add_css_class("light-panel")
        self._layer_window(self.panel, "light-shell-panel")
        if monitor is not None:
            LayerShell.set_monitor(self.panel, monitor)
        for edge in (LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT, LayerShell.Edge.BOTTOM):
            LayerShell.set_anchor(self.panel, edge, True)
        LayerShell.set_exclusive_zone(self.panel, 72)
        surface = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        surface.add_css_class("panel-surface")
        surface.set_margin_start(12)
        surface.set_margin_end(12)
        surface.set_margin_bottom(8)
        self.panel.set_child(surface)
        brand = Gtk.Button(label="◈")
        brand.add_css_class("panel-button")
        brand.set_tooltip_text("Light OS")
        brand.connect("clicked", lambda *_: self._toggle_record_popover(record, "launcher"))
        surface.append(brand)
        left_spacer = Gtk.Box()
        left_spacer.set_hexpand(True)
        surface.append(left_spacer)
        launcher_button = Gtk.Button(label="●  Apps")
        launcher_button.add_css_class("panel-button")
        launcher_button.set_tooltip_text("Open application launcher")
        launcher_button.connect("clicked", lambda *_: self._toggle_record_popover(record, "launcher"))
        surface.append(launcher_button)
        self.window_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.window_box.set_hexpand(False)
        window_scroll = Gtk.ScrolledWindow()
        window_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        window_scroll.set_min_content_width(180)
        window_scroll.set_max_content_width(440)
        window_scroll.set_propagate_natural_width(False)
        window_scroll.set_child(self.window_box)
        surface.append(window_scroll)
        terminal_button = Gtk.Button(label="Terminal")
        terminal_button.add_css_class("panel-button")
        terminal_button.connect("clicked", self._launch_terminal)
        surface.append(terminal_button)
        self.workspace_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        self.workspace_box.add_css_class("workspace-controls")
        for number in range(1, 5):
            workspace_button = Gtk.Button(label=str(number))
            workspace_button.add_css_class("panel-button")
            workspace_button.set_tooltip_text(f"Switch to workspace {number}")
            workspace_button.connect("clicked", self._switch_workspace, number)
            self.workspace_buttons[number] = workspace_button
            self.workspace_box.append(workspace_button)
        surface.append(self.workspace_box)
        right_spacer = Gtk.Box()
        right_spacer.set_hexpand(True)
        surface.append(right_spacer)
        self.clock_label = Gtk.Label(label="")
        self.clock_label.add_css_class("muted-label")
        surface.append(self.clock_label)
        quick_button = Gtk.Button(label="☷")
        quick_button.add_css_class("panel-button")
        quick_button.set_tooltip_text("Quick Settings")
        quick_button.connect("clicked", lambda *_: self._toggle_record_popover(record, "quick"))
        surface.append(quick_button)
        connector = monitor.get_connector() if monitor is not None else "default"
        record = {
            "panel": self.panel, "monitor": monitor, "connector": connector,
            "workspace_buttons": self.workspace_buttons, "clock": self.clock_label,
            "window_box": self.window_box, "launcher_anchor": launcher_button,
            "quick_anchor": quick_button,
        }
        self.panel_records[connector] = record

    def _build_additional_panel(self, monitor) -> None:
        connector = monitor.get_connector() or f"monitor-{len(self.panel_records) + 1}"
        if connector in self.panel_records:
            return
        panel = Gtk.ApplicationWindow(application=self)
        panel.set_title(f"Light Shell — {connector}")
        panel.set_default_size(900, 68)
        panel.add_css_class("light-panel")
        self._layer_window(panel, "light-shell-panel")
        LayerShell.set_monitor(panel, monitor)
        for edge in (LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT, LayerShell.Edge.BOTTOM):
            LayerShell.set_anchor(panel, edge, True)
        LayerShell.set_exclusive_zone(panel, 72)
        surface = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        surface.add_css_class("panel-surface")
        surface.set_margin_start(12)
        surface.set_margin_end(12)
        surface.set_margin_bottom(8)
        panel.set_child(surface)
        record = {"connector": connector}

        brand = Gtk.Button(label="◈")
        brand.add_css_class("panel-button")
        brand.set_tooltip_text(f"Light OS · {connector}")
        brand.connect("clicked", lambda *_: self._toggle_record_popover(record, "launcher"))
        surface.append(brand)
        left_spacer = Gtk.Box()
        left_spacer.set_hexpand(True)
        surface.append(left_spacer)
        launcher_button = Gtk.Button(label="●  Apps")
        launcher_button.add_css_class("panel-button")
        launcher_button.set_tooltip_text("Open application launcher")
        launcher_button.connect("clicked", lambda *_: self._toggle_record_popover(record, "launcher"))
        surface.append(launcher_button)

        window_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        window_scroll = Gtk.ScrolledWindow()
        window_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        window_scroll.set_min_content_width(180)
        window_scroll.set_max_content_width(440)
        window_scroll.set_propagate_natural_width(False)
        window_scroll.set_child(window_box)
        surface.append(window_scroll)
        terminal_button = Gtk.Button(label="Terminal")
        terminal_button.add_css_class("panel-button")
        terminal_button.connect("clicked", self._launch_terminal)
        surface.append(terminal_button)
        workspace_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        workspace_box.add_css_class("workspace-controls")
        buttons = {}
        for number in range(1, 5):
            button = Gtk.Button(label=str(number))
            button.add_css_class("panel-button")
            button.set_tooltip_text(f"Switch to workspace {number}")
            button.connect("clicked", self._switch_workspace, number)
            buttons[number] = button
            workspace_box.append(button)
        surface.append(workspace_box)
        right_spacer = Gtk.Box()
        right_spacer.set_hexpand(True)
        surface.append(right_spacer)
        clock = Gtk.Label(label="")
        clock.add_css_class("muted-label")
        surface.append(clock)
        quick_button = Gtk.Button(label="☷")
        quick_button.add_css_class("panel-button")
        quick_button.set_tooltip_text("Quick Settings")
        quick_button.connect("clicked", lambda *_: self._toggle_record_popover(record, "quick"))
        surface.append(quick_button)
        record.update({
            "panel": panel, "monitor": monitor, "connector": connector,
            "workspace_buttons": buttons, "clock": clock, "window_box": window_box,
            "launcher_anchor": launcher_button, "quick_anchor": quick_button,
        })
        self.panel_records[connector] = record

    def _monitors_changed(self, model, position, removed, added) -> None:
        present = {}
        for index in range(model.get_n_items()):
            monitor = model.get_item(index)
            connector = monitor.get_connector() or f"monitor-{index + 1}"
            present[connector] = monitor
        for connector in list(self.panel_records):
            if connector not in present:
                record = self.panel_records.pop(connector)
                for name in ("launcher", "quick"):
                    popover = record.get(name)
                    if popover is not None:
                        popover.popdown()
                        popover.unparent()
                record["panel"].close()
        for connector, monitor in present.items():
            if connector not in self.panel_records:
                if not self.panel_records:
                    self._build_panel(monitor)
                    self._build_launcher()
                    self._build_quick_settings()
                else:
                    self._build_additional_panel(monitor)
                self._build_launcher()
                self._build_quick_settings()
                self.panel_records[connector]["panel"].present()
        self._sync_primary_panel_refs()
        self._refresh_workspaces()
        self._update_clock()

    def _sync_primary_panel_refs(self) -> None:
        """Keep legacy shell-wide actions attached to a live panel after hotplug."""
        if not self.panel_records:
            self.panel = self.launcher = self.quick = None
            self.app_list = self.search = self.launch_status = None
            self.wifi_button = self.clock_label = None
            self.window_box = self.workspace_box = None
            self.workspace_buttons = {}
            return
        record = next(iter(self.panel_records.values()))
        self.panel = record["panel"]
        self.launcher = record.get("launcher")
        self.quick = record.get("quick")
        self.app_list = record.get("app_list")
        self.search = record.get("search")
        self.launch_status = record.get("launch_status")
        self.wifi_button = record.get("wifi_button")
        self.clock_label = record["clock"]
        self.window_box = record["window_box"]
        self.workspace_buttons = record["workspace_buttons"]

    def _make_popover(self, parent: Gtk.Widget, css_class: str, width: int) -> Gtk.Popover:
        popover = Gtk.Popover()
        popover.add_css_class(css_class)
        popover.set_position(Gtk.PositionType.TOP)
        popover.set_autohide(True)
        popover.set_has_arrow(False)
        popover.set_size_request(width, -1)
        popover.set_parent(parent)
        return popover

    def _toggle_popover(self, popover: Gtk.Popover | None) -> None:
        if popover is None:
            return
        if popover.get_visible():
            popover.popdown()
        else:
            popover.popup()
            if popover is self.launcher and self.search is not None:
                self.search.grab_focus()

    def _build_launcher(self) -> None:
        """Create a launcher popover anchored to every monitor's own panel."""
        for record in self.panel_records.values():
            if record.get("launcher") is not None:
                continue
            popover = self._make_popover(record["launcher_anchor"], "launcher-popover", 440)
            root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            title = Gtk.Label(label="Light OS")
            title.set_xalign(0)
            title.add_css_class("title-label")
            root.append(title)
            tabs = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            tab_buttons = {}
            previous = None
            for mode, label in (("recents", "Recents"), ("search", "Search"), ("apps", "Apps")):
                button = Gtk.ToggleButton.new_with_label(label)
                button.add_css_class("panel-button")
                if previous is not None:
                    button.set_group(previous)
                previous = button
                button.connect("toggled", self._select_launcher_view, mode, record)
                tabs.append(button)
                tab_buttons[mode] = button
            root.append(tabs)
            search = Gtk.SearchEntry()
            search.set_placeholder_text("Find an installed application")
            search.connect("search-changed", self._render_apps)
            root.append(search)
            scroll = Gtk.ScrolledWindow()
            scroll.set_min_content_height(340)
            scroll.set_max_content_height(480)
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            app_list = Gtk.ListBox()
            app_list.set_selection_mode(Gtk.SelectionMode.NONE)
            scroll.set_child(app_list)
            root.append(scroll)
            status = Gtk.Label(label="Your recently opened applications appear in Recents.")
            status.set_xalign(0)
            status.add_css_class("status-label")
            root.append(status)
            popover.set_child(root)
            record.update({"launcher": popover, "search": search, "app_list": app_list,
                           "launch_status": status, "tab_buttons": tab_buttons, "view_mode": "apps"})
            if self.launcher is None:
                self.launcher, self.search, self.app_list = popover, search, app_list
                self.launch_status, self.tab_buttons = status, tab_buttons
            tab_buttons["apps"].set_active(True)
        self._load_recents()
        self._populate_apps()

    def _toggle_record_popover(self, record: dict, key: str) -> None:
        popover = record.get(key)
        if popover is None:
            return
        if popover.get_visible():
            popover.popdown()
        else:
            popover.popup()
            if key == "launcher":
                record["search"].grab_focus()

    def _load_recents(self) -> None:
        try:
            with open(self.recent_path, "r", encoding="utf-8") as source:
                data = json.load(source)
            if isinstance(data, list):
                self.recent_ids = [item for item in data if isinstance(item, str)][:12]
        except (OSError, json.JSONDecodeError):
            self.recent_ids = []

    def _save_recents(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.recent_path), exist_ok=True)
            temporary = self.recent_path + ".tmp"
            with open(temporary, "w", encoding="utf-8") as target:
                json.dump(self.recent_ids[:12], target)
            os.replace(temporary, self.recent_path)
        except OSError as exc:
            print(f"Could not save Light OS recent applications: {exc}", file=sys.stderr)

    def _select_launcher_view(self, button: Gtk.ToggleButton, mode: str, record: dict) -> None:
        if not button.get_active():
            return
        record["view_mode"] = mode
        record["search"].set_visible(mode == "search")
        if mode != "search":
            record["search"].set_text("")
        self._render_apps()

    def _populate_apps(self) -> None:
        self.apps = sorted(
            (app for app in Gio.AppInfo.get_all() if app.should_show()),
            key=lambda app: app.get_display_name().casefold(),
        )
        self._render_apps()

    def _launcher_entries(self) -> list[dict]:
        """Native desktop entries plus Android apps from the runtime adapter."""
        entries = [{"id": app.get_id() or "", "name": app.get_display_name(),
                    "icon": app.get_icon(), "tag": "", "native": app}
                   for app in self.apps]
        for item in self.android_adapter.applications():
            package = item.get("packageName")
            if package:
                entries.append({"id": "android:" + package, "name": item.get("name") or package,
                                "icon": ANDROID_ICON, "tag": "Android", "package": package})
        if self.android_adapter.is_available() and self.android_adapter.runtime_state() == "stopped":
            entries.append({"id": "", "name": "Start Android runtime", "icon": ANDROID_ICON,
                            "tag": "Android", "action": "start-android"})
        entries.sort(key=lambda entry: entry["name"].casefold())
        return entries

    def _render_apps(self, *_args) -> None:
        if not self.panel_records:
            return
        entries = self._launcher_entries()
        by_id = {entry["id"]: entry for entry in entries if entry["id"]}
        for record in self.panel_records.values():
            app_list, search, status = record.get("app_list"), record.get("search"), record.get("launch_status")
            if app_list is None:
                continue
            child = app_list.get_first_child()
            while child is not None:
                nxt = child.get_next_sibling()
                app_list.remove(child)
                child = nxt
            mode = record.get("view_mode", "apps")
            selected = ([by_id[item] for item in self.recent_ids if item in by_id]
                        if mode == "recents" else entries)
            query = search.get_text().strip().casefold() if mode == "search" else ""
            matches = 0
            for entry in selected:
                name = entry["name"]
                if query and query not in name.casefold():
                    continue
                matches += 1
                row = Gtk.ListBoxRow()
                button = Gtk.Button()
                button.add_css_class("panel-button")
                line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
                if entry["icon"] is not None:
                    image = Gtk.Image.new_from_gicon(entry["icon"])
                    image.set_pixel_size(24)
                    line.append(image)
                label = Gtk.Label(label=name)
                label.set_xalign(0)
                label.set_hexpand(True)
                line.append(label)
                if entry["tag"]:
                    tag = Gtk.Label(label=entry["tag"])
                    tag.add_css_class("muted-label")
                    line.append(tag)
                button.set_child(line)
                button.set_hexpand(True)
                button.connect("clicked", self._launch_entry, entry, record)
                row.set_child(button)
                app_list.append(row)
            if mode == "recents" and not selected:
                status.set_text("No recent applications yet. Open an app from Apps to add it here.")
            elif mode == "search" and query and not matches:
                status.set_text("No applications match that search.")
            else:
                status.set_text("Select an application to open it.")

    def _remember_recent(self, app_id: str) -> None:
        if not app_id:
            return
        self.recent_ids = [item for item in self.recent_ids if item != app_id]
        self.recent_ids.insert(0, app_id)
        self.recent_ids = self.recent_ids[:12]
        self._save_recents()

    def _launch_entry(self, _button: Gtk.Button, entry: dict, record: dict) -> None:
        if "native" in entry:
            self._launch_native(entry["native"], record)
        elif entry.get("action") == "start-android":
            self.android_adapter.start_runtime()
            self._set_launcher_status("Starting the Android runtime…")
        elif self.android.launch(entry["package"], entry["name"]):
            self._remember_recent(entry["id"])
            record["launcher"].popdown()
        else:
            record["launch_status"].set_text(
                f"Could not start {entry['name']}: {self.android.last_refusal}")

    def _launch_native(self, app: Gio.AppInfo, record: dict) -> None:
        try:
            app.launch([], None)
            self._remember_recent(app.get_id() or "")
            record["launch_status"].set_text(f"Starting {app.get_display_name()}…")
            record["launcher"].popdown()
        except GLib.Error as exc:
            record["launch_status"].set_text(f"Could not start application: {exc.message}")

    def _set_launcher_status(self, text: str) -> None:
        for record in self.panel_records.values():
            label = record.get("launch_status")
            if label is not None:
                label.set_text(text)

    def _refresh_android(self) -> bool:
        if self.android_adapter.is_available():
            self.android_adapter.refresh()
        return GLib.SOURCE_CONTINUE

    def _on_android_adapter_event(self, event: str, **fields) -> None:
        if event in ("applications_changed", "runtime_state_changed"):
            self._render_apps()
        elif event == "operation_failed" and fields.get("operation") in ("session-start", "session-stop"):
            self._show_status(f"Android runtime: {fields.get('reason', 'operation failed')}")
        elif event == "operation_finished" and fields.get("operation") == "session-start":
            self._set_launcher_status("The Android runtime is running.")

    def _on_android_session_change(self, _kind: str, record) -> None:
        if record is None:
            return
        if record.state == "launch-requested":
            self._set_launcher_status(f"Starting {record.name}…")
        elif record.state == "launch-command-completed":
            self._set_launcher_status(f"Android accepted the launch of {record.name}.")
        elif record.state == "launch-failed":
            self._show_status(f"Could not start {record.name}: {record.detail}")

    def _launch_terminal(self, *_args) -> None:
        if not command_exists("foot"):
            self._show_status("Terminal is not installed in this build.")
            return
        try:
            Gio.Subprocess.new(["foot"], Gio.SubprocessFlags.NONE)
        except GLib.Error as exc:
            self._show_status(f"Could not start terminal: {exc.message}")

    def _show_status(self, message: str) -> None:
        if self.launch_status is not None:
            self.launch_status.set_text(message)
        if self.launcher is not None:
            self.launcher.popup()

    def _switch_workspace(self, _button: Gtk.Button, number: int) -> None:
        # wtype emits an actual virtual-keyboard key press; wlrctl's "type"
        # command is intended for text entry and is not a reliable shortcut API.
        if not command_exists("wtype"):
            self._show_status("Workspace buttons require wtype; use Super+1–4 meanwhile.")
            return
        run_command(
            ["wtype", "-M", "logo", "-k", str(number), "-m", "logo"],
            lambda ok, error: None if ok else self._show_status(
                f"Could not switch to workspace {number}: {error}"
            ),
        )

    def _load_workspace_identities(self) -> None:
        """Load workspace identity keys to stable panel-slot assignments."""
        try:
            with open(self.workspace_identity_path, "r", encoding="utf-8") as source:
                data = json.load(source)
            if isinstance(data, dict):
                self.workspace_slots = {
                    workspace_id: slot
                    for workspace_id, slot in data.items()
                    if isinstance(workspace_id, str)
                    and isinstance(slot, int)
                    and not isinstance(slot, bool)
                    and 1 <= slot <= 4
                }
        except (OSError, json.JSONDecodeError):
            self.workspace_slots = {}

    def _save_workspace_identities(self) -> None:
        try:
            os.makedirs(self.state_dir, exist_ok=True)
            temporary = self.workspace_identity_path + ".tmp"
            with open(temporary, "w", encoding="utf-8") as target:
                json.dump(self.workspace_slots, target, indent=2, sort_keys=True)
                target.write("\n")
            os.replace(temporary, self.workspace_identity_path)
        except OSError as exc:
            print(f"Could not save Light OS workspace identities: {exc}", file=sys.stderr)

    def _refresh_workspaces(self) -> bool:
        """Refresh compositor workspace state without blocking GTK."""
        if not self.panel_records or self.workspace_refresh_pending or not command_exists("light-workspaces"):
            return True
        self.workspace_refresh_pending = True
        def completed(ok: bool, output: str) -> None:
            self.workspace_refresh_pending = False
            if ok:
                self._apply_workspace_data(output)
        run_command(["light-workspaces"], completed)
        return True

    def _apply_workspace_data(self, output: str) -> None:
        try:
            data = json.loads(output)
            workspaces, groups = data.get("workspaces", []), data.get("groups", [])
            if not isinstance(workspaces, list) or not isinstance(groups, list):
                return
            self.workspace_group_outputs = {
                index: tuple(name for name in group.get("outputs", []) if isinstance(name, str))
                for index, group in enumerate(groups)
                if isinstance(group, dict) and isinstance(group.get("outputs", []), list)
            }
        except (json.JSONDecodeError, AttributeError):
            return

        active_by_group: dict[int, int] = {}
        self.active_workspace_group = None
        identities_changed = False
        for workspace in workspaces:
            if not isinstance(workspace, dict):
                continue
            name = workspace.get("name", "")
            workspace_id = workspace.get("id")
            try:
                name_slot = int(name)
            except (TypeError, ValueError):
                name_slot = 0
            if workspace_id:
                identity_key = f"protocol:{workspace_id}"
            elif name in WORKSPACE_NAME_SLOTS:
                # Labwc 0.8.x does not publish ext-workspace IDs. These
                # explicit names are owned by our rc.xml and remain stable.
                identity_key = f"configured:{name}"
            else:
                identity_key = None

            if identity_key:
                slot = self.workspace_slots.get(identity_key, 0)
                if not slot:
                    configured_slot = WORKSPACE_NAME_SLOTS.get(name, name_slot)
                    if configured_slot in self.workspace_buttons:
                        slot = configured_slot
                        self.workspace_slots[identity_key] = slot
                        identities_changed = True
            else:
                # Unknown, ID-less compositor workspaces get only a
                # session-local numeric-name fallback.
                slot = name_slot
            group_index = workspace.get("group")
            if workspace.get("active") is True and isinstance(group_index, int):
                active_by_group[group_index] = slot
                self.active_workspace_group = group_index

        if identities_changed:
            self._save_workspace_identities()
        for connector, record in self.panel_records.items():
            group_for_output = next(
                (index for index, outputs in self.workspace_group_outputs.items()
                 if connector in outputs), None
            )
            panel_active = active_by_group.get(group_for_output, 0)
            buttons = record["workspace_buttons"]
            for number, button in buttons.items():
                if number == panel_active:
                    button.add_css_class("workspace-active")
                    outputs = self.workspace_group_outputs.get(group_for_output, ())
                    scope = ", ".join(outputs) if outputs else "compositor workspace group"
                    button.set_tooltip_text(f"Workspace {number} · Active · {scope}")
                else:
                    button.remove_css_class("workspace-active")
                    button.set_tooltip_text(
                        f"Workspace {number} · {connector} group" if group_for_output is not None
                        else f"Workspace {number} · output group unavailable"
                    )

    def do_shutdown(self) -> None:
        tracker = self.window_tracker
        self.window_tracker = None
        if tracker is not None and tracker.poll() is None:
            try:
                if tracker.stdin is not None:
                    tracker.stdin.close()
                tracker.terminate()
                tracker.wait(timeout=2)
            except (OSError, subprocess.SubprocessError):
                tracker.kill()
        super().do_shutdown()

    def _start_window_tracker(self) -> None:
        """Start or schedule recovery of the persistent foreign-toplevel client."""
        if self.window_tracker is not None and self.window_tracker.poll() is None:
            return
        helper = shutil.which("light-toplevels")
        if helper is None:
            self._schedule_window_tracker_retry()
            return
        try:
            self.window_tracker = subprocess.Popen(
                [helper], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, bufsize=1,
            )
            self.window_tracker_buffer = ""
            self.window_tracker_watch = GLib.io_add_watch(
                self.window_tracker.stdout.fileno(),
                GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR,
                self._on_window_tracker_io,
            )
            self.window_tracker_retry_attempt = 0
        except OSError as exc:
            self.window_tracker = None
            self._show_status(f"Could not start window tracker: {exc}")
            self._schedule_window_tracker_retry()

    def _schedule_window_tracker_retry(self) -> None:
        """Retry with bounded backoff; never create parallel tracker processes."""
        if self.window_tracker_retry_source is not None:
            return
        delay = min(2 ** min(self.window_tracker_retry_attempt, 5), 30)
        self.window_tracker_retry_attempt += 1
        self.window_tracker_retry_source = GLib.timeout_add_seconds(
            delay, self._retry_window_tracker
        )

    def _retry_window_tracker(self) -> bool:
        self.window_tracker_retry_source = None
        self._start_window_tracker()
        return GLib.SOURCE_REMOVE

    def _on_window_tracker_io(self, fd: int, condition: GLib.IOCondition) -> bool:
        if condition & GLib.IO_IN:
            try:
                chunk = os.read(fd, 65536).decode("utf-8", errors="replace")
            except OSError:
                chunk = ""
            self.window_tracker_buffer += chunk
            while "\n" in self.window_tracker_buffer:
                line, self.window_tracker_buffer = self.window_tracker_buffer.split("\n", 1)
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                identity = str(event.get("id", ""))
                if event.get("event") == "window" and identity:
                    self.windows[identity] = event
                elif event.get("event") == "closed" and identity:
                    self.windows.pop(identity, None)
                elif event.get("event") in ("focus_error", "action_error"):
                    self._show_status("That window has already closed or is no longer controllable.")
                self._render_window_buttons()
        if condition & (GLib.IO_HUP | GLib.IO_ERR):
            tracker = self.window_tracker
            self.window_tracker = None
            self.window_tracker_watch = None
            if tracker is not None:
                for stream in (tracker.stdin, tracker.stdout):
                    if stream is not None:
                        stream.close()
            self.window_tracker_buffer = ""
            self.windows.clear()
            self.window_signature = ()
            self._render_window_buttons()
            self._schedule_window_tracker_retry()
            return False
        return True

    def _refresh_windows(self) -> bool:
        self._render_window_buttons()
        return True

    def _render_window_buttons(self) -> None:
        windows = sorted(
            self.windows.values(),
            key=lambda item: (
                not bool(item.get("active")),
                (item.get("title") or "").casefold(),
                item.get("id", ""),
            ),
        )
        self.android.update_windows(windows)
        signature = tuple(
            (item.get("id"), item.get("app_id"), item.get("active"),
             item.get("minimized"), item.get("maximized"), item.get("fullscreen"),
             tuple(sorted(item.get("outputs", []))) if isinstance(item.get("outputs"), list) else ())
            for item in windows
        )
        if signature != self.window_signature:
            self.window_signature = signature
            self._set_window_buttons(windows)
        else:
            self._refresh_window_titles(windows)

    def _refresh_window_titles(self, windows: list[dict]) -> None:
        """Update labels and tooltips in place so open popovers survive title changes."""
        for item in windows:
            identity = str(item.get("id", ""))
            title = item.get("title") or item.get("app_id") or "Untitled window"
            label = title if len(title) <= 18 else title[:17] + "…"
            state_names = [name for flag, name in (
                ("minimized", "Minimized"), ("maximized", "Maximized"),
                ("fullscreen", "Fullscreen")) if item.get(flag)]
            state_description = ", ".join(state_names) if state_names else "Normal"
            for button, menu_button in self.window_widgets.get(identity, []):
                if button.get_label() != label:
                    button.set_label(label)
                    button.set_tooltip_text(
                        f"{title} · {item.get('app_id', '')} · Window {identity} · {state_description}"
                    )
                    menu_button.set_tooltip_text(f"Window actions for {title}")

    def _set_window_buttons(self, windows: list[dict]) -> None:
        self.window_widgets = {}
        primary_connector = next(iter(self.panel_records), None)
        for connector, record in self.panel_records.items():
            box = record["window_box"]
            # Windows spanning outputs appear on each associated panel.
            # Until output membership arrives, show the window on the primary panel only.
            panel_windows = [
                item for item in windows
                if connector in item.get("outputs", [])
                or (not item.get("outputs") and connector == primary_connector)
            ]
            child = box.get_first_child()
            while child is not None:
                following = child.get_next_sibling()
                box.remove(child)
                child = following
            for item in panel_windows:
                identity = str(item.get("id", ""))
                title = item.get("title") or item.get("app_id") or "Untitled window"
                label = title if len(title) <= 18 else title[:17] + "…"
                window_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
                button = Gtk.Button(label=label)
                button.add_css_class("panel-button")
                if item.get("active"):
                    button.add_css_class("window-active")
                state_names = []
                if item.get("minimized"):
                    state_names.append("Minimized")
                if item.get("maximized"):
                    state_names.append("Maximized")
                if item.get("fullscreen"):
                    state_names.append("Fullscreen")
                state_description = ", ".join(state_names) if state_names else "Normal"
                button.set_tooltip_text(
                    f"{title} · {item.get('app_id', '')} · Window {identity} · {state_description}"
                )
                button.connect("clicked", self._focus_window, identity)
                window_row.append(button)
                if state_names:
                    state_label = Gtk.Label(label=" / ".join(state_names))
                    state_label.add_css_class("window-state")
                    state_label.set_tooltip_text(state_description)
                    window_row.append(state_label)
                menu_button = Gtk.MenuButton(label="⋯")
                menu_button.add_css_class("panel-button")
                menu_button.set_tooltip_text(f"Window actions for {title}")
                actions = Gtk.Popover()
                action_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                can_restore = bool(item.get("minimized") or item.get("maximized") or item.get("fullscreen"))
                action_states = (
                    ("minimize", "Minimize", not bool(item.get("minimized"))),
                    ("restore", "Restore", can_restore),
                    ("maximize", "Maximize", not bool(item.get("maximized") or item.get("fullscreen"))),
                    ("close", "Close", True),
                )
                for action, caption, enabled in action_states:
                    action_button = Gtk.Button(label=caption)
                    action_button.add_css_class("panel-button")
                    action_button.set_sensitive(enabled)
                    action_button.connect("clicked", self._window_action, identity, action, actions)
                    action_box.append(action_button)
                actions.set_child(action_box)
                menu_button.set_popover(actions)
                window_row.append(menu_button)
                box.append(window_row)
                self.window_widgets.setdefault(identity, []).append((button, menu_button))

    def _window_action(self, _button: Gtk.Button, identity: str, action: str,
                       popover: Gtk.Popover) -> None:
        tracker = self.window_tracker
        if tracker is None or tracker.poll() is not None or tracker.stdin is None:
            self._show_status("Window controls unavailable: compositor tracker is not running.")
            return
        try:
            tracker.stdin.write(f"{action} {identity}\n")
            tracker.stdin.flush()
            popover.popdown()
        except (BrokenPipeError, OSError) as exc:
            self._show_status(f"Could not {action} window {identity}: {exc}")

    def _focus_window(self, _button: Gtk.Button, identity: str) -> None:
        tracker = self.window_tracker
        if tracker is None or tracker.poll() is not None or tracker.stdin is None:
            self._show_status("Window switching unavailable: compositor tracker is not running.")
            return
        try:
            tracker.stdin.write(f"focus {identity}\n")
            tracker.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            self._show_status(f"Could not focus window {identity}: {exc}")

    def _build_quick_settings(self) -> None:
        """Create a monitor-local Quick Settings surface for every panel."""
        for record in self.panel_records.values():
            if record.get("quick") is not None:
                continue
            popover = self._make_popover(record["quick_anchor"], "quick-popover", 340)
            root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            title = Gtk.Label(label="Quick Settings · " + record["connector"])
            title.set_xalign(0)
            title.add_css_class("title-label")
            root.append(title)
            wifi_button = Gtk.Button()
            wifi_button.add_css_class("quick-tile")
            wifi_button.connect("clicked", self._toggle_wifi)
            root.append(wifi_button)
            audio_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            audio_title = Gtk.Label(label="Volume")
            audio_title.set_xalign(0)
            audio_title.set_hexpand(True)
            audio_row.append(audio_title)
            for label, command in (("−", "down"), ("+", "up")):
                button = Gtk.Button(label=label)
                button.add_css_class("quick-tile")
                button.connect("clicked", self._change_volume, command)
                audio_row.append(button)
            root.append(audio_row)
            theme_button = Gtk.Button()
            theme_button.add_css_class("quick-tile")
            theme_button.connect("clicked", self._toggle_dark_mode)
            root.append(theme_button)
            accent_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            accent_title = Gtk.Label(label="Accent")
            accent_title.set_xalign(0)
            accent_title.set_hexpand(True)
            accent_row.append(accent_title)
            swatches = {}
            for name, color in ACCENT_PRESETS:
                swatch = Gtk.Button()
                swatch_label = Gtk.Label()
                swatch_label.set_markup(f'<span foreground="{color}">●</span>')
                swatch.set_child(swatch_label)
                swatch.add_css_class("panel-button")
                swatch.set_tooltip_text(name)
                swatch.connect("clicked", self._set_accent, color)
                accent_row.append(swatch)
                swatches[color] = swatch
            root.append(accent_row)
            note = Gtk.Label(label="Controls report the live state of host services.")
            note.set_wrap(True)
            note.set_xalign(0)
            note.add_css_class("status-label")
            root.append(note)
            popover.set_child(root)
            record["quick"], record["wifi_button"] = popover, wifi_button
            record["theme_button"], record["swatches"] = theme_button, swatches
            if self.quick is None:
                self.quick, self.wifi_button = popover, wifi_button
        self._refresh_theme_controls()

    def _refresh_theme_controls(self) -> None:
        for record in self.panel_records.values():
            button = record.get("theme_button")
            if button is not None:
                mode = "Dark" if self.settings.dark_mode else "Light"
                button.set_label(f"Appearance   {mode}  ·  Tap to switch")
            for color, swatch in record.get("swatches", {}).items():
                if color == self.settings.accent_color:
                    swatch.add_css_class("window-active")
                else:
                    swatch.remove_css_class("window-active")

    def _toggle_dark_mode(self, *_args) -> None:
        if not self.settings.set_dark_mode(not self.settings.dark_mode):
            self._show_status("Could not save appearance settings.")

    def _set_accent(self, _button: Gtk.Button, color: str) -> None:
        if not self.settings.set_accent_color(color):
            self._show_status("Could not save appearance settings.")

    def _refresh_wifi(self) -> bool:
        buttons = [r["wifi_button"] for r in self.panel_records.values() if r.get("wifi_button") is not None]
        if not buttons:
            return True
        if not command_exists("nmcli"):
            for button in buttons:
                button.set_label("Wi-Fi unavailable: nmcli missing")
                button.set_sensitive(False)
            return True
        if self.wifi_refresh_pending:
            return True
        self.wifi_refresh_pending = True
        def completed(ok: bool, output: str) -> None:
            self.wifi_refresh_pending = False
            current = [r["wifi_button"] for r in self.panel_records.values() if r.get("wifi_button") is not None]
            if not ok:
                for button in current:
                    button.set_label("Wi-Fi status unavailable")
                    button.set_sensitive(False)
                return
            enabled = output.strip().upper() == "ENABLED"
            for button in current:
                button.set_label(f"Wi-Fi   {'On' if enabled else 'Off'}  ·  Tap to toggle")
                button.set_sensitive(True)
        run_command(["nmcli", "-t", "-f", "WIFI", "general"], completed)
        return True

    def _toggle_wifi(self, *_args) -> None:
        def state_received(ok: bool, state: str) -> None:
            if not ok:
                self._show_status("NetworkManager did not return Wi-Fi state.")
                return
            target = "off" if state.upper() == "ENABLED" else "on"
            def changed(change_ok: bool, _output: str) -> None:
                if not change_ok:
                    self._show_status("Could not change Wi-Fi. Check authorization and NetworkManager.")
                self._refresh_wifi()
            run_command(["nmcli", "radio", "wifi", target], changed)
        run_command(["nmcli", "-t", "-f", "WIFI", "general"], state_received)

    def _change_volume(self, _button: Gtk.Button, direction: str) -> None:
        if not command_exists("wpctl"):
            self._show_status("Volume unavailable: wpctl is not installed.")
            return
        delta = "5%+" if direction == "up" else "5%-"
        run_command(
            ["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", delta],
            lambda ok, _output: None if ok else self._show_status(
                "Could not change volume. Check that PipeWire is running."
            ),
        )

    def _update_clock(self) -> bool:
        value = datetime.now().astimezone().strftime("%a  %H:%M")
        for record in self.panel_records.values():
            record["clock"].set_text(value)
        return True


def main() -> int:
    return LightShell().run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
