#!/usr/bin/env python3
"""Inspect and operate a selected window in the current Hyprland session."""

import argparse
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from typing import NamedTuple


class DesktopError(Exception):
    """The requested desktop action could not be verified or run."""


class Rect(NamedTuple):
    x: int
    y: int
    width: int
    height: int

    def clip(self, other):
        left = max(self.x, other.x)
        top = max(self.y, other.y)
        right = min(self.x + self.width, other.x + other.width)
        bottom = min(self.y + self.height, other.y + other.height)
        return Rect(left, top, right - left, bottom - top)


def run(argv, env, data=None):
    try:
        result = subprocess.run(
            argv, env=env, input=data, stdin=subprocess.DEVNULL if data is None else None,
            capture_output=True, timeout=20, check=False,
        )
    except FileNotFoundError as error:
        raise DesktopError(f"Missing command: {argv[0]}") from error
    except subprocess.TimeoutExpired as error:
        raise DesktopError(f"{argv[0]} timed out. Inspect the current screen before retrying.") from error
    if result.returncode != 0:
        message = (result.stderr or result.stdout).decode(errors="replace").strip()
        raise DesktopError(f"{argv[0]} failed: {message[:500] or result.returncode}")
    return result.stdout


def window_address(value):
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]+", value):
        raise DesktopError("Use an exact window address returned by windows.")
    return value.lower()


def visible_on(client, monitor):
    if not monitor or not monitor.get("dpmsStatus", True):
        return False
    special = monitor.get("specialWorkspace") or {}
    if special.get("name"):
        return client["workspace"].get("id") == special.get("id")
    active_workspace = monitor["activeWorkspace"].get("id")
    return client.get("pinned", False) or client["workspace"].get("id") == active_workspace


def output_rect(monitor):
    width, height = monitor["width"], monitor["height"]
    if monitor.get("transform", 0) % 2:
        width, height = height, width
    scale = monitor["scale"]
    return Rect(monitor["x"], monitor["y"], round(width / scale), round(height / scale))


class Desktop:
    def __init__(self):
        if sys.platform != "linux":
            raise DesktopError("This native helper requires Linux with Hyprland.")
        self.env = os.environ.copy()
        self.env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        instances = self.query("instances")
        if not instances:
            raise DesktopError("No running Hyprland instance was found for this user.")
        signature = self.env.get("HYPRLAND_INSTANCE_SIGNATURE")
        instance = next((item for item in instances if item["instance"] == signature), None)
        if instance is None:
            if len(instances) != 1:
                raise DesktopError("Multiple Hyprland instances are running. Set HYPRLAND_INSTANCE_SIGNATURE for the intended session.")
            instance = instances[0]
        self.env["HYPRLAND_INSTANCE_SIGNATURE"] = instance["instance"]
        self.env["WAYLAND_DISPLAY"] = instance["wl_socket"]
        self.env.pop("WAYLAND_SOCKET", None)
        runtime = Path(self.env["XDG_RUNTIME_DIR"])
        if not (runtime / self.env["WAYLAND_DISPLAY"]).is_socket():
            raise DesktopError("The selected Hyprland Wayland socket is unavailable.")
        self.env.setdefault("YDOTOOL_SOCKET", str(runtime / ".ydotool_socket"))

    def query(self, command):
        return json.loads(run(["hyprctl", "-j", command], self.env))

    def clients(self):
        return [item for item in self.query("clients") if item.get("mapped") and not item.get("hidden")]

    def monitors(self):
        return {item["id"]: item for item in self.query("monitors")}

    def active(self):
        return self.query("activewindow").get("address")

    def dispatch(self, expression):
        run(["hyprctl", "repl", expression], self.env)

    def view(self, address, require_focus=False):
        address = window_address(address)
        client = next((item for item in self.clients() if item["address"] == address), None)
        if client is None:
            raise DesktopError("Window is no longer mapped. List windows again.")
        monitor = self.monitors().get(client["monitor"])
        if not visible_on(client, monitor):
            raise DesktopError("Window is not on a visible workspace with an active display.")
        if require_focus and self.active() != address:
            raise DesktopError("The selected window is not focused. Inspect and focus it before input.")
        frame = Rect(*client["at"], *client["size"])
        visible = frame.clip(output_rect(monitor))
        if visible.width <= 0 or visible.height <= 0:
            raise DesktopError("The window is outside its visible output.")
        return {
            "instance": self.env["HYPRLAND_INSTANCE_SIGNATURE"],
            "window": address,
            "pid": client["pid"],
            "workspace": client["workspace"].get("id"),
            "monitor": monitor["name"],
            "frame": list(frame),
            "visible": list(visible),
        }

    def input(self, *args):
        if not Path(self.env["YDOTOOL_SOCKET"]).is_socket():
            raise DesktopError("ydotool socket unavailable. Check doctor and the configured user service.")
        run(["ydotool", *args], self.env)


