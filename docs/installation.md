# Marketplace onboarding and troubleshooting

## Installation availability

The distribution channel for new users is a provider-native marketplace plugin.
Version `0.10.0`, the current release, is available from the existing
public repository. It is published by the author; official directory listings
remain pending. Git and HTTPS access to GitHub are needed for these
native Git sources; the provider must already be installed. No manual source
clone, build or Python installation is required to install the plugin.

Choose **New installation** below only for a clean profile. If KKdesign-kit is
already registered, use [Upgrade an existing installation](#upgrade-an-existing-installation).
The following commands use a POSIX shell; keep each `&&` chain intact so a failed
registration cannot be followed by installation from the old source.

## New installation

### Codex

```sh
codex plugin marketplace add https://github.com/keitruong191/KKdesign-kit.git --ref v0.10.0-codex &&
codex plugin add kkdesign-kit@kkdesign-kit-codex
```

This source is pinned to the 0.10.0 release tag, which never moves. Open a new
Codex session after installation.

### Claude Code

```sh
claude plugin marketplace add 'https://github.com/keitruong191/KKdesign-kit.git#v0.10.0-claude' --scope user &&
test "$(git -C "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plugins/marketplaces/kkdesign-kit-marketplace" rev-parse HEAD)" = 4404a763ae7379bc265efaec03d1d2854c721c1d &&
claude plugin install kkdesign-kit@kkdesign-kit-marketplace --scope user
```

Claude rejects raw-SHA refs, so it uses the release tag. The `test` gate must succeed
before installation: a Git error or different HEAD stops the chain. Do not
bypass it or install separately. The expected SHA comes from the
[`v0.10.0` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.10.0). Stop and ask the owner if
that version is missing or the clone differs. [Source provenance](marketplace-sources.md)
explains the pin limits. Open a new Claude Code session after installation.

### Desktop apps

The desktop apps use the same installation as the command line, so run the
block for your provider once in a terminal, then open the app.

- **Codex in the ChatGPT desktop app** (macOS, Windows): Codex now runs inside
  the ChatGPT app. After the Codex block above, open **Plugins**, press the
  refresh button and check that one KKdesign-kit 0.10.0 is listed. Start a new
  chat and use **Try now** or type `$kkdesign-kit:kkdesign-kit`. If two
  KKdesign-kit entries appear, an older registration is still there: follow
  the [Codex upgrade](#codex-upgrade) chain for both names.
- **Claude Desktop, Code tab**: local sessions read the same settings as the
  terminal, so the Claude Code block above makes the kit available there. Open
  a new local session and type `/kkdesign-kit:kkdesign-kit`. The Code tab's
  **+ › Add plugins** browser can also install it once the marketplace is added.
- **Claude Desktop, Cowork and Chat**: these read plugins from your claude.ai
  account (**Customize › Plugins**), not from the terminal install. Chat cannot
  run Setup or helpers because it has no local execution. Cowork is not
  verified yet.

What was measured on each app is in [desktop app checks](verification/desktop-apps.md).

Use the [Codex guide](codex-marketplace.md) or
[Claude Code guide](claude-marketplace.md) for discovery and scope controls.
The [handoff](verification/onboarding.md) tracks remaining authenticated/native
human acceptance. No approved production release or directory listing is implied.

## Upgrade an existing installation

This is an explicit source migration, not a refresh of the old pin: an old
marketplace registration does not automatically select 0.10.0, and `marketplace
upgrade` cannot move an old immutable pin to a different commit. Run every step
in the provider profile that owns the installation. Project design data and
private runtimes are separate from the plugin; do not delete them to change
sources. These commands use built marketplace snapshots, not the repository's
default branch.

### Codex upgrade

1. Review the current inventory and confirm this profile owns the old
   installation:

   ```sh
   codex plugin list --json
   codex plugin marketplace list
   ```

2. Remove the old source and install 0.10.0 as one chain:

   ```sh
   codex plugin remove kkdesign-kit@kkdesign-kit-codex &&
   codex plugin marketplace remove kkdesign-kit-codex &&
   codex plugin marketplace add https://github.com/keitruong191/KKdesign-kit.git --ref v0.10.0-codex &&
   codex plugin add kkdesign-kit@kkdesign-kit-codex
   ```

   If the inventory instead shows `kkdesign-kit@kkdesign-kit-marketplace` and
   no `kkdesign-kit-codex` marketplace, this profile has an older Codex
   registration: the repository was added without `--ref`, so Codex followed
   the default branch and read the Claude catalog. That copy does not update to
   0.10.0, and the step 2 chain fails at its first `remove`. Replace that
   registration instead, as one chain:

   ```sh
   codex plugin remove kkdesign-kit@kkdesign-kit-marketplace &&
   codex plugin marketplace remove kkdesign-kit-marketplace &&
   codex plugin marketplace add https://github.com/keitruong191/KKdesign-kit.git --ref v0.10.0-codex &&
   codex plugin add kkdesign-kit@kkdesign-kit-codex
   ```

   This removes only the Codex registration of that name; a Claude Code
   marketplace with the same name lives in Claude's own settings and is not
   touched. If both names are registered in Codex, remove both plugins and both
   marketplaces before the `add` lines, so Codex never loads two copies:

   ```sh
   codex plugin remove kkdesign-kit@kkdesign-kit-marketplace &&
   codex plugin remove kkdesign-kit@kkdesign-kit-codex &&
   codex plugin marketplace remove kkdesign-kit-marketplace &&
   codex plugin marketplace remove kkdesign-kit-codex &&
   codex plugin marketplace add https://github.com/keitruong191/KKdesign-kit.git --ref v0.10.0-codex &&
   codex plugin add kkdesign-kit@kkdesign-kit-codex
   ```

3. Check that the installed path ends in `kkdesign-kit/0.10.0` and that no
   `kkdesign-kit@kkdesign-kit-marketplace` entry remains in Codex.
4. Enable and start: open a new Codex session (the host controls enable/disable
   settings; see the [Codex guide](codex-marketplace.md#upgrade-an-existing-installation)),
   then choose Setup to verify or reuse the compatible runtime.

### Claude Code upgrade

1. Review the current inventory:

   ```sh
   claude plugin list --json
   claude plugin marketplace list --json
   ```

2. Confirm the scope. **The recipe below is only for a user-scope plugin and
   user-scope marketplace declaration.** If inventory also contains `project`
   or `local` copies, follow the
   [Claude scope guidance](claude-marketplace.md#upgrade-an-existing-installation)
   from each owning project; do not remove all scopes or edit managed settings.
   Plugin scope and marketplace declaration scope can differ.
3. Migrate as one chain. It preserves plugin data with `--keep-data`, checks the
   0.10.0 HEAD before install, and ends **disabled** even if the old version was
   enabled, because a fresh install can enable a previously disabled plugin.
   Keep the final disable step and do not open a new session until it succeeds.

   ```sh
   claude plugin uninstall kkdesign-kit@kkdesign-kit-marketplace --scope user --keep-data &&
   claude plugin marketplace remove kkdesign-kit-marketplace --scope user &&
   claude plugin marketplace add 'https://github.com/keitruong191/KKdesign-kit.git#v0.10.0-claude' --scope user &&
   test "$(git -C "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plugins/marketplaces/kkdesign-kit-marketplace" rev-parse HEAD)" = 4404a763ae7379bc265efaec03d1d2854c721c1d &&
   claude plugin install kkdesign-kit@kkdesign-kit-marketplace --scope user &&
   claude plugin disable kkdesign-kit@kkdesign-kit-marketplace --scope user
   ```

4. Check `claude plugin list --json` for user-scope `0.10.0` with
   `enabled: false`.
5. Enable it when you want to use it, then open a new session and choose Setup
   to verify or reuse the compatible runtime:

   ```sh
   claude plugin enable kkdesign-kit@kkdesign-kit-marketplace --scope user
   ```

If `marketplace add` reports a different source or an `extraKnownMarketplaces`
source mismatch, **stop**. The old registration remains; running install
separately can install the old version again. Do not use same-source refresh as a source
migration or delete provider caches by hand. A new plugin installation is not
runtime download consent. Existing standalone users should use
[Setup's consented migration flow](../references/setup.md), not reinstall
standalone as an onboarding fallback.

## Pins and provenance

Each release has three tags that never move, created by the owner-approved
`Marketplace release tags` workflow ([details](marketplace-sources.md#release-tags)):

| Tag | `0.10.0` commit |
| --- | --- |
| `v0.10.0` (source) | `bd6f55875a4616ec34c178289b1eda72668e49fa` |
| `v0.10.0-claude` | `4404a763ae7379bc265efaec03d1d2854c721c1d` |
| `v0.10.0-codex` | `c9c2f20ae474a8b632f7fe142ab3b9319e534ef1` |

The [`v0.10.0` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.10.0) lists the same commits and is
authoritative if a copied page differs. Claude Code accepts a tag as `#ref` and
Codex accepts one as `--ref`. A tag that does not exist means the release is not
published: stop rather than substitute a branch. `0.5.0a3` and earlier have no
tags; their commits are in the
[`keitruong191`-authored PR #27 description](https://github.com/keitruong191/KKdesign-kit/pull/27).
See [source provenance and pin limits](marketplace-sources.md) for details.

## In the installed agent

1. In the provider's native plugin browser, select the review marketplace,
   KKdesign-kit version and intended scope, or use the commands above. Install
   using that provider's controls and reopen the session when required.
2. Open `$kkdesign-kit:kkdesign-kit` in Codex or
   `/kkdesign-kit:kkdesign-kit` in Claude Code. The namespaced skill was observed
   in native discovery; authenticated menu rendering remains pending. The menu
   includes Setup and reads instructions without Python or runtime provisioning.
3. Choose the corresponding `Setup` command and your product project. The agent
   checks the environment and distinguishes plugin loaded, runtime/helpers
   readiness and external design-tool connection. If acquisition is needed it
   explains what will be downloaded, the exact private user cache, network/write
   access and execution, then waits for your permission. Declining stops it.
4. Setup prepares pinned Python and dependencies internally, or verifies and
   reuses compatible caches. No Python installation, terminal runtime commands,
   environment activation or system settings changes are user steps. Only actual
   helper validation allows a ready result. See [measured platform limits](compatibility.md).
5. Choose `$kkdesign-kit:kkdesign-kit init` or
   `/kkdesign-kit:kkdesign-kit init`. Give the agent the selected project and
   [source configuration](source-adapters.md). Review the staged plan before
   authorizing apply. Then choose a design/review workflow. Connect and authorize
   external design tools separately when the workflow needs them.

## When something stops

| What you see | Next action |
| --- | --- |
| Marketplace/version cannot be found | Check the exact provider source/ref above, GitHub access and installed provider version; report a redacted error and the expected snapshot from the provenance record. Do not substitute the default branch. |
| Marketplace already added from a different source / source does not match `extraKnownMarketplaces` | Stop before install. Use the explicit upgrade recipe in this profile and inspect Claude's plugin/declaration scopes; the failed registration leaves the old source selected. |
| Skill/menu missing or multiple copies | Check the provider's installed/enabled inventory and selected scope, then open a fresh session. Give Setup the selected project so it can inspect user, project and ancestor duplicates. |
| Consent declined or cancelled | Stop; no new runtime should be downloaded or executed. Choose Setup later if you decide to grant the disclosed permission. |
| No local executor or host blocks execution | Use an authorized local provider surface or ask your administrator for an approved environment. Do not disable policy or change security settings. |
| Download/package-index/network failure | Restore approved network/proxy access with your administrator, then retry Setup after resolving the cause. Do not switch installation channels. |
| User cache cannot be written | Ask for writable storage owned by your user and report the redacted diagnostic. Do not use sudo/admin or change system Python/PATH. |
| Runtime missing, changed, incompatible or unowned | Stop helper execution and choose Setup for diagnosis. A missing compatible cache needs fresh consent; suspicious existing caches need owner inspection and are preserved. Never trust a project-provided executable or delete unknown folders. |
| Duplicate standalone installation | Setup lists verifiable ownership, locations and versions. Intact managed copies need separate migration consent for every copy; modified/unmanaged copies remain untouched for owner inspection. Refusal preserves them. Restart the provider after completed migration. |
| Busy/interrupted operation | Preserve locks, caches, copies and migration archives for owner inspection; do not delete a lock while an owner may be active. |
| Helpers ready, design tools unavailable | Connect/authenticate the design tool separately and grant only the needed project access. Runtime checks do not prove live rendering or human approval. |

Report the plugin version/revision, provider version/surface, OS/CPU, step and
redacted error code using the [feedback template](verification/onboarding.md#feedback-record).
Do not send tokens, private source IDs, personal paths, customer data or raw logs.

## Updates and removal

Use the provider's native update, enable/disable and uninstall controls in the
provider guide. After an update and required restart, choose Setup to recheck
compatibility. Matching requirements/runtime contracts reuse verified caches;
changes request consent for a separate cache. Install/update/enable never grants
that consent. Uninstall preserves project design data, lessons, task history and
private shared runtime/bootstrap caches; provider cache retention is host-owned.
Reinstall checks those caches again rather than trusting directory existence.

Existing standalone maintenance is documented separately in
[historical maintenance](legacy-maintenance.md). It does not manage native plugins.
