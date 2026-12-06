# Native desktop: Linux / Hyprland

Use `scripts/desktop.py` when the app is native or you need the user's normal browser directly. Resolve the script relative to the base directory shown by the `skill` tool. For the standard global install:

```sh
desktop="$HOME/.agents/skills/computer-use/scripts/desktop.py"
python3 "$desktop" doctor
```

The helper uses Python 3, Hyprland's Lua dispatch (`hyprctl repl`), and `grim` for Wayland captures. It was tested on Hyprland 0.57. `magick` (ImageMagick 7) resizes captures larger than 1,200 pixels on either side; `tesseract` with English language data supplies optional OCR. Mouse and key actions use a working `ydotoold` user socket. If your distribution provides `ydotool.service` and it is already configured for the user, start it with `systemctl --user start ydotool.service` when needed. For a custom socket, set `YDOTOOL_SOCKET`. Text entry uses `wtype` and requires the compositor's Wayland virtual-keyboard protocol. The helper makes no system or permission changes.

The shell must run on the user's desktop machine, as the logged-in user. The helper finds the active Hyprland instance from `hyprctl instances`; set `HYPRLAND_INSTANCE_SIGNATURE` explicitly if more than one instance is running. A locked screen or unavailable display requires the user to return to the session.

## Open or find the app

List existing windows with `windows --match NAME` before opening a duplicate. For installed apps, find the registered launcher (for example, `gio mime x-scheme-handler/mailto` can identify the configured mail client). Use `gtk-launch APP_ID` or `gio launch /path/to/verified.desktop`. For a known web address, use `xdg-open 'https://…'` to open it in the default browser. Then list windows again. If a shell lacks the desktop launch environment, an existing graphical systemd user session can launch an app with `systemd-run --user --collect --property=ExitType=cgroup gtk-launch APP_ID` instead.

## Capture and interact

```sh
python3 "$desktop" windows --match 'Settings'
python3 "$desktop" focus 0x1234
python3 "$desktop" capture 0x1234 --ocr
```

Replace `0x1234` with the exact window address from `windows`. Use `focus` only when the task needs it; capture itself does not steal focus. A capture returns the PNG file in `image` and the accompanying JSON file in `snapshot`. Read the PNG with the image-reading tool when needed. With `--ocr`, each word has a `box` of `[x, y, width, height]` in **PNG pixels**, even when the display is scaled. OCR can miss labels; check the image when uncertain. For a tighter crop, add `--region LEFT TOP WIDTH HEIGHT`, in logical pixels relative to the window's top-left. Capture shows the window's region on its assigned monitor, including anything covering it. Use a dialog's own window address if it appears separately in `windows`.

```sh
python3 "$desktop" move /path/from/capture/snapshot.json 210 85
python3 "$desktop" click /path/from/capture/snapshot.json 210 85
python3 "$desktop" scroll /path/from/new/capture/snapshot.json 210 85 3
python3 "$desktop" key 0x1234 Shift+Tab
printf '%s' 'Example text' | python3 "$desktop" text 0x1234
```

For move, click or scroll, use coordinates in the latest PNG, measured from its top-left. The pointer glides there with eased acceleration, a slight arc and jitter, then settles; clicks use a short human-length press, and scrolling is sent one wheel notch at a time. The helper still checks the window, workspace, geometry, focus, and actual pointer position. If something moved or focus changed, read the screen again. Positive scroll steps move the wheel down; scroll settings can reverse the on-screen direction. Use `--button right` for a context click. `move` only hovers. `key` accepts names such as `Tab`, `Escape`, `Enter`, `Down`, `PageDown`, or a chord such as `Ctrl+A`; letter keys use their physical positions on a US layout. `text` reads UTF-8 from standard input without replacing the clipboard. Focus and verify the intended text field first. Only send line breaks to a multiline editor, because some single-line fields treat Enter as submit.

Capture again after each meaningful action and check the new state. A matching window and successful input do not tell you whether a button was covered, clicked, or accepted. If a pane ignores the wheel, try clicking its scrollbar or focusing the pane and using `PageDown` or `PageUp`. Keep captures scoped to the app, and remove the helper's temporary images and snapshot files when no longer needed. If native typing is unavailable or the app rejects it, use a working browser interface for the same task if available, or report the blocker.
