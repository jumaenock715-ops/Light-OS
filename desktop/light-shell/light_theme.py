# SPDX-License-Identifier: Apache-2.0
"""Pure theme generation for Light Shell: no GTK imports, so it is unit-testable."""
from __future__ import annotations

import re
from string import Template

DEFAULT_ACCENT = "#e2b05c"
ACCENT_PRESETS = (
    ("Amber", "#e2b05c"),
    ("Violet", "#6d4aff"),
    ("Teal", "#2ec4b6"),
    ("Rose", "#e5568a"),
    ("Blue", "#4c8dff"),
)
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

_PALETTES = {
    True: {
        "surface": "rgba(19,25,39,0.94)", "popover": "rgba(19,25,39,0.97)",
        "text": "#f4f6fb", "muted": "#b6c0d2",
        "border": "rgba(255,255,255,0.13)", "popover_border": "rgba(255,255,255,0.15)",
        "hover": "rgba(255,255,255,0.13)", "field": "rgba(255,255,255,0.10)",
        "field_border": "rgba(255,255,255,0.12)", "row_hover": "rgba(255,255,255,0.10)",
        "mix_target": (255, 255, 255), "mix_amount": 0.55,
        "bg_strong": 0.30, "bg_soft": 0.24, "edge_strong": 0.75, "edge_soft": 0.65,
    },
    False: {
        "surface": "rgba(246,248,252,0.94)", "popover": "rgba(250,251,254,0.97)",
        "text": "#1a2233", "muted": "#4a5568",
        "border": "rgba(0,0,0,0.12)", "popover_border": "rgba(0,0,0,0.14)",
        "hover": "rgba(0,0,0,0.08)", "field": "rgba(0,0,0,0.06)",
        "field_border": "rgba(0,0,0,0.10)", "row_hover": "rgba(0,0,0,0.07)",
        "mix_target": (0, 0, 0), "mix_amount": 0.45,
        "bg_strong": 0.22, "bg_soft": 0.18, "edge_strong": 0.70, "edge_soft": 0.60,
    },
}

_TEMPLATE = Template("""
window.light-panel, window.light-panel.background { background-color: transparent; }
window.launcher-overlay, window.launcher-overlay.background { background-color: transparent; }
.panel-surface { background-color: $surface; color: $text; border: 1px solid $border; border-radius: 28px; padding: 9px 18px; box-shadow: 0 8px 28px rgba(0,0,0,0.30); }
.launcher-card { background-color: $popover; color: $text; border: 1px solid $popover_border; border-radius: 28px; padding: 24px; box-shadow: 0 18px 56px rgba(0,0,0,0.48); }
popover.launcher-popover, popover.launcher-popover > contents { background-color: $popover; color: $text; border: 1px solid $popover_border; border-radius: 24px; }
window.launcher-overlay list,
window.launcher-overlay listview,
window.launcher-overlay scrolledwindow,
window.launcher-overlay viewport,
window.launcher-overlay .launcher-app-list { background-color: transparent; color: $text; }
window.launcher-overlay .launcher-app-scroll { background-color: rgba(255,255,255,0.035); border: 1px solid $field_border; border-radius: 18px; padding: 6px; }
window.launcher-overlay .launcher-app-row { background-color: transparent; color: $text; border: 0; border-radius: 12px; padding: 3px; }
window.launcher-overlay .launcher-app-row:hover { background-color: $row_hover; }
window.launcher-overlay .launcher-app-button,
window.launcher-overlay button { background: $field; color: $text; border: 1px solid $field_border; border-radius: 14px; padding: 10px 12px; min-height: 48px; }
window.launcher-overlay .launcher-app-button:hover,
window.launcher-overlay button:hover { background: $hover; border-color: $accent; }
window.launcher-overlay label,
window.launcher-overlay .launcher-app-button label { color: $text; }
window.launcher-overlay .launcher-app-row { background: transparent; color: $text; }
window.launcher-overlay .launcher-app-row:hover { background: $row_hover; }
window.launcher-overlay entry { color: $text; background-color: $field; border: 1px solid $field_border; border-radius: 14px; padding: 11px 13px; }
window.launcher-overlay button.panel-button { color: $text; background-color: transparent; border: 1px solid transparent; border-radius: 13px; }
window.launcher-overlay button.panel-button:checked { background-color: $field; border-color: $field_border; }
.panel-button { color: $text; background: transparent; border: 0; border-radius: 12px; padding: 8px 13px; min-height: 38px; }
.panel-button:hover, .panel-button:checked { background: $hover; }
.workspace-active { background: rgba($rgb,$bg_strong); border: 1px solid rgba($rgb,$edge_strong); color: $accent_text; font-weight: 700; }
.window-active { background: rgba($rgb,$bg_soft); border: 1px solid rgba($rgb,$edge_soft); color: $accent_text; }
.quick-popover, .light-side-panel { background-color: $popover; color: $text; border: 1px solid $popover_border; border-radius: 24px; padding: 18px; }
.side-panel-content { background: transparent; color: $text; }
.settings-expander, .notification-group { background: $field; color: $text; border: 1px solid $field_border; border-radius: 16px; padding: 12px; }
.notification-card { background: $surface; color: $text; border: 1px solid $border; border-radius: 13px; padding: 12px; }
.notification-title { font-weight: 700; }
.notification-body, .empty-state { color: $muted; }
.section-label { font-weight: 700; font-size: 14px; }
.accent-swatch { color: $text; background: $field; border: 1px solid $field_border; border-radius: 10px; padding: 8px; }
.launcher-popover entry { color: $text; background: $field; border: 1px solid $field_border; border-radius: 12px; padding: 10px; }
.launcher-popover list, .quick-popover box { background: transparent; }
.launcher-popover row { border-radius: 10px; padding: 4px; }
.launcher-popover row:hover { background: $row_hover; }
.title-label { font-size: 17px; font-weight: 700; }
.muted-label, .status-label { color: $muted; }
.status-label { font-size: 12px; }
.quick-tile { background: $field; color: $text; border: 1px solid $field_border; border-radius: 14px; padding: 12px; min-height: 64px; }
""")


def normalize_accent(color: str) -> str:
    return color.lower() if isinstance(color, str) and _HEX.match(color) else DEFAULT_ACCENT


def _rgb(color: str) -> tuple[int, int, int]:
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]


def _mix(rgb, target, amount) -> str:
    mixed = [round(c + (t - c) * amount) for c, t in zip(rgb, target)]
    return "#{:02x}{:02x}{:02x}".format(*mixed)


def build_css(dark: bool, accent: str) -> str:
    palette = dict(_PALETTES[bool(dark)])
    rgb = _rgb(normalize_accent(accent))
    palette["rgb"] = "{},{},{}".format(*rgb)
    palette["accent"] = normalize_accent(accent)
    palette["accent_text"] = _mix(rgb, palette["mix_target"], palette["mix_amount"])
    return _TEMPLATE.substitute(palette)
