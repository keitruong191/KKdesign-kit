# Historical standalone maintenance

For maintainers of existing standalone copies only. This is not a current
installation channel, plugin lifecycle or Setup fallback. New users follow
[marketplace onboarding](installation.md). Prefer Setup's
[consented migration](../references/setup.md#standalone-conflicts-and-migration)
when moving an intact managed copy to a native plugin; preserve modified or
unmanaged copies for owner inspection. The commands below require Python 3.9+
and the historical source/installed maintenance script.

## Inspect, update, rollback, uninstall

Use the same `--harness`, `--scope`, `--project` (and `--home` if overridden)
for lifecycle operations:

```sh
python3 -I -B scripts/kkdesign_install.py inspect --harness codex --scope project --project "/path/to/project with spaces"
python3 -I -B scripts/kkdesign_install.py update --harness codex --scope project --project "/path/to/project with spaces" --source "/path/to/new extracted/kkdesign-kit"
python3 -I -B scripts/kkdesign_install.py rollback --harness codex --scope project --project "/path/to/project with spaces"
python3 -I -B scripts/kkdesign_install.py uninstall --harness codex --scope project --project "/path/to/project with spaces"
```

Identical payload bytes are unchanged; a different payload uses `update`.
Updates retain one previous version. Rollback swaps current and previous, so it
can be undone. Managed runtime environments live only in the user's private
cache, shared across harnesses/projects with the same requirements. Project
markers and project-supplied executable paths are not trusted as provenance.
State records the corresponding trusted runtime; runtime-enabled updates and
rollback reuse or provision it under a shared cache lock before commit.
Uninstall removes owned skill/state records but deliberately retains the shared
user cache. Remove a retained runtime manually only after confirming no other
installation needs it. Project DESIGN.md, lessons, profiles, task
history, unrelated settings and credentials are not managed.

The uninstall result reports `runtimeReady: false` and, when a cache exists,
`retainedRuntimeRoot` to identify the preserved directory. The installer does
not erase the external environment; manual removal is safe only after confirming
it is no longer shared or needed.

The historical target is `<BASE>/.agents/skills/kkdesign-kit` for Codex or
`<BASE>/.claude/skills/kkdesign-kit` for Claude Code. Installer
ownership and lifecycle state are kept outside that discovery directory under
`<BASE>/.kkdesign-kit/installations/<harness>/`, including `state.json` and
`previous/`. Runtime bytes and creation markers live separately in the private
user cache `~/.kkdesign-kit/runtimes/`, never in project installation state.
Project-scope writes therefore include that user cache as well as the selected
project's skill and ledger; personal scope uses the user base for both.

SHA-256 covers the installed skill tree and the transport checksum covers the
ZIP. They detect corruption or modification but are not publisher signatures
and do not establish authenticity. Acquire from a trusted source.

## Historical source-only maintainer commands

These Python 3.9+ commands are retained for source-checkout or historical portable
bundle maintenance. They are not the installed-plugin package/verify route and
must not be used as a plugin Setup or distribution fallback:

```sh
python3 -I -B scripts/kkdesign_install.py package --output "$OUTPUT_ZIP"
python3 -I -B "$EXTRACTED_SKILL_DIR/scripts/kkdesign_install.py" verify --source "$EXTRACTED_SKILL_DIR"
```

These packaging/verification operations use the standard library and do not
establish runtime readiness.

## Historical release workflow

The repository's manually dispatched `Approved portable release` workflow runs
only from `main` after PR review/merge. It builds the `0.5.0a3` ZIP and transport
`.sha256` outside the source, uploads temporary workflow artifacts, and exercises
actual loopback HTTP downloads on Ubuntu and macOS for both harnesses/scopes,
fresh-shell helpers, update, rollback and uninstall. The final job uses the
`release-approval` environment: configure required reviewers in repository
settings before dispatch. After approval it creates the tag `v<version>` on the
released source commit and, when the optional `claude_distribution_commit` and
`codex_distribution_commit` inputs name already published marketplace
snapshots whose catalog version matches, the tags `v<version>-claude` and
`v<version>-codex`. It checks every tag and the release first and refuses to
move or overwrite any of them. Then it creates a new **draft** release for the
`v<version>` tag; it never overwrites assets. Draft creation is not
publication.
This historical workflow is not the marketplace release path. Do not dispatch it
or publish a curl/standalone installation channel for marketplace onboarding.
Owner-approved marketplace publication and exact native install verification
remain separate pending work in the [handoff](verification/onboarding.md).

For the same real-download check locally, run
`python3 -B scripts/smoke_bootstrap.py` from the source checkout. It uses only
synthetic temporary projects/homes and actual pip provisioning. Its loopback
transport override is `KKDESIGN_BOOTSTRAP_TEST_BASE_URL`; this is maintainer
verification, not evidence of public release availability or native discovery.
