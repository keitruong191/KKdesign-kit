# Desktop apps: Claude Desktop and Codex in the ChatGPT app

Checked 2026-12-14 on two Apple Silicon Macs with KKdesign-kit 0.8.0, installed
with the release commands in [installation](../installation.md). Both Macs had
an older kit (0.5.0a3 or 0.6.0) and were upgraded with the documented chains.

| Mac | macOS | Claude Code CLI | Codex CLI | ChatGPT app |
|---|---|---|---|---|
| A | 26.7.3 | 2.1.323 | 0.164.0 | 26.1103.60933 |
| B | 26.5 | 2.1.332 | 0.174.0 | not recorded |

## Codex in the ChatGPT desktop app

Codex now runs inside the ChatGPT desktop app; there is no separate Codex app.

| Check | Observed on Mac B | Result |
|---|---|---|
| App sees the CLI install | After `codex plugin marketplace add … --ref v0.8.0-codex` and `codex plugin add`, **Plugins** (refresh button) lists one KKdesign-kit, version 0.8.0, 1 skill, category Productivity, with the two default prompts | Met |
| Old registration shows as a duplicate | Before the upgrade the app listed two 0.6.0 entries: `kkdesign-kit@kkdesign-kit-codex` and `kkdesign-kit@kkdesign-kit-marketplace` (the old repo-added-without-`--ref` registration). After the "both names registered" upgrade chain only one remained | Met; the upgrade chain is required |
| Menu renders in a chat | **Try now › Show the KKdesign-kit command menu** started a local chat that rendered the command table (Setup, init, refresh, screens, doctor, learn, package) | Met |
| Read-only doctor | `doctor` reported plugin loaded, version 0.8.0, runtime ready (the existing contract-1 runtime was reused), project kit not initialized; nothing installed | Met |
| App installs from a GitHub URL by itself | Not tried; OpenAI documents marketplaces as files on disk or admin-synced repos | Not covered |

The CLI and the app share `~/.codex`: the plugin cache in
`~/.codex/plugins/cache/kkdesign-kit-codex/kkdesign-kit/0.8.0` and the
`[marketplaces.kkdesign-kit-codex]` and `[plugins."kkdesign-kit@kkdesign-kit-codex"]`
entries in `~/.codex/config.toml`.

## Claude Desktop

| Surface | What was checked | Result |
|---|---|---|
| Code tab (local session) | On Mac B, after the CLI install, `/kkdesign-kit:kkdesign-kit` in a local Code-tab session rendered the full 0.8.0 command menu (Setup, init, refresh, screens, design, review, prototype, doctor, learn, package) and reported plugin loaded, runtime not checked. Anthropic documents that the terminal, the desktop app's local sessions and VS Code share settings | Met |
| Cowork | Skills load in Cowork; local commands run when the Cowork session runs on the computer. Plugins are added per claude.ai account in **Customize › Plugins** | Not covered |
| Chat (claude.ai, desktop, mobile) | Skills load, but chat has no local execution, so Setup and helpers cannot run | Not supported for helper workflows |

Source: [plugin support across platforms](https://claude.com/docs/plugins/platform-support)
and [install plugins](https://code.claude.com/docs/en/plugins/install).

## Not covered

Claude Desktop Cowork and Chat, the Code tab's **+ › Add plugins** browser, Codex on Windows,
Codex IDE extensions, Intel Macs, and running Setup to completion in either app.