def doctor(desktop):
    return {
        "wayland_display": desktop.env["WAYLAND_DISPLAY"],
        "monitors": [monitor["name"] for monitor in desktop.monitors().values()],
        "commands": {name: shutil.which(name) for name in ("hyprctl", "grim", "magick", "tesseract", "ydotool", "wtype")},
        "ydotool_socket": desktop.env["YDOTOOL_SOCKET"],
        "ydotool_socket_present": Path(desktop.env["YDOTOOL_SOCKET"]).is_socket(),
    }


def list_windows(desktop, match):
    monitors = desktop.monitors()
    active = desktop.active()
    return [
        {
            "window": client["address"], "class": client["class"], "title": client["title"][:150],
            "workspace": client["workspace"].get("name"), "focused": active == client["address"],
            "visible": visible_on(client, monitors.get(client["monitor"])),
        }
        for client in desktop.clients()
        if match.casefold() in f'{client["class"]} {client["title"]}'.casefold()
    ]


def focus(desktop, address):
    address = window_address(address)
    if not any(client["address"] == address for client in desktop.clients()):
        raise DesktopError("Window is no longer mapped. List windows again.")
    if desktop.active() != address:
        desktop.dispatch(f'local w = hl.get_window("address:{address}"); if w then hl.dispatch(hl.dsp.focus({{window=w}})) end')
        time.sleep(0.15)
    return desktop.view(address, require_focus=True)


def read_words(image, env):
    data = run(["tesseract", "stdin", "stdout", "--psm", "11", "tsv"], env, data=image)
    words = []
    for line in data.decode(errors="replace").splitlines()[1:]:
        fields = line.split("\t", 11)
        if len(fields) == 12 and fields[0] == "5" and float(fields[10]) >= 30 and fields[11].strip():
            words.append({"text": fields[11], "box": [int(value) for value in fields[6:10]]})
    return {"words": words[:65], "words_truncated": len(words) > 65}


def capture(desktop, args):
    view = desktop.view(args.window)
    region = Rect(*view["visible"])
    if args.region:
        left, top, width, height = args.region
        frame = Rect(*view["frame"])
        crop = Rect(frame.x + left, frame.y + top, width, height)
        if width <= 0 or height <= 0 or crop.clip(region) != crop:
            raise DesktopError("Crop must fit inside the visible part of the window.")
        region = crop
    bounds = f"{region.x},{region.y} {region.width}x{region.height}"
    image = run(["grim", "-s", "1", "-g", bounds, "-t", "png", "-"], desktop.env)
    if desktop.view(args.window) != view:
        raise DesktopError("Window moved during capture. Capture it again.")
    if max(region.width, region.height) > 1200:
        image = run(["magick", "png:-", "-resize", "1200x1200>", "png:-"], desktop.env, data=image)
    if len(image) < 24 or not image.startswith(b"\x89PNG\r\n\x1a\n"):
        raise DesktopError("Capture did not return a PNG.")
    pixels = struct.unpack_from(">II", image, 16)
    ocr = read_words(image, desktop.env) if args.ocr else {}

    temp_root = Path(tempfile.gettempdir()) / "opencode"
    if not temp_root.is_dir() or not os.access(temp_root, os.W_OK):
        temp_root = Path(desktop.env["XDG_RUNTIME_DIR"])
    directory = Path(tempfile.mkdtemp(prefix="computer-use-", dir=temp_root))
    image_path = directory / "window.png"
    snapshot_path = directory / "snapshot.json"
    metadata = {"view": view, "region": list(region), "pixels": list(pixels)}
    image_path.write_bytes(image)
    snapshot_path.write_text(json.dumps(metadata) + "\n", encoding="utf-8")
    return {"image": str(image_path), "snapshot": str(snapshot_path), **metadata, **ocr}


