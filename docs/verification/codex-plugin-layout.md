# Codex plugin descriptor layout

Plan item 6.5: which descriptor layout the Codex CLI reads.

Checked 2026-12-13 with Codex CLI 0.177.4 on Linux x86_64, using
`scripts/smoke_codex_plugin_layout.py --compare-root-manifest` in a disposable
`CODEX_HOME`. No authentication, no model call.

| Layout | Install directory | Version read | Interface read | Keywords | Skill discovered |
|---|---|---|---|---|---|
| Shipped: `.codex-plugin/plugin.json` | `kkdesign-kit/0.6.0a1` | yes | all fields set | yes | yes |
| Root `plugin.json` + `extensions.com.openai` only | `kkdesign-kit/local` | no | only the catalog `category` | no | yes |

Interface fields were read back through the app server `plugin/read` request;
skill discovery was checked in `codex debug prompt-input`. Adding a root
`plugin.json` beside the `.codex-plugin/` file did not change what was read.

Decision: keep `.codex-plugin/plugin.json`. The OpenAI
[plugin build guide](https://developers.openai.com/codex/plugins/build/)
describes the root file as canonical and the `.codex-plugin/` file as a
supported fallback, so the shipped layout follows both the docs and the CLI.
Rerun the probe on a newer CLI before switching.

Not covered: the Codex desktop app, IDE extensions, and authenticated sessions.
