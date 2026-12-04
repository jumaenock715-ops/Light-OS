#!/usr/bin/env python3
"""Static acceptance checks for Light Shell's compositor controls."""
from pathlib import Path
import ast
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
source = (ROOT / "desktop/light-shell/light_shell.py").read_text(encoding="utf-8")
tree = ast.parse(source)
methods = {
    node.name
    for node in ast.walk(tree)
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
}
required = {"_refresh_windows", "_set_window_buttons", "_focus_window", "_switch_workspace"}
missing = required - methods
if missing:
    raise SystemExit(f"Missing Light Shell compositor methods: {', '.join(sorted(missing))}")
for fragment in (
    '["wlrctl", "toplevel", "list"]',
    '["wlrctl", "toplevel", "focus"',
    '["wtype", "-M", "logo", "-k"',
):
    if fragment not in source:
        raise SystemExit(f"Missing expected wlroots command: {fragment}")

package_list = (ROOT / "build/live-build/amd64/config/package-lists/light-os.list.chroot").read_text(encoding="utf-8")
for package in ("wlrctl", "wtype"):
    if not any(line.strip() == package for line in package_list.splitlines()):
        raise SystemExit(f"{package} is not included in the live image package list")

config = ET.parse(ROOT / "desktop/labwc/rc.xml").getroot()
desktops = config.find("desktops")
if desktops is None or desktops.get("number") != "4":
    raise SystemExit("labwc must configure exactly four workspaces")
actions = {
    (node.get("name"), node.get("to"))
    for node in config.findall(".//action")
}
for action in (("GoToDesktop", "1"), ("GoToDesktop", "2"), ("GoToDesktop", "3"), ("GoToDesktop", "4"),
               ("SendToDesktop", "1"), ("SendToDesktop", "2"), ("SendToDesktop", "3"), ("SendToDesktop", "4")):
    if action not in actions:
        raise SystemExit(f"Missing labwc workspace action: {action}")
print("Light Shell window and workspace integration checks passed.")
