# Computer Use for OpenCode

An OpenCode skill for using browser and native app interfaces. It combines OpenCode's browser tools with a small Linux/Hyprland helper for window capture, OCR, and mouse and keyboard input.

Copy this entire `computer-use` directory into `~/.agents/skills/` to use it globally, or into `.opencode/skills/` in a project. OpenCode V2 discovers either location. To invoke it explicitly, use `@computer-use` in a prompt:

- `@computer-use Open my webmail and draft a reply to the latest message in the invoice thread.`
- `@computer-use Run the app locally and test the settings save flow through the UI.`
- `@computer-use Open the transit website and check the next train to Fremantle.`

Use the connected `browse` extension for sites in your regular Chrome-family browser profile, or OpenCode's in-app browser for other web tasks. The bundled helper can also operate your regular browser or native apps in an active **Linux/Hyprland** session. See [the Hyprland guide](references/hyprland.md) for commands and dependencies.
