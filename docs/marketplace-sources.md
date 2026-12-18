# Author-operated marketplace review sources

Version `0.10.0` is distributed as two generated Git snapshots in
[keitruong191/KKdesign-kit](https://github.com/keitruong191/KKdesign-kit).
These author-published sources remain reachable independently of maintainer
sessions. They do not require a local server, checkout or end-user build.
Official directory listings remain pending.

| Provider | Repository URL | Release tag | Review branch | Distribution commit | Catalog |
| --- | --- | --- | --- | --- | --- |
| Codex | https://github.com/keitruong191/KKdesign-kit.git | `v0.10.0-codex` | `review/codex-0.10.0` | `c9c2f20ae474a8b632f7fe142ab3b9319e534ef1` | `.agents/plugins/marketplace.json` |
| Claude Code | https://github.com/keitruong191/KKdesign-kit.git | `v0.10.0-claude` | `review/claude-0.10.0` | `4404a763ae7379bc265efaec03d1d2854c721c1d` | `.claude-plugin/marketplace.json` |

Both snapshots were built from canonical commit
`bd6f55875a4616ec34c178289b1eda72668e49fa` (tag `v0.10.0`). Builder ZIP
SHA-256: Codex `e3e354c06541b56896cc4aad3669d230435e4d5ee5c4790f2d3ebc4a3192490d`,
Claude `9307b67815927bd55741a1d232bc41ed35d62b806f46cbe80ddfe268bdaf382c`.

Copyable commands are in [Codex](codex-marketplace.md),
[Claude Code](claude-marketplace.md) and [onboarding](installation.md).
Branches are mutable Git refs, even when named for a version; release tags
never move. The snapshot/provenance record is in each distribution root's
`PROVENANCE.json`; the distribution commits are listed on the
[`v0.10.0` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.10.0). Releases before `0.5.0a4` have no
tags; `0.5.0a3`'s commits are in the
[PR #27 description](https://github.com/keitruong191/KKdesign-kit/pull/27),
section **0.5.0a3 distribution commits**.

## Snapshot identity and artifact integrity

Both distributions are parentless generated snapshots. Their canonical commit,
builder ZIP hashes, immutable distribution commits and native results belong in
the owner's post-publication source record linked above. A snapshot cannot embed
its own future Git commit or ZIP hash. Do not use a historical version's identity
as the current expected revision.

Codex CLI 0.167.0 accepts both a slash-named branch and an immutable commit for
`--ref`. A branch is a mutable review channel. For an immutable installation,
use the version's `v<version>-codex` release tag as `--ref`. If that tag does
not exist, stop and ask the owner.
Claude Code 2.1.308 accepts a named `#ref` branch and rejects raw SHAs as
nonexistent branch names. Do not create a fake SHA-named branch. Claude Code
2.1.346 also accepts a tag as `#ref` (measured against a public repository's
tag: the clone HEAD matched the tagged commit). Codex CLI 0.177.4 accepts a
lightweight or annotated tag as `--ref` (measured against a loopback Git server
serving tags on the `0.5.0a3` Codex snapshot: the marketplace clone HEAD matched
the tagged commit and `codex plugin add` installed the plugin). Both were
measured again on github.com with the `v0.10.0-claude` and `v0.10.0-codex`
tags in clean profiles: each clone HEAD matched the distribution commit and
each plugin installed as `0.10.0`. The [release tags](#release-tags) mark the
published snapshots.

For Claude on the measured POSIX surface, keep registration, the expected-HEAD
gate and installation in one fail-fast chain:

```sh
claude plugin marketplace add 'https://github.com/keitruong191/KKdesign-kit.git#v0.10.0-claude' --scope user &&
test "$(git -C "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plugins/marketplaces/kkdesign-kit-marketplace" rev-parse HEAD)" = 4404a763ae7379bc265efaec03d1d2854c721c1d &&
claude plugin install kkdesign-kit@kkdesign-kit-marketplace --scope user
```

The expected SHA is the Claude `0.10.0` distribution commit listed on the
GitHub release. A Git failure or mismatching HEAD blocks installation. Stop
if that version is absent or the clone differs; obtain owner review rather
than bypassing the gate. Do not run install separately after an add/check
failure. An existing older source needs the
[explicit upgrade and scope flow](claude-marketplace.md#upgrade-an-existing-installation),
not this fresh-install recipe.

This verifies registration-time identity, not immutable client-side pinning.
Inspect HEAD again after marketplace update. Native commands affect the chosen
profile; maintainer probes use fresh private profiles and copy no credentials.
No end-user source clone/build is needed.

## Historical 0.9.3 snapshots — retained, not current install targets

Canonical build source: `b8dda8d12cdfaa54c0f7b8aff6fcdcf9aaa286b3` (tag
`v0.9.3`). The `v0.9.3-codex` / `v0.9.3-claude` tags remain unchanged; the
commits are listed on the [`v0.9.3` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.9.3).

| Provider | Immutable distribution commit | Deterministic builder ZIP SHA-256 |
| --- | --- | --- |
| Codex | `0567e083d6282d9094ac1f4d8997016ece9c9403` | `f265621c10954b5d4a57ed6ef672c9a3acafb81d0c068da055a063ba51491d23` |
| Claude Code | `aa40dc9d785789b9ce1cc118ff1e9f8a1a7c302d` | `1d70f775ae25eab8260131820bc2b6abb242ac41fb674e71351886b6572cf691` |

## Historical 0.9.2 snapshots — retained, not current install targets

Canonical build source: `768fd7e86c628c909aa3c763260657b0a7d7b2a1` (tag
`v0.9.2`). The `v0.9.2-codex` / `v0.9.2-claude` tags remain unchanged; the
commits are listed on the [`v0.9.2` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.9.2).

| Provider | Immutable distribution commit | Deterministic builder ZIP SHA-256 |
| --- | --- | --- |
| Codex | `c8381e2132ce33aa77989f5ceb1de89bde23bbdf` | `15b525eb778ab846a298c645d921a647a00f768eb3b224d3e865da6cb18767d6` |
| Claude Code | `2dd905f0426d0dd3cfdc5dafdcf8a13738ab9ae0` | `e78574b6f4401eff506cb965d515f8696cf452d72524b38ef0bea5a770857817` |

## Historical 0.8.0 snapshots — retained, not current install targets

Canonical build source: `a3902d099acf1f9a981be224ed655577fa211d2c` (tag
`v0.8.0`). The `v0.8.0-codex` / `v0.8.0-claude` tags remain unchanged; the
commits are listed on the [`v0.8.0` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.8.0).

| Provider | Immutable distribution commit | Deterministic builder ZIP SHA-256 |
| --- | --- | --- |
| Codex | `12bba4abea1987319cfd6c8fe13615ddf2e6a1e4` | `736b98573e3d8c925a09755b529d9d416c29f93a83626692b1218a0ba86cf215` |
| Claude Code | `23e76af2c810b40a920ccd230e6190747c34ebfb` | `019fd9313c61146f53229dc06fcec38b16921cffb11233c0070fcb4ce9e6d0d2` |

## Historical 0.7.1 snapshots — retained, not current install targets

Canonical build source: `4725bfc45b2632cbbc576846e0ecac14741e9962` (tag
`v0.7.1`). The `v0.7.1-codex` / `v0.7.1-claude` tags remain unchanged; the
commits are listed on the [`v0.7.1` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.7.1).

| Provider | Immutable distribution commit | Deterministic builder ZIP SHA-256 |
| --- | --- | --- |
| Codex | `92219377c1cec00d79f50c2dc7de8a57ee10995e` | `0675dc449ee212739a0ebbd4009a14f409a8a61222dc3f41b2b0ec149b6de17d` |
| Claude Code | `d863fe02eaf906e0bcfdd1aa44f4ab0ac6da5ac3` | `e9749e24b034b99fd018e5251488c8e389dbe12393ce6e992efdeb1dc6472388` |

## Historical 0.7.0 snapshots — retained, not current install targets

Canonical build source: `afc4901e943263c7b5cddaa300b3d853a365552c` (tag
`v0.7.0`). The `review/codex-0.7.0` and `review/claude-0.7.0` refs and the
`v0.7.0-codex` / `v0.7.0-claude` tags remain unchanged; the commits are
listed on the [`v0.7.0` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.7.0).

| Provider | Immutable distribution commit | Deterministic builder ZIP SHA-256 |
| --- | --- | --- |
| Codex | `6e30038802e35a18888f5c16ab489150a6ea5553` | `b311bd6f4df76de188e7c1b4b1738cf299d3e99d017fbd6b3b35e61ca0055765` |
| Claude Code | `e1c9da8165fc8ce7d056cc70ba0dfb6db65f3c31` | `f738560fcd6acd3982b0a160142e40b368fbdcdf7426de2f7a1c455d8370803c` |

## Historical 0.6.0 snapshots — retained, not current install targets

Canonical build source: `4ba0b131df7dc0ea295b128350c8d012dec8cf79` (tag
`v0.6.0`). The `review/codex-0.6.0` and `review/claude-0.6.0` refs and the
`v0.6.0-codex` / `v0.6.0-claude` tags remain unchanged; the commits are
listed on the [`v0.6.0` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.6.0).

| Provider | Immutable distribution commit | Deterministic builder ZIP SHA-256 |
| --- | --- | --- |
| Codex | `267f4a8dce996224947ca230c0f00d674c6768a1` | `ce7a5201a2704264e33ba490c98c04ea767cd83890313a849da56df34fa46f59` |
| Claude Code | `6c7a3c6832d55a14bbd4e24a56fc347ab67553b7` | `17e8d9fdd86d57875a96013abb7153a0a88bfb7c30b9f35c44fbb7f384b36489` |

## Historical 0.6.0a2 snapshots — retained, not current install targets

Canonical build source: `6af91f2873c9c3bf3c1975dd2f486742a0881dbe` (tag
`v0.6.0a2`). The `review/codex-0.6.0a2` and `review/claude-0.6.0a2` refs and the
`v0.6.0a2-codex` / `v0.6.0a2-claude` tags remain unchanged; the commits are
listed on the [`v0.6.0a2` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.6.0a2).

| Provider | Immutable distribution commit | Deterministic builder ZIP SHA-256 |
| --- | --- | --- |
| Codex | `79435f04d3ff7d676c0d15e6ad91ef931e4e78e8` | `44f75c9c7dbeed44bd4fb1ac0a6a98f747423f6715e2b41fe864f650c3ac86ff` |
| Claude Code | `188a396820f71e216ceeb9fd31443ee1edf87b9a` | `4fe9337d3c498a5df10a17e52855fc7708492ffcecc1a722d34596ae3f8d761d` |

## Historical 0.6.0a1 snapshots — retained, not current install targets

Canonical build source: `30a0fb63c61bc4600eb0808889af1aeefe4cd25d` (tag
`v0.6.0a1`). The `review/codex-0.6.0a1` and `review/claude-0.6.0a1` refs and the
`v0.6.0a1-codex` / `v0.6.0a1-claude` tags remain unchanged; the commits are
listed on the [`v0.6.0a1` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.6.0a1).

| Provider | Immutable distribution commit | Deterministic builder ZIP SHA-256 |
| --- | --- | --- |
| Codex | `fd65105ef149215e3dcf3c3806be6e111ba8f4a9` | `72047a945fde421402a0d4c8eb9e9328fc5afb2289c90d2ab6e5b622fca6364b` |
| Claude Code | `22f9d0e4d2b8e55c29ad2ef17cf0fc554dedce3f` | `0b5ba751506e014a421ded19b17aafc569c6825e2bec8cfa3ff01d94cf5f6634` |

## Historical 0.5.0a4 snapshots — retained, not current install targets

Canonical build source: `580a620c8491995e14d8179297843c6ee3f6a742` (tag
`v0.5.0a4`). The `review/codex-0.5.0a4` and `review/claude-0.5.0a4` refs and the
`v0.5.0a4-codex` / `v0.5.0a4-claude` tags remain unchanged; the commits are
listed on the [`v0.5.0a4` GitHub release](https://github.com/keitruong191/KKdesign-kit/releases/tag/v0.5.0a4).

| Provider | Immutable distribution commit | Deterministic builder ZIP SHA-256 |
| --- | --- | --- |
| Codex | `26a0c15c97a80f431dbb22760f9640781aca24e3` | `2ca88599028506753a573436ea33dd225f13e946e6b6e92bcd2428d5c5a45ada` |
| Claude Code | `0068542c329b4f94f69c6546b95a3e7e6d4fc94a` | `cba309dc6630ad8844bdcf543c9ac25744380368ddf926a9b49a6179157b8527` |

## Historical 0.5.0a3 snapshots — retained, not current install targets

Canonical build source: `df2e7ab369441bb9c2c499ae13dbf454dd80a1c9`.
The `review/codex-0.5.0a3` and `review/claude-0.5.0a3` refs remain unchanged
for historical review; `0.5.0a3` has no release tags. The owner's record is the
[PR #27 description](https://github.com/keitruong191/KKdesign-kit/pull/27),
section **0.5.0a3 distribution commits**.

| Provider | Immutable distribution commit | Deterministic builder ZIP SHA-256 |
| --- | --- | --- |
| Codex | `000139161d35dd65b0178aba0fb6fc8dd8a13692` | `e2b3fff046ae57a7eed0a0066e36e5ccbacdef6d2de418903538d7d1d8f829ba` |
| Claude Code | `657594011d3d694b055eab48d4f6f1623a1f6799` | `1b20f2ca1a390149343722d17e7934184afbcdb12df45f6c7cf96850c6004d1f` |

## Historical 0.5.0a2 snapshots — retained, not current install targets

Canonical build source: `7d083e35e099b2b88cdf26ea9f279a1d1f0d4143`.
The `review/codex-0.5.0a2` and `review/claude-0.5.0a2` refs remain unchanged
for historical review. Their bundle verifier rejects the host's `.in_use/`
marker in an installed Claude plugin cache; that is fixed in `0.5.0a3`.
The owner's record is the [PR #22 description](https://github.com/keitruong191/KKdesign-kit/pull/22),
section **0.5.0a2 distribution commits**.

| Provider | Immutable distribution commit | Deterministic builder ZIP SHA-256 |
| --- | --- | --- |
| Codex | `f49151a3b21501f52843385f5fce769009df39d2` | `f43df3730f10cd8cf0ae7c2f08a02238374349f5e4454d0c3b0f5ba2e146b2e5` |
| Claude Code | `ec7fd565558b8adb065557382aa68d547dec13c6` | `a3b51041523a1ecde4547f454db0abe17e088fa6a2be9a8de19a778e1c94b74a` |

## Historical 0.5.0a1 snapshots — retained, not current install targets

Canonical build source: `a9a51940746e6940e038792a1e4a7e9f7e2d2587`.
The older `review/wwa11-codex-0.5.0a1` and `review/wwa11-claude-0.5.0a1` refs
remain unchanged for historical review.

| Provider | Immutable distribution commit | Deterministic builder ZIP SHA-256 |
| --- | --- | --- |
| Codex | `e108483e7756e3ad4167531b524667a5f0beadb9` | `5284c352873a37141e1f14584a130358093d04e1280ade085781b6d35e4fd582` |
| Claude Code | `bea7e433f4f576068bcf2eec15317d7d73e5e065` | `e535ee44a5574d576fbb20ee2b2766e9fe23228a690a56a34342d5d11271e2a6` |

Historical public inventories: [Codex](https://github.com/keitruong191/KKdesign-kit/blob/e108483e7756e3ad4167531b524667a5f0beadb9/PROVENANCE.json),
[Claude](https://github.com/keitruong191/KKdesign-kit/blob/bea7e433f4f576068bcf2eec15317d7d73e5e065/PROVENANCE.json).
ZIP hashes describe builder outputs, not GitHub release assets.

## Provenance and maintenance

The canonical workflow remains in the integration/task source branch. Each
provider's ZIP is generated by its existing `scripts/build_*_marketplace.py`
from one clean canonical commit, extracted unchanged and committed on a new
parentless distribution branch. Distribution snapshots are packaging outputs,
not a second maintained workflow source. Do not edit the generated plugin.
`PROVENANCE.json` records canonical commit, builder, version, archive SHA-256
and every extracted file's SHA-256. Its inventory excludes itself. Bundle
verification additionally checks the skill's canonical resource inventory.
Hashes verify bytes, not publisher identity or human approval.

Before publication inspect the builder allowlist and every output path, scan
for private data/credentials/local paths, verify both extracted skill bundles,
and verify that only the built catalog/plugin tree plus provenance is staged.
The canonical collector's [privacy exclusions](../references/packaging.md#public-skill-versus-private-project-kit)
apply inside resource directories as well as at the source root. They are not
a secret-content scanner; Git ignore rules alone do not make an artifact safe.
Use a new review ref if one already exists; inspect history first and never
force-push or overwrite another publisher's work. Publish only those new refs,
without merging main/integration. Tags and the release come afterwards, from
the [release tags](#release-tags) workflow only. Follow-up evidence
can name a distribution commit only after it exists; that evidence-only source
commit is deliberately not recursively embedded in its own snapshot.

## Release tags

After both snapshots for a version are published and reviewed, the owner
dispatches the `Marketplace release tags` workflow from `main` with the two
distribution commits. It is the only workflow that creates marketplace tags.
Before creating anything it checks that each commit's `PROVENANCE.json` names
its provider, that both snapshots and their catalogs carry the same version,
that both were built from the same canonical commit, that `manifest.json` at
that commit has the version and that `main` contains it, and that no tag or
release for the version exists. After `release-approval` it creates three tags
that never move and a draft release that lists them with the install commands:

| Tag | Points at |
| --- | --- |
| `v<version>` | The canonical source commit both snapshots were built from |
| `v<version>-claude` | The published Claude Code marketplace snapshot |
| `v<version>-codex` | The published Codex marketplace snapshot |

A draft is not publication; the owner publishes the release after native
install verification. The historical `Approved portable release` workflow
creates no marketplace tags and is not dispatched for marketplace releases
([legacy maintenance](legacy-maintenance.md#historical-release-workflow)).
To check inputs without creating anything, a maintainer can run
`python3 -I -B scripts/release_tags.py --repo keitruong191/KKdesign-kit --claude-commit <sha> --codex-commit <sha>`
with an authenticated `gh`.

Native updates remain provider-owned. Review branches may move in future only
under explicit review and normal fast-forward publication; a commit pin stays
on its snapshot. A same-version payload change may remain cached by a provider,
so publish a new version for changed plugin bytes. Catalog names are stable;
a profile cannot register two different sources with the same marketplace name.
Remove the old registration before intentionally selecting another snapshot.
No auto-update behavior, production approval or official directory listing is
promised. Private runtime caches and project data remain outside plugin ownership.

Provider references: [Codex native plugins](https://learn.chatgpt.com/docs/plugins)
and native `codex plugin marketplace add --help` (`--ref`);
[Claude Git source refs](https://code.claude.com/docs/en/plugins/host-marketplace).
