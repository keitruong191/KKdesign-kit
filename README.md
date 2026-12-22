# KKdesign-kit

Hand product design to your agent, and keep it consistent with your design system.

KKdesign-kit teaches Codex and Claude Code how your product is built: its
design-system components and tokens, and the flows and screens that already
exist in your design file. Ask for a change in plain words; the agent finds the
right place, designs it from your DS and checks the result before handing it back.

- **Designs from your DS.** Uses the project's components, tokens and
  references in Figma, HTML or React, and records any gap instead of inventing.
- **Knows your existing flows.** An optional screen index maps the flows and
  screens in your Figma file, so "the login flow" means something to the agent.
- **Checks its own work.** A conformance check flags raw colors, off-scale
  spacing and non-DS components; decisions, evidence and lessons stay with the project.

![The agent finds the login flow, spots the missing Loading and Locked states, adds them from DS components and checks the result](docs/assets/login-states-demo.gif)

<sub>Illustration with synthetic data, not a recording.</sub>

[What's new](#whats-new-in-0100) · [What you can ask](#what-you-can-ask) · [Install](#install) · [First project](#first-project) · [Commands](#commands) · [Roadmap](#roadmap) · [Changelog](CHANGELOG.md)

## What's new in 0.10.0

Big reviews and prototypes can now be split across helper agents that run at
the same time:

- **A reviewer per slice.** `kk-reviewer` reviews one flow, platform or lens
  and cannot edit. The main agent merges every reviewer's findings into one
  report; anything a reviewer could not check is "not assessed", never a pass.
- **A designer per flow.** In an HTML or React prototype, `kk-designer` builds
  one flow and touches only the files it was given. Shared parts stay with the
  main agent.
- **It asks first.** Each helper costs tokens, so the agent suggests a split
  only for large jobs and waits for your yes.
- **Codex too.** The same agents come as templates to copy into
  `.codex/agents/`. See the [parallel agents guide](references/parallel.md).

Parallel editing of Figma is not supported yet. The main agent stays the only
one that writes task records, evidence and shared files.

Earlier: [0.9.3](CHANGELOG.md#093--a-drift-report-that-fits-real-apps)
made the drift report fit real apps. Full history in the
[changelog](CHANGELOG.md).

## What you can ask

Open the skill menu (see [First project](#first-project)), pick a command and
ask in plain words. For example:

| Ask | What happens |
| --- | --- |
| *"Add the missing states to the login flow."* | `design` finds the flow in the screen index, lists the states it lacks, confirms with you, then adds screens from DS components. |
| *"Review this Figma link against our design system."* | `review` reports UX, accessibility and DS findings without editing. Works without Setup or `init`. |
| *"Create an HTML prototype of the invite-a-teammate flow. Cover success, invalid email, retry and cancel."* | `prototype` builds an offline demo with synthetic data and labels simulated behavior. |
| *"Check `src/` for colors and spacing that are not in our tokens."* | `kkdesign_conform` lists raw colors, off-palette colors, off-scale spacing and non-DS imports, as text, JSON or SARIF. |
| *"We have no design system. Start from shadcn/ui with our brand color #2457A6."* | Lists the files, licenses and size first, downloads them from the original source after your yes, then puts your color into the foundation and shows a preview. |
| *"Our DS package was updated. Refresh the project."* | `refresh` shows what changed and which tasks and screens it affects before applying. |

## Install


Current version: `0.10.0`, the current release. You need
Claude Code or Codex, Git and HTTPS access to GitHub. Copy the block for your
provider into a terminal and run it as one piece; no clone or build is needed.

**Claude Code**

```sh
claude plugin marketplace add 'https://github.com/keitruong191/KKdesign-kit.git#v0.10.0-claude' --scope user &&
test "$(git -C "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plugins/marketplaces/kkdesign-kit-marketplace" rev-parse HEAD)" = 4404a763ae7379bc265efaec03d1d2854c721c1d &&
claude plugin install kkdesign-kit@kkdesign-kit-marketplace --scope user
```

**Codex**

```sh
codex plugin marketplace add https://github.com/keitruong191/KKdesign-kit.git --ref v0.10.0-codex &&
codex plugin add kkdesign-kit@kkdesign-kit-codex
```

Then open a new session. The desktop apps use this same install: Claude
Desktop's Code tab and Codex in the ChatGPT app pick it up after a restart
(see [desktop apps](docs/installation.md#desktop-apps)). If a command fails, stop: do not run the last line on
its own. A message that the marketplace was already added from a different
source means an older version is installed; follow the numbered
[upgrade steps](docs/installation.md#upgrade-an-existing-installation) instead.
Pins, checksums, scopes and troubleshooting are in
[installation guidance](docs/installation.md).

These commands use the release tags `v0.10.0-claude` and `v0.10.0-codex`,
which never move. The Claude line also checks the cloned commit against the one
listed on the [GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.10.0).

## First project

Open the skill menu in your installed provider session:

| Codex | Claude Code |
| --- | --- |
| `$kkdesign-kit:kkdesign-kit` | `/kkdesign-kit:kkdesign-kit` |

**Quick start, no setup.** A quick `review` of a screenshot, Figma link or URL,
and a quick HTML prototype, work right away without Setup or `init`.

**Full project.** For work that should follow your DS and remember decisions:

1. **Run `Setup`.** It explains any downloads, cache location and permissions,
   asks for consent, and prepares or checks the helper runtime. You do not need
   to install Python or activate an environment yourself. Installing the plugin
   or opening its menu does not authorize a runtime download.
2. **Run `init`.** Choose the product folder, platform and design-system sources.
   With no design system yet, you can [start from shadcn/ui](references/design-systems.md).
   Provide a `sources.json`, or ask the agent to prepare one using the
   [local, Git or Figma source formats](docs/source-adapters.md). Review the
   staged project plan before allowing apply.
3. **Index your screens (optional).** `init` asks once whether to index the
   flows and screens of your design file. You can also run `screens` any time
   later. Without an index the agent searches the file on each task.
4. **Choose the work.** Ask for `design`, `review` or an explicit `prototype`.
   Live design tools need their own connection and permissions, separately from
   Setup. Run `refresh` when your sources change.

Choose Figma, HTML or React in the brief. If the target is unclear, the agent
asks; there is no default renderer or `--target` flag. Design and review do not
add prototype interactions unless you request them. `doctor` reports what is
ready and what is missing at any time.

## How it works

1. **Read the project.** Product context, platform/profile, design-system
   sources and applicable lessons.
2. **Find the flow.** Locate the flow and its reference screens from the screen
   index, or from the links you give; read each one live before using it.
3. **Agree on the scope.** Record the feature, states, acceptance criteria,
   source choices and open questions before changing anything.
4. **Design or build the demo.** Reuse suitable DS components, or recreate from
   the declared tokens/specs and record the gaps. A browser demo keeps the
   product's platform; it does not turn an iOS project into a web product.
5. **Check and hand off.** Inspect the real result, run the conformance check
   on UI code, exercise the agreed scenarios and re-index new screens. A valid
   saved record alone does not prove rendered quality or playable flows.

HTML prototypes open locally without Node or a CDN. React prototypes need a
working project runtime and DS implementation; the agent asks before adding
dependencies. Missing capability blocks the dependent work rather than
silently switching targets. Creating a prototype does not authorize publishing
or sharing it. Details: [prototype workflow](references/prototype.md),
[HTML/React guide](references/prototype-web.md),
[screen index](references/figma-tools.md#indexing-screens-and-flows) and
[conformance check](references/conformance.md).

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
| `design system` | Start from shadcn/ui with your brand color; recolor it or fetch more components later. | [Design systems](references/design-systems.md) |
| `screens` | Index the design file's flows and screens; find a flow, the states it lacks and where a new screen goes. | [Screen index](references/figma-tools.md#indexing-screens-and-flows) |
| `design` | Execute an agreed design task with authorized tools and inspect the result. | [Design](references/design.md) |
| `review` | Report UX, visual, accessibility and DS findings; edit only when requested. | [Review](references/review.md) |
| `prototype` | Create or change an explicitly requested Figma, HTML or React prototype. | [Prototype](references/prototype.md) |
| `doctor` | Check what is ready and what is missing, without installing anything. | [Doctor](references/doctor.md) |
| `learn` | Capture feedback and evidence-backed lessons without rewriting history. | [Learning](references/learn.md) |
| `package` | Maintainer only: build a portable skill ZIP with a manifest and checksums (not an install channel). | [Packaging](references/packaging.md) |

The conformance check runs as the `kkdesign_conform` helper; an
[optional hook](references/conformance.md#optional-hook-off-by-default) can run
it after each UI edit. It is off by default and added only when you ask.

</details>

## Roadmap

Planned, in rough order. Nothing here is released yet.

- **More ready-made design systems.** shadcn/ui is the first one you can start
  from. Next: moving the parts you choose into Figma, then more systems.
- **More design tools.** Bring the same DS-consistent design and screen index
  to tools beyond Figma, starting with Pencil.dev.

Ideas and requests are welcome in [issues](https://github.com/keitruong191/KKdesign-kit/issues).

## Common questions

**Do I need Figma?**  
Only for work that uses Figma as a source or destination, and for the screen
index. Local HTML demos do not require it. Figma canvas changes and preview
checks need separately authorized tools and an authenticated session.

**Is a prototype a production app?**  
No. It demonstrates the agreed feature with synthetic data and scoped
interactions, with simulated validation, loading, errors and timing labeled.
Real business APIs, authentication and production storage are out of scope.
Human design approval remains separate from automated checks.

**Where does my project data go?**  
In the selected product project: `PRODUCT.md` and `DESIGN.md` hold context;
`design/` holds sources, the screen index, profiles, lessons, tasks and
evidence; `.kkdesign-kit/project/` holds staged plans and recovery state.
HTML/React artifacts live in `design/prototypes/<taskId>`. Refresh preserves
existing project history. See [project lifecycle and recovery](docs/project-kits.md).

**Does it install hooks or other tools?**  
No. Installation enables no hooks and configures no external tools. The review
guidance and its [upstream attribution/licenses](docs/review-attribution.md)
are bundled, so nothing else needs installing.

**Which platforms are tested?**  
See the [support matrix](docs/compatibility.md) for what has been measured on
each OS and provider.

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
python3 -I -B scripts/kkdesign_install.py package --output ../kkdesign-kit-0.10.0.zip
python3 -m zipfile -e ../kkdesign-kit-0.10.0.zip ../kkdesign-kit-extracted
python3 -I -B ../kkdesign-kit-extracted/kkdesign-kit/scripts/kkdesign_install.py verify --source ../kkdesign-kit-extracted/kkdesign-kit
```

These commands build and inspect a source artifact; they do not install a plugin,
authenticate the publisher or authorize publication. Use the
[marketplace handoff](docs/verification/onboarding.md) for native builders and
installed-package smoke. Published 0.10.0 snapshots remain frozen at their recorded
canonical build commit; do not rebuild/re-publish them from later source edits.

Packaging collects reusable skill resources, not the surrounding product project,
and uploads nothing. Keep private source captures, credentials, product profiles
and task evidence outside the public checkout and its resource folders.

</details>
