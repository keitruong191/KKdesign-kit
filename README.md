# KKdesign-kit

Design and prototype with your project's design system, in Codex or Claude Code.

Give your agent the product context and design-system sources. Use KKdesign-kit
to design a feature, review an existing flow, or create an interactive demo in
Figma, HTML or React. Keep decisions, feedback and evidence with the project.

- **Start from your DS.** Use the project's components, tokens and references.
- **Demo a feature in context.** Turn a PM/PO brief into a scoped prototype that
  feels like part of the existing product, with simulated behavior labeled.
- **Keep the work reviewable.** Retain source decisions, task history, checks
  and lessons instead of relying on the chat alone.

[Install](#install) · [First project](#first-project) · [Commands](#commands) · [Common questions](#common-questions) · [Changelog](CHANGELOG.md)

## Install

Current version: `0.6.0`, the first stable release. You need
Claude Code or Codex, Git and HTTPS access to GitHub. Copy the block for your
provider into a terminal and run it as one piece; no clone or build is needed.

**Claude Code**

```sh
claude plugin marketplace add 'https://github.com/keitruong191/KKdesign-kit.git#v0.6.0-claude' --scope user &&
test "$(git -C "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plugins/marketplaces/kkdesign-kit-marketplace" rev-parse HEAD)" = 6c7a3c6832d55a14bbd4e24a56fc347ab67553b7 &&
claude plugin install kkdesign-kit@kkdesign-kit-marketplace --scope user
```

**Codex**

```sh
codex plugin marketplace add https://github.com/keitruong191/KKdesign-kit.git --ref v0.6.0-codex &&
codex plugin add kkdesign-kit@kkdesign-kit-codex
```

Then open a new session. If a command fails, stop: do not run the last line on
its own. A message that the marketplace was already added from a different
source means an older version is installed; follow the numbered
[upgrade steps](docs/installation.md#upgrade-an-existing-installation) instead.
Pins, checksums, scopes and troubleshooting are in
[installation guidance](docs/installation.md).

These commands use the release tags `v0.6.0-claude` and `v0.6.0-codex`,
which never move. The Claude line also checks the cloned commit against the one
listed on the [GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.6.0).

## First project

Open the skill menu in your installed provider session:

| Codex | Claude Code |
| --- | --- |
| `$kkdesign-kit:kkdesign-kit` | `/kkdesign-kit:kkdesign-kit` |

Then work through these steps with the agent:

1. **Run `Setup`.** It explains any downloads, cache location and permissions,
   asks for consent, and prepares or checks the helper runtime. You do not need
   to install Python or activate an environment yourself. Installing the plugin
   or opening its menu does not authorize a runtime download.
2. **Run `init`.** Choose the product folder, platform and design-system sources.
   Provide a `sources.json`, or ask the agent to prepare one using the
   [local, Git or Figma source formats](docs/source-adapters.md). Review the
   staged project plan before allowing apply.
3. **Choose the work.** Ask for `design`, `review` or an explicit `prototype`.
   Live design tools need their own connection and permissions, separately from
   Setup. Refresh the project when its sources change.

For example, after initialization, select `prototype` and ask:

> Create a local HTML prototype of the invite-a-teammate flow using this
> project's design system. Cover success, invalid email, retry and cancel.
> Use synthetic data and label simulated behavior. Do not call real APIs.

Choose Figma, HTML or React in the brief. If the target is unclear, the agent
asks; there is no default renderer or `--target` flag. Design and review do not
add prototype interactions unless you request them.

## How it works

1. **Read the project.** Use its product context, platform/profile, design-system
   sources and applicable lessons.
2. **Agree on the scope.** Record the feature, flows, states, acceptance criteria,
   source choices and open questions before changing artifacts.
3. **Design or build the demo.** Reuse suitable DS code, or recreate from the
   declared tokens/specs and record the gaps. A browser demo keeps the product's
   platform/profile; it does not turn an iOS project into a web product.
4. **Check and hand off.** Inspect the actual destination and exercise agreed
   scenarios. Include run/demo instructions, observations and remaining gaps.
   A valid saved record alone does not prove rendered quality or playable flows.

HTML prototypes open locally without Node or a CDN. React prototypes need a
working project runtime and DS implementation; reuse its package manager and
lockfile, and ask permission before adding dependencies. Browser verification
needs browser capability. Missing capability blocks the dependent work rather
than silently switching targets. Creating a prototype does not authorize
publishing or sharing it.

Follow the [prototype workflow](references/prototype.md) or the
[HTML/React guide](references/prototype-web.md) for planning and handoff details.

## Commands

<details>
<summary>All commands and guides</summary>

Choose these from the skill menu or invoke them through your provider's
namespaced skill command.

| Command | Use it to | Guide |
| --- | --- | --- |
| `Setup` | Prepare, check or reuse the private helper runtime with consent. | [Setup](references/setup.md) |
| `init` | Connect DS sources and stage the project-kit plan. | [Project setup](references/project-kit.md) |
| `refresh` | Stage source updates while preserving project history. | [Project setup](references/project-kit.md) |
| `design` | Execute an agreed design task with authorized tools and inspect the result. | [Design](references/design.md) |
| `review` | Report UX, visual and DS findings; edit only when requested. | [Review](references/review.md) |
| `prototype` | Create or change an explicitly requested Figma, HTML or React prototype. | [Prototype](references/prototype.md) |
| `doctor` | Check what is ready and what is missing, without installing anything. | [Doctor](references/doctor.md) |
| `learn` | Capture feedback and evidence-backed lessons without rewriting history. | [Learning](references/learn.md) |
| `package` | Maintainer only: build a portable skill ZIP with a manifest and checksums (not an install channel). | [Packaging](references/packaging.md) |

</details>

## Common questions

**Do I need Figma?**  
Only for work that uses Figma as a source or destination. Local HTML demos do
not require it. Figma canvas changes and preview checks need separately
authorized tools and an authenticated session.

**Is a prototype a production app?**  
It demonstrates the agreed feature with synthetic data and scoped interactions.
Real business APIs, authentication and production storage are not default
prototype scope. Label simulated validation, loading, errors and timing. Human
design approval remains separate from automated checks.

**Where does my project data go?**  
In the selected product project: `PRODUCT.md` and `DESIGN.md` hold context;
`design/` holds sources, profiles, lessons, tasks and evidence;
`.kkdesign-kit/project/` holds staged plans and recovery state. HTML/React
artifacts live in `design/prototypes/<taskId>`, separate from task/evidence
records. Refresh preserves existing project history. See
[project lifecycle and recovery](docs/project-kits.md).

**What has been verified?**  
Native CLI checks on macOS ARM64 covered fresh public installs, discovery,
Setup/helpers and explicit a1-to-a2 migration for both providers, including
runtime reuse and project-data preservation. The current 0.6.0 snapshots
were rebuilt deterministically, and a fresh native install and discovery from
the 0.6.0 tags succeeded in clean Linux profiles (Codex CLI 0.177.4, Claude
Code 2.1.346); 0.6.0 Setup and 0.6.0a2-to-0.6.0 migration have not been measured yet. Authenticated agent/non-dev
observation, browser/Figma acceptance, human approval and unmeasured native
platforms remain separate. See the [support matrix](docs/compatibility.md) and
[publication verification record](docs/verification/marketplace-sources.md).

**Do I need Hoangsa, Impeccable or hooks?**  
No local Hoangsa or Impeccable installation is required. The review guidance and
[upstream attribution/licenses](docs/review-attribution.md) are bundled.
Installation does not enable hooks or configure external tools. An optional
[conformance hook](references/conformance.md#optional-hook-off-by-default) can be
added by hand.

## More documentation

- [Installation and troubleshooting](docs/installation.md)
- [Source adapters](docs/source-adapters.md) and [profile provenance](docs/product-profiles.md)
- [Saved data contracts](docs/contracts.md) and [trusted helper entrypoints](references/helpers.md)
- [Maintainer acceptance and marketplace handoff](docs/verification/onboarding.md)

<details>
<summary>Contributing and source-package checks</summary>

Use Python 3.9+ and an environment containing `requirements.txt`. These commands
are for repository development, not plugin onboarding. The source checkout also
carries a plugin descriptor; its launcher still requires a verified private
Setup runtime. Direct maintainer script checks are not a plugin Setup fallback.

```sh
python3 -m venv "$HOME/.venvs/kkdesign-dev"
"$HOME/.venvs/kkdesign-dev/bin/python" -m pip install -r requirements.txt
"$HOME/.venvs/kkdesign-dev/bin/python" -B -m unittest discover -s tests -v
"$HOME/.venvs/kkdesign-dev/bin/python" -B scripts/materialize_example.py --output ../kkdesign-example
"$HOME/.venvs/kkdesign-dev/bin/python" -B scripts/kkdesign_core.py validate --design ../kkdesign-example/design
```

Choose an unused example-output directory. The example checks offline contract
integrity, not live design-tool behavior or approval.

For a source-package smoke, choose fresh output and extraction paths:

```sh
python3 -I -B scripts/kkdesign_install.py package --output ../kkdesign-kit-0.6.0.zip
python3 -m zipfile -e ../kkdesign-kit-0.6.0.zip ../kkdesign-kit-extracted
python3 -I -B ../kkdesign-kit-extracted/kkdesign-kit/scripts/kkdesign_install.py verify --source ../kkdesign-kit-extracted/kkdesign-kit
```

These commands build and inspect a source artifact; they do not install a plugin,
authenticate the publisher or authorize publication. Use the
[marketplace handoff](docs/verification/onboarding.md) for native builders and
installed-package smoke. Published 0.6.0 snapshots remain frozen at their recorded
canonical build commit; do not rebuild/re-publish them from later source edits.

Packaging collects reusable skill resources, not the surrounding product project,
and uploads nothing. Keep private source captures, credentials, product profiles
and task evidence outside the public checkout and its resource folders.

</details>