def move_pointer(desktop, x, y):
    start = desktop.query("cursorpos")
    start_x, start_y = int(start.get("x", 0)), int(start.get("y", 0))
    delta_x, delta_y = x - start_x, y - start_y
    distance = math.hypot(delta_x, delta_y)
    if distance < 3:
        desktop.dispatch(f"return hl.dispatch(hl.dsp.cursor.move({{x={x},y={y}}}))")
        return [x, y]

    rng = random.Random()
    steps = max(6, min(36, round(distance / 14) + 6))
    unit_x, unit_y = delta_x / distance, delta_y / distance
    normal_x, normal_y = -unit_y, unit_x
    bend = rng.uniform(-1, 1) * min(distance * 0.06, 18)
    wobble = rng.uniform(0.5, 1.4)
    for index in range(1, steps + 1):
        progress = index / steps
        eased = progress * progress * (3 - 2 * progress)
        arc = math.sin(math.pi * progress) * bend
        decay = (1 - progress) ** 1.5
        next_x = round(start_x + delta_x * eased + normal_x * arc + rng.uniform(-wobble, wobble) * decay)
        next_y = round(start_y + delta_y * eased + normal_y * arc + rng.uniform(-wobble, wobble) * decay)
        desktop.dispatch(f"return hl.dispatch(hl.dsp.cursor.move({{x={next_x},y={next_y}}}))")
        time.sleep(rng.uniform(0.006, 0.013))
    desktop.dispatch(f"return hl.dispatch(hl.dsp.cursor.move({{x={x},y={y}}}))")
    time.sleep(0.04)
    return [x, y]


def point_at(desktop, args):
    snapshot = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    expected = snapshot["view"]
    address = window_address(expected["window"])
    if desktop.view(address, require_focus=True) != expected:
        raise DesktopError("Window geometry, workspace, or session changed. Capture it again.")
    region = Rect(*snapshot["region"])
    image_width, image_height = snapshot["pixels"]
    if not (0 <= args.x < image_width and 0 <= args.y < image_height):
        raise DesktopError("Point lies outside the captured PNG.")
    if region.clip(Rect(*expected["visible"])) != region or min(region.width, region.height) <= 0:
        raise DesktopError("Capture region does not fit the visible window. Capture it again.")
    x = region.x + (2 * args.x + 1) * region.width // (2 * image_width)
    y = region.y + (2 * args.y + 1) * region.height // (2 * image_height)
    move_pointer(desktop, x, y)
    if desktop.view(address, require_focus=True) != expected:
        raise DesktopError("Window changed after moving the pointer. Capture it again.")
    cursor = desktop.query("cursorpos")
    if (cursor.get("x"), cursor.get("y")) != (x, y):
        raise DesktopError(f"Pointer reached ({cursor.get('x')}, {cursor.get('y')}), expected ({x}, {y}). Inspect the screen again.")
    return {"window": address, "cursor": [x, y]}


