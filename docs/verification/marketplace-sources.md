# Marketplace source verification

## 0.10.0 — parallel agents, 2026-12-18

Feature release for plan item 6.10 (PR #71: `kk-reviewer`, `kk-designer`,
Codex agent templates, parallel agents guide); version bumped in PR #72. The
authoritative record is the
[`v0.10.0` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.10.0) and its three tags, created by
the `Marketplace release tags` workflow; tags never move.

Canonical build commit: `bd6f55875a4616ec34c178289b1eda72668e49fa` (tag
`v0.10.0`). Both parentless generated snapshots were pushed as new refs.

| Provider | Release tag | Review ref | Immutable distribution commit | Deterministic ZIP SHA-256 |
| --- | --- | --- | --- | --- |
| Codex | `v0.10.0-codex` | `review/codex-0.10.0` | `c9c2f20ae474a8b632f7fe142ab3b9319e534ef1` | `e3e354c06541b56896cc4aad3669d230435e4d5ee5c4790f2d3ebc4a3192490d` |
| Claude Code | `v0.10.0-claude` | `review/claude-0.10.0` | `4404a763ae7379bc265efaec03d1d2854c721c1d` | `9307b67815927bd55741a1d232bc41ed35d62b806f46cbe80ddfe268bdaf382c` |