KEY_CODES = {
    "escape": 1, "backspace": 14, "tab": 15, "enter": 28, "ctrl": 29, "shift": 42,
    "alt": 56, "space": 57, "home": 102, "up": 103, "pageup": 104, "left": 105,
    "right": 106, "end": 107, "down": 108, "pagedown": 109, "delete": 111, "super": 125,
}
for keys, start in (("1234567890", 2), ("qwertyuiop", 16), ("asdfghjkl", 30), ("zxcvbnm", 44)):
    KEY_CODES.update({key: code for code, key in enumerate(keys, start)})


def key_events(chord):
    names = chord.lower().split("+")
    if any(name not in KEY_CODES for name in names) or len(set(names)) != len(names):
        raise DesktopError("Use a key name or chord, such as Escape, Tab, Shift+Tab, or Ctrl+A.")
    codes = [KEY_CODES[name] for name in names]
    return [f"{code}:1" for code in codes] + [f"{code}:0" for code in reversed(codes)]


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("doctor", help="inspect the current desktop and dependencies")
    actions.add_parser("windows", help="list mapped windows").add_argument("--match", default="")
    actions.add_parser("focus", help="focus the exact window address").add_argument("window")
    capture_args = actions.add_parser("capture", help="capture a visible window or crop")
    capture_args.add_argument("window")
    capture_args.add_argument("--region", nargs=4, type=int, metavar=("LEFT", "TOP", "WIDTH", "HEIGHT"))
    capture_args.add_argument("--ocr", action="store_true")

    move_args = actions.add_parser("move", help="glide the pointer to a point in a fresh capture")
    click_args = actions.add_parser("click", help="click a point in a fresh capture")
    scroll_args = actions.add_parser("scroll", help="scroll at a point in a fresh capture")
    for pointer_args in (move_args, click_args, scroll_args):
        pointer_args.add_argument("snapshot")
        pointer_args.add_argument("x", type=int)
        pointer_args.add_argument("y", type=int)
    click_args.add_argument("--button", choices=("left", "right"), default="left")
    scroll_args.add_argument("steps", type=int, help="positive scrolls down, negative up")

    key_args = actions.add_parser("key", help="press a key or chord in the focused window")
    key_args.add_argument("window")
    key_args.add_argument("chord")
    actions.add_parser("text", help="type UTF-8 from stdin into the focused window").add_argument("window")
    return parser.parse_args()


def main():
    args = parse_args()
    desktop = Desktop()
    if args.action == "doctor":
        result = doctor(desktop)
    elif args.action == "windows":
        result = list_windows(desktop, args.match)
    elif args.action == "focus":
        result = focus(desktop, args.window)
    elif args.action == "capture":
        result = capture(desktop, args)
    elif args.action in ("move", "click", "scroll"):
        result = point_at(desktop, args)
        if args.action == "move":
            result["input_sent"] = "move"
        else:
            time.sleep(random.uniform(0.04, 0.09))
            if args.action == "click":
                button = int(args.button == "right")
                hold = random.randint(80, 150)
                desktop.input("click", f"--next-delay={hold}", hex(0x40 + button), hex(0x80 + button))
            else:
                notches = -1 if args.steps > 0 else 1
                for _ in range(abs(args.steps)):
                    desktop.input("mousemove", "--wheel", "--", "0", str(notches))
                    time.sleep(random.uniform(0.03, 0.07))
            result["input_sent"] = args.action
    elif args.action == "key":
        events = key_events(args.chord)
        desktop.view(args.window, require_focus=True)
        desktop.input("key", "--key-delay=30", *events)
        result = {"window": args.window, "input_sent": "key"}
    else:
        if sys.stdin.isatty():
            raise DesktopError("Supply the text on standard input.")
        text = sys.stdin.buffer.read()
        text.decode("utf-8")
        desktop.view(args.window, require_focus=True)
        run(["wtype", "-"], desktop.env, data=text)
        result = {"window": args.window, "input_sent": "text"}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (DesktopError, OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(f"desktop: {error}")