Public provenance: [Codex](https://github.com/keitruong191/KKdesign-kit/blob/c9c2f20ae474a8b632f7fe142ab3b9319e534ef1/PROVENANCE.json),
[Claude](https://github.com/keitruong191/KKdesign-kit/blob/4404a763ae7379bc265efaec03d1d2854c721c1d/PROVENANCE.json).

| Check | Observed result |
| --- | --- |
| Determinism | The same builder reproduced the published `v0.9.3-claude` tree byte-for-byte from `b8dda8d` before building 0.10.0. |
| Payload | 145 catalog/plugin files per provider plus provenance (140 in `0.9.3`); the 5 new files are `agents/kk-reviewer.md`, `agents/kk-designer.md`, `templates/codex-agents/kk_reviewer.toml`, `kk_designer.toml` and `references/parallel.md`. |
| Tests | Full suite on the bump commit (same tree as `bd6f558`): 414 passed, 13 skipped; PR #72 CI 30/30 green. |
| Claude Code 2.1.352 | Install from the snapshot: plugin `0.10.0`, user scope, enabled; the installed plugin has `agents/kk-reviewer.md` and `agents/kk-designer.md`. |
| Codex CLI | Not run for this release: the snapshot layout matches `v0.9.3-codex` apart from the 5 new files. |
| Release tags | Pending: install from `v0.10.0-claude` / `v0.10.0-codex` is checked after the workflow creates them. |

Checks ran on Linux x86_64 in clean private profiles. 0.9.3 → 0.10.0 migration
on a real profile stays pending until run and recorded here.

## 0.9.3 — drift that fits real apps, 2026-12-17

Fix release for [issue #66](https://github.com/keitruong191/kkdesign-kit/issues/66)
(PRs #67, #68, #69). The version was bumped in those PRs. The authoritative
record is the
[`v0.9.3` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.9.3) and its three tags, created by
the `Marketplace release tags` workflow; tags never move.

Canonical build commit: `b8dda8d12cdfaa54c0f7b8aff6fcdcf9aaa286b3` (tag
`v0.9.3`). Both parentless generated snapshots were pushed as new refs.

| Provider | Release tag | Review ref | Immutable distribution commit | Deterministic ZIP SHA-256 |
| --- | --- | --- | --- | --- |
| Codex | `v0.9.3-codex` | `review/codex-0.9.3` | `0567e083d6282d9094ac1f4d8997016ece9c9403` | `f265621c10954b5d4a57ed6ef672c9a3acafb81d0c068da055a063ba51491d23` |
| Claude Code | `v0.9.3-claude` | `review/claude-0.9.3` | `aa40dc9d785789b9ce1cc118ff1e9f8a1a7c302d` | `1d70f775ae25eab8260131820bc2b6abb242ac41fb674e71351886b6572cf691` |

Public provenance: [Codex](https://github.com/keitruong191/KKdesign-kit/blob/0567e083d6282d9094ac1f4d8997016ece9c9403/PROVENANCE.json),
[Claude](https://github.com/keitruong191/KKdesign-kit/blob/aa40dc9d785789b9ce1cc118ff1e9f8a1a7c302d/PROVENANCE.json).

| Check | Observed result |
| --- | --- |
| Determinism | The same builder reproduced the published `v0.9.2-claude` tree byte-for-byte from `768fd7e` before building 0.9.3. |
| Payload | 140 catalog/plugin files per provider plus provenance (137 in `0.9.2`); the 3 new files are `examples/figma-variables/`. |
| Tests | Full suite on `b8dda8d`: 394 passed, 13 skipped. |
| Claude Code 2.1.351 | Install from the snapshot: plugin `0.9.3`, user scope, enabled; `kkdesign_sources.py` offers `figma-to-dtcg`. |
| Codex CLI | Not run for this release: the snapshot layout matches `v0.9.2-codex` apart from the 3 example files. |
| Release tags | Pending: install from `v0.9.3-claude` / `v0.9.3-codex` is checked after the workflow creates them. |

Checks ran on Linux x86_64 in clean private profiles. 0.9.2 → 0.9.3 migration
on a real profile stays pending until run and recorded here.

## 0.9.2 — app code index and drift, 2026-12-16

Feature release that ships 0.9.0 (PR #62), 0.9.1 (PR #63) and 0.9.2 (PR #64);
0.9.0 and 0.9.1 were never tagged. The version was bumped in those PRs. The
authoritative record is the
[`v0.9.2` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.9.2) and its three tags, created by
the `Marketplace release tags` workflow; tags never move.

Canonical build commit: `768fd7e86c628c909aa3c763260657b0a7d7b2a1` (tag
`v0.9.2`). Both parentless generated snapshots were pushed as new refs.

| Provider | Release tag | Review ref | Immutable distribution commit | Deterministic ZIP SHA-256 |
| --- | --- | --- | --- | --- |
| Codex | `v0.9.2-codex` | `review/codex-0.9.2` | `c8381e2132ce33aa77989f5ceb1de89bde23bbdf` | `15b525eb778ab846a298c645d921a647a00f768eb3b224d3e865da6cb18767d6` |
| Claude Code | `v0.9.2-claude` | `review/claude-0.9.2` | `2dd905f0426d0dd3cfdc5dafdcf8a13738ab9ae0` | `e78574b6f4401eff506cb965d515f8696cf452d72524b38ef0bea5a770857817` |

Public provenance: [Codex](https://github.com/keitruong191/KKdesign-kit/blob/c8381e2132ce33aa77989f5ceb1de89bde23bbdf/PROVENANCE.json),
[Claude](https://github.com/keitruong191/KKdesign-kit/blob/2dd905f0426d0dd3cfdc5dafdcf8a13738ab9ae0/PROVENANCE.json).

| Check | Observed result |
| --- | --- |
| Determinism | The same builder reproduced the published `v0.8.0-claude` tree byte-for-byte from `a3902d0` before building 0.9.2. |
| Payload | 137 catalog/plugin files per provider plus provenance (108 in `0.8.0`), including `scripts/kkdesign_code.py`. |
| Codex CLI 0.177.4 | Install from the snapshot: plugin installed at `kkdesign-kit/0.9.2`. |
| Claude Code 2.1.348 | Install from the snapshot: plugin `0.9.2`, user scope, enabled; contains `scripts/kkdesign_code.py`. |
| Release tags | Pending: install from `v0.9.2-claude` / `v0.9.2-codex` is checked after the workflow creates them. |

Checks ran on Linux x86_64 in clean private profiles. Code indexing on a real
app and 0.8.0 → 0.9.2 migration on a real profile stay pending until run and
recorded here.

## 0.8.0 — screen and flow index, 2026-12-14

Feature release for the optional screen index (PRs #55 and #56). The version
was bumped in those PRs. The authoritative record is the
[`v0.8.0` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.8.0) and its three tags, created by
the `Marketplace release tags` workflow; tags never move.

Canonical build commit: `a3902d099acf1f9a981be224ed655577fa211d2c` (tag
`v0.8.0`). Both parentless generated snapshots were pushed as new refs.

| Provider | Release tag | Review ref | Immutable distribution commit | Deterministic ZIP SHA-256 |
| --- | --- | --- | --- | --- |
| Codex | `v0.8.0-codex` | `review/codex-0.8.0` | `12bba4abea1987319cfd6c8fe13615ddf2e6a1e4` | `736b98573e3d8c925a09755b529d9d416c29f93a83626692b1218a0ba86cf215` |
| Claude Code | `v0.8.0-claude` | `review/claude-0.8.0` | `23e76af2c810b40a920ccd230e6190747c34ebfb` | `019fd9313c61146f53229dc06fcec38b16921cffb11233c0070fcb4ce9e6d0d2` |

Public provenance: [Codex](https://github.com/keitruong191/KKdesign-kit/blob/12bba4abea1987319cfd6c8fe13615ddf2e6a1e4/PROVENANCE.json),
[Claude](https://github.com/keitruong191/KKdesign-kit/blob/23e76af2c810b40a920ccd230e6190747c34ebfb/PROVENANCE.json).

| Check | Observed result |
| --- | --- |
| Payload | 108 catalog/plugin files per provider plus provenance (106 in `0.7.1`), including `scripts/kkdesign_screens.py`. |
| Release tags | The workflow created the three tags on the listed commits; `git ls-remote` confirmed each tag target. Not marked as a prerelease. |
| Codex CLI 0.177.4 | `--ref v0.8.0-codex`: clone HEAD `12bba4a…`; plugin installed at `kkdesign-kit/0.8.0`. |
| Claude Code 2.1.346 | `#v0.8.0-claude` with the HEAD gate: passed (`23e76af…`); plugin installed at `0.8.0`, enabled; the installed plugin contains `scripts/kkdesign_screens.py`. |

Both installs also passed from the review branches before tagging (Linux
x86_64, clean private profiles). Screen indexing against a live Figma file and
0.7.1 → 0.8.0 migration on a real profile stay pending until run and recorded
here.

## 0.7.1 — fixes for projects upgraded from 0.5.x, 2026-12-14

Patch release for issue #50 (fixes in PR #51; version bump in PR #52). The
authoritative record is the
[`v0.7.1` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.7.1) and its three tags, created by
the `Marketplace release tags` workflow; tags never move.

Canonical build commit: `4725bfc45b2632cbbc576846e0ecac14741e9962` (tag
`v0.7.1`). Both parentless generated snapshots were pushed as new refs; the
`0.5.0a1`–`0.7.0` refs are unchanged.

| Provider | Release tag | Review ref | Immutable distribution commit | Deterministic ZIP SHA-256 |
| --- | --- | --- | --- | --- |
| Codex | `v0.7.1-codex` | `review/codex-0.7.1` | `92219377c1cec00d79f50c2dc7de8a57ee10995e` | `0675dc449ee212739a0ebbd4009a14f409a8a61222dc3f41b2b0ec149b6de17d` |
| Claude Code | `v0.7.1-claude` | `review/claude-0.7.1` | `d863fe02eaf906e0bcfdd1aa44f4ab0ac6da5ac3` | `e9749e24b034b99fd018e5251488c8e389dbe12393ce6e992efdeb1dc6472388` |

Public provenance: [Codex](https://github.com/keitruong191/KKdesign-kit/blob/92219377c1cec00d79f50c2dc7de8a57ee10995e/PROVENANCE.json),
[Claude](https://github.com/keitruong191/KKdesign-kit/blob/d863fe02eaf906e0bcfdd1aa44f4ab0ac6da5ac3/PROVENANCE.json).

| Check | Observed result |
| --- | --- |
| Payload | 106 catalog/plugin files per provider plus provenance, the same file list as `0.7.0`. |
| Release tags | The workflow created the three tags on the listed commits; `git ls-remote` confirmed each tag target. Not marked as a prerelease. |
| Codex CLI 0.177.4 | `--ref v0.7.1-codex`: clone HEAD `9221937…`; plugin installed at `kkdesign-kit/0.7.1`. |
| Claude Code 2.1.346 | `#v0.7.1-claude` with the HEAD gate: passed (`d863fe0…`); plugin installed at `0.7.1`, enabled. |

Both installs also passed from the review branches before tagging (Linux
x86_64, clean private profiles). The issue #50 scenarios on a real upgraded
project and 0.7.0 → 0.7.1 migration stay pending until run and recorded here.

## 0.7.0 — design-system conformance check, 2026-12-14

The owner requested this release after PR #47 merged. It ships plan items 6.6
(PR #45, `kkdesign_conform check`) and 6.7 (PR #46, opt-in conformance hook).
The authoritative record is the
[`v0.7.0` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.7.0) and its three tags, created by
the `Marketplace release tags` workflow; tags never move.

Canonical build commit: `afc4901e943263c7b5cddaa300b3d853a365552c` (tag
`v0.7.0`). Both parentless generated snapshots were pushed as new refs; the
`0.5.0a1`–`0.6.0` refs are unchanged.

| Provider | Release tag | Review ref | Immutable distribution commit | Deterministic ZIP SHA-256 |
| --- | --- | --- | --- | --- |
| Codex | `v0.7.0-codex` | `review/codex-0.7.0` | `6e30038802e35a18888f5c16ab489150a6ea5553` | `b311bd6f4df76de188e7c1b4b1738cf299d3e99d017fbd6b3b35e61ca0055765` |
| Claude Code | `v0.7.0-claude` | `review/claude-0.7.0` | `e1c9da8165fc8ce7d056cc70ba0dfb6db65f3c31` | `f738560fcd6acd3982b0a160142e40b368fbdcdf7426de2f7a1c455d8370803c` |

Public provenance: [Codex](https://github.com/keitruong191/KKdesign-kit/blob/6e30038802e35a18888f5c16ab489150a6ea5553/PROVENANCE.json),
[Claude](https://github.com/keitruong191/KKdesign-kit/blob/e1c9da8165fc8ce7d056cc70ba0dfb6db65f3c31/PROVENANCE.json).

| Check | Observed result |
| --- | --- |
| Payload | 106 catalog/plugin files per provider plus provenance (100 in `0.6.0`), including `scripts/kkdesign_conform.py`, `references/conformance.md` and the synthetic `examples/conformance/` example. |
| Release tags | The workflow created the three tags on the listed commits; `git ls-remote` confirmed each tag target. Not marked as a prerelease. |
| Codex CLI 0.177.4 | `--ref v0.7.0-codex`: clone HEAD `6e30038…`; plugin installed at `kkdesign-kit/0.7.0`. |
| Claude Code 2.1.346 | `#v0.7.0-claude` with the HEAD gate: passed (`e1c9da8…`); plugin installed at `0.7.0`, enabled; the installed plugin contains `scripts/kkdesign_conform.py`. |

Both installs also passed from the review branches before tagging (Linux
x86_64, clean private profiles). Setup, helpers, the conformance hook and
0.6.0 → 0.7.0 migration on a real profile stay pending until run and recorded
here.

## 0.6.0 — first stable release, 2026-12-14

The owner chose to release 0.6.0 as the first stable version because the kit is
already in real use. Code is the same as `0.6.0a2`; PR #43 changed only the
version. The authoritative record is the
[`v0.6.0` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.6.0) and its three tags, created by
the `Marketplace release tags` workflow; tags never move.

Canonical build commit: `4ba0b131df7dc0ea295b128350c8d012dec8cf79` (tag
`v0.6.0`). Both parentless generated snapshots were pushed as new refs; the
`0.5.0a1`–`0.6.0a2` refs are unchanged. `PROVENANCE.json` records the channel as
"author-operated stable release; no official directory listing".

| Provider | Release tag | Review ref | Immutable distribution commit | Deterministic ZIP SHA-256 |
| --- | --- | --- | --- | --- |
| Codex | `v0.6.0-codex` | `review/codex-0.6.0` | `267f4a8dce996224947ca230c0f00d674c6768a1` | `ce7a5201a2704264e33ba490c98c04ea767cd83890313a849da56df34fa46f59` |
| Claude Code | `v0.6.0-claude` | `review/claude-0.6.0` | `6c7a3c6832d55a14bbd4e24a56fc347ab67553b7` | `17e8d9fdd86d57875a96013abb7153a0a88bfb7c30b9f35c44fbb7f384b36489` |

Public provenance: [Codex](https://github.com/keitruong191/KKdesign-kit/blob/267f4a8dce996224947ca230c0f00d674c6768a1/PROVENANCE.json),
[Claude](https://github.com/keitruong191/KKdesign-kit/blob/6c7a3c6832d55a14bbd4e24a56fc347ab67553b7/PROVENANCE.json).

| Check | Observed result |
| --- | --- |
| Payload | 100 catalog/plugin files per provider plus provenance, the same file list as `0.6.0a2`. |
| Release tags | The workflow created the three tags on the listed commits; `git ls-remote` confirmed each tag target. The release is not marked as a prerelease. |
| Codex CLI 0.177.4 | `--ref v0.6.0-codex`: clone HEAD `267f4a8…`; plugin installed at `kkdesign-kit/0.6.0`. |
| Claude Code 2.1.346 | `#v0.6.0-claude` with the HEAD gate: passed (`6c7a3c6…`); plugin installed at `0.6.0`, enabled. |

Both installs also passed from the review branches before tagging (Linux
x86_64, clean private profiles). Setup, helpers and 0.6.0a2 → 0.6.0 migration
on a real profile stay pending until run and recorded here.

## 0.6.0a2 — author-operated prerelease, 2026-12-14

The owner requested this release after PR #41 merged. The authoritative record
is the [`v0.6.0a2` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.6.0a2) and its three tags, created by
the `Marketplace release tags` workflow; tags never move.

Canonical build commit: `6af91f2873c9c3bf3c1975dd2f486742a0881dbe` (tag
`v0.6.0a2`). Both parentless generated snapshots were pushed as new refs; the
`0.5.0a1`–`0.6.0a1` refs are unchanged.

| Provider | Release tag | Review ref | Immutable distribution commit | Deterministic ZIP SHA-256 |
| --- | --- | --- | --- | --- |
| Codex | `v0.6.0a2-codex` | `review/codex-0.6.0a2` | `79435f04d3ff7d676c0d15e6ad91ef931e4e78e8` | `44f75c9c7dbeed44bd4fb1ac0a6a98f747423f6715e2b41fe864f650c3ac86ff` |
| Claude Code | `v0.6.0a2-claude` | `review/claude-0.6.0a2` | `188a396820f71e216ceeb9fd31443ee1edf87b9a` | `4fe9337d3c498a5df10a17e52855fc7708492ffcecc1a722d34596ae3f8d761d` |

Public provenance: [Codex](https://github.com/keitruong191/KKdesign-kit/blob/79435f04d3ff7d676c0d15e6ad91ef931e4e78e8/PROVENANCE.json),
[Claude](https://github.com/keitruong191/KKdesign-kit/blob/188a396820f71e216ceeb9fd31443ee1edf87b9a/PROVENANCE.json).

### Pre-publication checks (Linux, Python 3.13)

| Check | Observed result |
| --- | --- |
| Payload | 100 catalog/plugin files per provider plus provenance. New since `0.6.0a1`: `docs/verification/codex-plugin-layout.md` and the synthetic DTCG example `examples/sources/dtcg/` (`tokens.json`, `tokens.resolver.json`, `themes/light.json`, `themes/dark.json`). |
| Provenance | The generator first rebuilt both published `0.6.0a1` snapshots from `30a0fb6`: each tree matched byte-for-byte. Both 0.6.0a2 commits use the existing synthetic contributor identity. |
| Release tags | The workflow created the three tags on the listed commits; `git ls-remote` confirmed each tag target. |

### Native install (Linux x86_64, clean private profiles)

| Provider | Command | Observed result |
| --- | --- | --- |
| Codex CLI 0.177.4 | `codex plugin marketplace add … --ref v0.6.0a2-codex && codex plugin add kkdesign-kit@kkdesign-kit-codex` | Clone HEAD `79435f0…`; plugin installed at `kkdesign-kit/0.6.0a2`. |
| Claude Code 2.1.346 | Fresh-install chain with `#v0.6.0a2-claude` and the HEAD gate | HEAD gate passed (`188a396…`); plugin installed at `0.6.0a2`, enabled in inventory. |

Before tagging, both installs also passed from the review branches. Setup,
helpers and 0.6.0a1 → 0.6.0a2 migration on a real profile stay pending until
run and recorded here.

## 0.6.0a1 — author-operated prerelease, 2026-12-13

The owner requested this release after PR #38 merged. The authoritative record
is the [`v0.6.0a1` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.6.0a1) and its three tags, created by
the `Marketplace release tags` workflow; tags never move.

Canonical build commit: `30a0fb63c61bc4600eb0808889af1aeefe4cd25d` (tag
`v0.6.0a1`). Both parentless generated snapshots were pushed as new refs; the
`0.5.0a1`–`0.5.0a4` refs are unchanged.

| Provider | Release tag | Review ref | Immutable distribution commit | Deterministic ZIP SHA-256 |
| --- | --- | --- | --- | --- |
| Codex | `v0.6.0a1-codex` | `review/codex-0.6.0a1` | `fd65105ef149215e3dcf3c3806be6e111ba8f4a9` | `72047a945fde421402a0d4c8eb9e9328fc5afb2289c90d2ab6e5b622fca6364b` |
| Claude Code | `v0.6.0a1-claude` | `review/claude-0.6.0a1` | `22f9d0e4d2b8e55c29ad2ef17cf0fc554dedce3f` | `0b5ba751506e014a421ded19b17aafc569c6825e2bec8cfa3ff01d94cf5f6634` |

Public provenance: [Codex](https://github.com/keitruong191/KKdesign-kit/blob/fd65105ef149215e3dcf3c3806be6e111ba8f4a9/PROVENANCE.json),
[Claude](https://github.com/keitruong191/KKdesign-kit/blob/22f9d0e4d2b8e55c29ad2ef17cf0fc554dedce3f/PROVENANCE.json).

### Pre-publication checks (Linux, Python 3.12)

| Check | Observed result |
| --- | --- |
| Payload | 95 catalog/plugin files per provider plus provenance. New since `0.5.0a4`: `examples/sources/figma-mcp/metadata.xml`, `examples/sources/figma-mcp/variable-defs.json`, `references/figma-tools.md` and `scripts/prototype_a11y_check.mjs`. All examples are synthetic. |
| Provenance | The generator first rebuilt both published `0.5.0a4` snapshots from `580a620`: each matched byte-for-byte. Both 0.6.0a1 commits use the existing synthetic contributor identity. |
| Release tags | The workflow created the three tags on the listed commits; `git ls-remote` confirmed each tag target. |

### Native install (Linux x86_64, clean private profiles)

| Provider | Command | Observed result |
| --- | --- | --- |
| Codex CLI 0.177.4 | `codex plugin marketplace add … --ref v0.6.0a1-codex && codex plugin add kkdesign-kit@kkdesign-kit-codex` | Clone HEAD `fd65105…`; plugin installed at `kkdesign-kit/0.6.0a1`. |
| Claude Code 2.1.346 | Fresh-install chain with `#v0.6.0a1-claude` and the HEAD gate | HEAD gate passed (`22f9d0e…`); plugin installed at `0.6.0a1`, enabled in inventory. |

Before tagging, both installs also passed from the review branch / commit,
including fresh-session discovery, and the installed plugin contained
`scripts/prototype_a11y_check.mjs`. Setup in the Linux test container stopped
at "Bootstrap cache is writable by another account" for both providers and for
the earlier `0.5.0a4` main as well, so it is a container permission result, not
a release result. Setup, helpers and a4 → 0.6.0a1 migration on a real profile
stay pending until run and recorded here.

## 0.5.0a4 — author-operated prerelease, 2026-12-13

The owner requested this release after PR #34 merged. The authoritative record
is the [`v0.5.0a4` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.5.0a4) and its three tags, created by
the `Marketplace release tags` workflow; tags never move.

Canonical build commit: `580a620c8491995e14d8179297843c6ee3f6a742` (tag
`v0.5.0a4`). Both parentless generated snapshots were atomically pushed as new
refs; the `0.5.0a1`–`0.5.0a3` refs are unchanged.

| Provider | Release tag | Review ref | Immutable distribution commit | Deterministic ZIP SHA-256 |
| --- | --- | --- | --- | --- |
| Codex | `v0.5.0a4-codex` | `review/codex-0.5.0a4` | `26a0c15c97a80f431dbb22760f9640781aca24e3` | `2ca88599028506753a573436ea33dd225f13e946e6b6e92bcd2428d5c5a45ada` |
| Claude Code | `v0.5.0a4-claude` | `review/claude-0.5.0a4` | `0068542c329b4f94f69c6546b95a3e7e6d4fc94a` | `cba309dc6630ad8844bdcf543c9ac25744380368ddf926a9b49a6179157b8527` |

Public provenance: [Codex](https://github.com/keitruong191/KKdesign-kit/blob/26a0c15c97a80f431dbb22760f9640781aca24e3/PROVENANCE.json),
[Claude](https://github.com/keitruong191/KKdesign-kit/blob/0068542c329b4f94f69c6546b95a3e7e6d4fc94a/PROVENANCE.json).

### Pre-publication checks (Linux, Python 3.12)

| Check | Observed result |
| --- | --- |
| Deterministic build | Each builder run twice from the clean canonical commit produced byte-identical ZIPs. |
| Payload | 91 catalog/plugin files per provider plus provenance. New since `0.5.0a3`: `examples/minimal/design/handoff-demo.json`, `examples/minimal/design/sources.json` and `references/doctor.md`. No links, executables, `.git`, local paths or credential patterns. |
| Provenance | The generator first rebuilt both published `0.5.0a3` snapshots from `df2e7ab`: each `PROVENANCE.json` matched byte-for-byte and each Git tree hash matched. Both a4 commits use the existing synthetic contributor identity and `100644` modes. |
| Bundle verification | Both extracted bundles verify at `0.5.0a4`: Codex 88 / Claude 89 skill files, 51 required resources each. |
| Release tag check | `scripts/release_tags.py` passed for both commits before dispatch; the workflow then created the three tags on the listed commits. |

### Native install (Linux x86_64, clean private profiles)

| Provider | Command | Observed result |
| --- | --- | --- |
| Codex CLI 0.177.4 | `codex plugin marketplace add … --ref v0.5.0a4-codex && codex plugin add kkdesign-kit@kkdesign-kit-codex` | Clone HEAD `26a0c15…`; plugin installed at `kkdesign-kit/0.5.0a4`. |
| Claude Code 2.1.346 | Fresh-install chain with `#v0.5.0a4-claude` and the HEAD gate | HEAD gate passed (`0068542…`); plugin installed at `0.5.0a4`. |

The same installs also passed from the review branch / commit before tagging.
Discovery in a live session, Setup, helpers and a3 → a4 migration were **not**
measured for `0.5.0a4`; they stay pending until run and recorded here.

## 0.5.0a3 — author-operated prerelease, 2026-12-11

The owner requested this publication after PR #26 merged. The authoritative
version-specific record is the [`keitruong191`-authored PR #27 description](https://github.com/keitruong191/KKdesign-kit/pull/27),
section **0.5.0a3 distribution commits**, not public comments. That description
wins if a copied verification page differs.

Canonical build commit: `df2e7ab369441bb9c2c499ae13dbf454dd80a1c9`.
Both parentless generated snapshots were atomically pushed as new refs; the
`0.5.0a1` and `0.5.0a2` refs were checked unchanged afterwards.

| Provider | Review ref | Immutable distribution commit | Deterministic ZIP SHA-256 |
| --- | --- | --- | --- |
| Codex | `review/codex-0.5.0a3` | `000139161d35dd65b0178aba0fb6fc8dd8a13692` | `e2b3fff046ae57a7eed0a0066e36e5ccbacdef6d2de418903538d7d1d8f829ba` |
| Claude Code | `review/claude-0.5.0a3` | `657594011d3d694b055eab48d4f6f1623a1f6799` | `1b20f2ca1a390149343722d17e7934184afbcdb12df45f6c7cf96850c6004d1f` |

Public provenance: [Codex](https://github.com/keitruong191/KKdesign-kit/blob/000139161d35dd65b0178aba0fb6fc8dd8a13692/PROVENANCE.json),
[Claude](https://github.com/keitruong191/KKdesign-kit/blob/657594011d3d694b055eab48d4f6f1623a1f6799/PROVENANCE.json).

### Pre-publication checks (Linux, Python 3.13)

| Check | Observed result |
| --- | --- |
| Deterministic build | Each builder run twice from the clean canonical commit produced byte-identical ZIPs. |
| Payload | 88 catalog/plugin files per provider plus provenance; same path set as `0.5.0a2`. Changed files are the version descriptors, guides and `scripts/kkdesign_install.py`. No links, binaries, `.git`, environment files, local paths or credential patterns. |
| Provenance | The generator reproduced the published `0.5.0a2` Claude `PROVENANCE.json` byte-for-byte before use. Committed blob SHA-256 values, path sets and `100644` modes match each `0.5.0a3` inventory. Both commits use the existing synthetic contributor identity. |
| Bundle verification | Both extracted bundles verify at `0.5.0a3`: Codex 85 / Claude 86 skill files, 51 required resources each. |
| Setup integrity fix | The extracted Claude plugin with an added `.in_use/<pid>` marker still verifies. |

Native provider installs, discovery, Setup and migration were **not** measured
for `0.5.0a3` in this publication. Those results stay pending until run on a
native surface and recorded here.

## Upgrade guidance verification — 2026-11-12

Source-only guide/probe changes; published a1/a2 snapshots were not rebuilt or
republished. Measured on macOS ARM64 with Codex CLI 0.167.0 and Claude Code
2.1.308. All native runs used anonymous isolated profiles and synthetic product
data, without model prompts or primary-profile changes.

| Check | Observed result |
| --- | --- |
| Exact README shell recipes | Both fresh-install chains and both a1 → a2 upgrade chains completed successfully. Installed inventories reported a2; Claude's upgrade ended disabled. Synthetic project data was unchanged. |
| Claude expected-HEAD rejection | The documented a2 `test` gate ran against a real a1 marketplace clone, exited 1 and did not install a plugin; installed inventory remained empty. |
| Remote fresh-install probe | Both providers passed exact clone/version checks, native discovery, actual Setup/helpers and removal with private/project fingerprints unchanged. |
| Remote migration probe | Both providers passed old/new clone checks, installed a1 then migrated to a2, reused the verified runtime without renewed consent and preserved full private/project fingerprints. Claude was disabled before removal, disabled after a2 install, then explicitly enabled only for smoke discovery. |
| Incomplete migration arguments | A lone `--from-version` was rejected with exit 2 before the output directory or any profile was created. |
| Full source unit suite | 216 cases: 207 passed, 9 native-Windows skips, no failures; empty HOME, 49.752 seconds. |
| Guide navigation | 77 local file/anchor targets resolved across the six install/onboarding guides. A local Markdown browser preview exposed upgrade directly, followed the Claude scope link to the correct heading and rendered the scoped disabled-upgrade recipe. This is not GitHub-rendering or non-dev usability acceptance. |

The first new probe run exposed an assertion bug: Setup emits a `complete`
event with the actual ready/reused result nested under `result`. The probe now
checks that event and nested result; both fresh and migration probes then
completed. Raw logs remain private outside source.

The default remote probe still tests fresh installation. To reproduce a1 → a2
migration from this source checkout, use an external Python environment with
`requirements.txt` and a new private output directory:

```sh
python -B scripts/smoke_remote_marketplaces.py \
  --output '<new-private-directory-outside-source>' \
  --codex-ref f49151a3b21501f52843385f5fce769009df39d2 \
  --claude-ref review/claude-0.5.0a2 \
  --claude-sha ec7fd565558b8adb065557382aa68d547dec13c6 \
  --from-codex-ref e108483e7756e3ad4167531b524667a5f0beadb9 \
  --from-claude-ref review/wwa11-claude-0.5.0a1 \
  --from-claude-sha bea7e433f4f576068bcf2eec15317d7d73e5e065 \
  --from-version 0.5.0a1
```

All four prior-source arguments must be supplied together. The target version
comes from the source manifest. Installed helper execution and schema checks
do not prove authenticated agent interaction, design-tool behavior, human
approval or unmeasured platforms.

## 0.5.0a2 — author-operated prerelease, 2026-11-11

The owner requested this publication after PR #21 merged. The authoritative
version-specific record is the [`keitruong191`-authored PR #22 description](https://github.com/keitruong191/KKdesign-kit/pull/22),
section **0.5.0a2 distribution commits**, not public comments. That description
wins if a copied verification page differs.

Canonical build commit: `7d083e35e099b2b88cdf26ea9f279a1d1f0d4143`.
Both parentless generated snapshots were atomically published to the existing
public repository; the two historical `0.5.0a1` refs were checked unchanged.

| Provider | Review ref | Immutable distribution commit | Deterministic ZIP SHA-256 |
| --- | --- | --- | --- |
| Codex | `review/codex-0.5.0a2` | `f49151a3b21501f52843385f5fce769009df39d2` | `f43df3730f10cd8cf0ae7c2f08a02238374349f5e4454d0c3b0f5ba2e146b2e5` |
| Claude Code | `review/claude-0.5.0a2` | `ec7fd565558b8adb065557382aa68d547dec13c6` | `a3b51041523a1ecde4547f454db0abe17e088fa6a2be9a8de19a778e1c94b74a` |

Public provenance: [Codex](https://github.com/keitruong191/KKdesign-kit/blob/f49151a3b21501f52843385f5fce769009df39d2/PROVENANCE.json),
[Claude](https://github.com/keitruong191/KKdesign-kit/blob/ec7fd565558b8adb065557382aa68d547dec13c6/PROVENANCE.json).
Each snapshot contains 88 catalog/plugin files plus provenance itself.
Committed blob SHA-256 values, path sets and `100644` modes were checked against
the inventory, not only working-tree bytes. Both use the existing synthetic
contributor identity. Unsafe paths, links, private paths, credentials, project
captures and binaries were checked before publication.

### Actual native public-source checks

Measured on macOS ARM64, with separate resolved private homes/configs and an
unrelated synthetic product CWD containing spaces. Provider/API/Git credentials
were not copied; global/system Git configuration was disabled. No model or
user message was sent.

| Provider / CLI | Installed verification | Explicit a1 → a2 source migration | Fresh discovery |
| --- | --- | --- | --- |
| Codex 0.167.0 | Enabled `0.5.0a2`; installed helper verified 85 files / 51 required resources | Old/new clone HEADs matched before install; native remove/unregister/re-register/reinstall; new Setup ready, reused=true without consent | App-server initialize → initialized → skills/list; namespaced skill, enabled a2 path |
| Claude Code 2.1.308 | Enabled `0.5.0a2`; installed helper verified 86 files / 51 required resources | Old/new clone HEADs matched before install; native uninstall/remove/add/install; new Setup ready, reused=true without consent | New stream-JSON initialize control response; namespaced command, idle session |

For both migrations, the same verified contract/requirements runtime was reused
from `PATH=/nonexistent`. Full private `.kkdesign-kit` and product fingerprints
had no added, removed or changed paths through Setup and native removals.
Native plugin/marketplace inventories ended empty; no standalone copy was made.
Codex retained an empty provider-cache namespace. Claude retained uninstalled
versioned plugin-cache directories with `.orphaned_at` markers; its marketplace
clone was removed. These provider-owned cache policies are not manual cleanup
or runtime/project loss.

The updated `smoke_remote_marketplaces.py` also completed both fresh a2 public
installs, exact pre-install clone checks, new-session discovery, real private
Setup/helpers, removal and data/runtime preservation with every command exit 0.
This is separate from the old-to-new migration probes.

Codex slash-named branch registration was independently measured against the
retained a1 ref before shipping branch-form snapshot guides. The README's
current Codex command instead uses the immutable a2 SHA. Claude still requires
a named branch and an expected-HEAD check; no raw-SHA retry or immutable
client-side Claude pin is claimed.

### Coding and publication limits

The empty-HOME full suite ran against the preparation tree committed as
`f71f818`: 212 cases, 203 passed, 9 native-Windows skips,
33.207 seconds. An actual pre-fix bootstrap probe reproduced HTTP 404 because
the manifest served a2 while the bootstrap asked for a1. Release pins were
aligned and the bootstrap fixture now derives its archive name from the
manifest. The subsequent real HTTP bootstrap smoke passed both harnesses/scopes,
fresh helpers, reinstall/removal, update/rollback runtime switching and
project-runtime nonexecution. It is loopback evidence, not a portable release.

No GitHub release/tag, legacy release-workflow dispatch, official listing,
main merge, primary-profile change or copied credentials were part of this
publication. Authenticated agent consent/workflows, browser/Figma behavior,
human design approval and unmeasured native platforms remain separate.

Reproduce a2 from the canonical build revision with an external Python 3.9+
environment containing requirements.txt:

```sh
python -m unittest discover -s tests -v
python -B scripts/smoke_remote_marketplaces.py --output '<new-private-directory-outside-source>' --codex-ref f49151a3b21501f52843385f5fce769009df39d2 --claude-ref review/claude-0.5.0a2 --claude-sha ec7fd565558b8adb065557382aa68d547dec13c6
```

Raw native logs, fingerprints and isolated fixture roots remain private outside
source. This post-publication source evidence is deliberately not embedded in
the frozen a2 snapshots. Do not rebuild/re-publish a2 from the later evidence
commit; use the recorded canonical revision for byte reproduction. Changed
published payload bytes require a new version.

## Historical 0.5.0a1 — WWA-11 record


**Remote source deliverable and native checks: pass for the measured surface.**
Production approval, authenticated menus/consent/workflows, non-dev observation
and unmeasured platforms remain pending. This record does not grant release,
tag, official submission or main/integration merge authority.

This is the retained **0.5.0a1 historical record**. Its exact identities,
commands and measurements are not the current version's install targets.
Reproduce these commands only from a corresponding `0.5.0a1` source checkout;
the current probe derives its expected version from the current manifest.

### Exact source revisions

- Canonical workflow/build source: `a9a51940746e6940e038792a1e4a7e9f7e2d2587`.
- Codex distribution: `e108483e7756e3ad4167531b524667a5f0beadb9`, reachable through
  `review/wwa11-codex-0.5.0a1` in `https://github.com/keitruong191/KKdesign-kit.git`.
- Claude distribution: `bea7e433f4f576068bcf2eec15317d7d73e5e065`, reachable through
  `review/wwa11-claude-0.5.0a1` in the same repository.
- Both advertise `0.5.0a1`. [Provenance](../marketplace-sources.md) records builder
  ZIP hashes, exact install commands and the Claude branch/SHA limitation.

The canonical commit contains the updated branch-based guides and the first
probe implementation. The final task commit adds this evidence, Codex SHA-pinned
guidance and probe fixes; it does not change shipped workflow/runtime bytes.
Snapshot documents link to their snapshot-era records; the integration/task
source record is authoritative for post-publication measurements. This avoids
recursively claiming a snapshot contains its own future Git commit ID.

### Native remote results — 2026-11-10

Measured on macOS ARM64, Codex CLI **0.167.0**, Claude Code **2.1.308**.
Each provider had its own clean temporary HOME/USERPROFILE, CODEX_HOME and
CLAUDE_CONFIG_DIR and an unrelated product CWD with spaces. Provider/token and
Git/SSH environment configuration was removed; system/global Git configuration
was disabled for these anonymous public clones. No primary credentials were
copied, no model/user prompt was sent and no primary profile was registered.

| Check | Observed result |
| --- | --- |
| Source remains usable without publisher session | Two public HTTPS Git distribution refs pushed to the existing repository; original temporary packaged Git trees deleted **before** the passing native probe. No loopback/server substitution or end-user build. |
| Codex native registration/install | `marketplace add` at the immutable SHA, `plugin add`, `plugin list --json`: exit 0; enabled `kkdesign-kit@kkdesign-kit-codex` at `0.5.0a1`. Native clone HEAD equals the recorded immutable Codex SHA. |
| Claude native registration/install | `marketplace add` with versioned branch, clone HEAD verified against recorded immutable Claude SHA **before** `plugin install`; inventory exit 0, enabled user-scope `kkdesign-kit@kkdesign-kit-marketplace` at `0.5.0a1`. Raw-SHA add was tried once and rejected as a nonexistent remote branch, not retried. |
| Fresh native discovery without model/authentication | New Codex app-server `initialize` → `skills/list` reports enabled `kkdesign-kit:kkdesign-kit`, correct plugin ID and native cached SKILL path. New Claude streaming SDK `initialize` control request returns success and the namespaced command. No user message/model request is needed for either. |
| Installed-cache integrity and actual helpers | Canonical bundle verification passed for both native cached skills. POSIX Setup with explicit synthetic-probe consent and PATH `/nonexistent` acquired pinned private Python/dependencies; helper-mode `kkdesign_install verify` returned verified from each native cache. Original publisher trees were absent; plugin bytes were unchanged. These are direct entrypoint runs, not authenticated agent consent/workflow observations. |
| Native removal and retained ownership | Codex `plugin remove`, Claude `plugin uninstall`, both inventories and both `marketplace remove` commands: exit 0; installed inventory empty. Synthetic DESIGN, lesson/task history and private state remained identical. Entire private runtime/bootstrap tree bytes, link targets, ownership and modes matched before/after removal. No standalone skill was created. |

Both distribution inventories have 78 extracted catalog/plugin files, plus
`PROVENANCE.json` itself. Canonical bundle verification reports 75 Codex skill
files / 76 Claude plugin files and 41 required resources each. The Claude
count includes its provider descriptor; the Codex descriptor is outside its
nested canonical skill. The allowlisted build output was checked for unsafe
paths/symlinks, local personal paths, token patterns, dependencies and binaries
before push. No customer registry, credentials, upstream binaries, `.git`,
`.hoangsa`, environment or user context was included in published payload bytes.
Git transport metadata belongs to the distribution repository, not the payload.
Hashes establish integrity, not publisher identity or human approval.

An initial remote probe reached Codex discovery and real helpers but its private
state check incorrectly used the payload verifier, which rejects legitimate
managed-Python symlinks. The probe now fingerprints link targets without following
them and preserves ownership/modes too. The subsequent complete two-provider
probe passed; this was a probe defect, not a plugin/runtime failure.

### Reproduction and coding checks

From an external Python 3.9+ development environment with requirements.txt:

```sh
python -m unittest discover -s tests -v
python -B scripts/smoke_remote_marketplaces.py --output '<new-private-directory-outside-source>' --codex-ref e108483e7756e3ad4167531b524667a5f0beadb9 --claude-ref review/wwa11-claude-0.5.0a1 --claude-sha bea7e433f4f576068bcf2eec15317d7d73e5e065
```

The opt-in probe requires both installed CLIs, native POSIX execution and approved
network access. It creates separate private profiles, verifies clone revisions
before install, discovers without model prompts, directly provisions synthetic
runtimes and checks native removal/data preservation. Its `--consent` authorizes
only its own disposable test, not human acceptance. Raw logs remain private
outside source. Final coding, canonical rebuild/integrity and CI results are
reported against the exact final task revision in the PR/coordinator handoff.
Existing CI is reused; no workflow edits or dispatch were needed.

### External acceptance and merge safety

Code/distribution are ready for coordinator review into
`feature/marketplace-installation-setup`. Do not merge main or call this a
production release. Authenticated native menus, observed human consent and
workflow, non-dev usability, macOS Intel, Linux/Windows CPUs and other provider
surfaces still need the owner-arranged cases in the
[handoff](onboarding.md). No known authentication failure was retried.
Official listings and production approval remain separate owner/provider gates.
