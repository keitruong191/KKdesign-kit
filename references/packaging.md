# Package the kit

For provider marketplace artifacts, use the maintainer builders and native
review flows for [Claude Code](../docs/claude-marketplace.md) and
[Codex](../docs/codex-marketplace.md).
It reuses this package's canonical allowlisted resources. The portable package
and release workflow below are legacy and are not a plugin installation or
Setup fallback. Building an artifact does not authorize release/publication.

Run the package command through the verified runtime prepared by Setup, using
the `$KK` launcher from [helpers.md](helpers.md) (Windows: its PowerShell form):

```sh
$KK kkdesign_install package --output "$OUTPUT_ZIP"
```

Ask for an output location only when none can be inferred from the user's request.
Output must be outside the installed skill. Existing files are never overwritten.
The archive contains a single `kkdesign-kit/` directory and `bundle.json` with
SHA-256 for every payload file. Installed-plugin helper invocation requires the verified private runtime, with
no system Python, activation or special CWD. Creating a portable artifact does
not install a plugin or authorize a standalone distribution fallback. Resource
selection and its privacy limits are described below.

## Verify after clean extraction

Extract into an empty directory and set `EXTRACTED_SKILL_DIR` to its absolute
`kkdesign-kit/` directory. From an unrelated working directory, run `$KK` with
`SKILL_DIR` replaced by `EXTRACTED_SKILL_DIR`, so the EXTRACTED entrypoint and
dispatcher are used:

```sh
$KK kkdesign_install verify --source "$EXTRACTED_SKILL_DIR"
```

This verifies the existing private caches and never provisions. Missing or
untrusted runtime state requires explicit Setup/inspection, not PATH Python or
a project executable. See [helper invocation](helpers.md) for error handling.

`manifest.json` declares the version, command capabilities and required resources.
`bundle.json` pins every payload file by SHA-256. Verification checks exact file
inventory, required paths and matching versions without repairing the bundle.
Run from an unrelated working directory to check relocation. A modified, missing
or additional file fails integrity. These checks do not establish publisher identity.
For a transport checksum, compute SHA-256 of the ZIP itself; the `package` result
prints that digest. Two packages from identical input bytes are byte-identical.

## Historical source-only maintainer commands

These Python 3.9+ commands are retained for source-checkout or historical portable
bundle maintenance. They are not the installed-plugin package/verify route and
must not be used as a plugin Setup or distribution fallback:

```sh
python3 -I -B scripts/kkdesign_install.py package --output "$OUTPUT_ZIP"
python3 -I -B "$EXTRACTED_SKILL_DIR/scripts/kkdesign_install.py" verify --source "$EXTRACTED_SKILL_DIR"
```

These packaging/verification operations use the standard library. They do not
establish runtime readiness or permission to install or publish.

## Historical release workflow

The repository's manually dispatched `Approved portable release` workflow runs
only from `main` after PR review/merge. It builds the `0.5.0a3` ZIP and transport
`.sha256` outside the source, uploads temporary workflow artifacts, and exercises
actual loopback HTTP downloads on Ubuntu and macOS for both harnesses/scopes,
fresh-shell helpers, update, rollback and uninstall. The final job uses the
`release-approval` environment: configure required reviewers in repository
settings before dispatch. It creates a new **draft** release for `v0.5.0a3` and
refuses an existing release; it never overwrites assets. Draft creation is not
publication. This PR does not authorize dispatch, tag creation or publication.
This historical workflow is not the marketplace release path. Do not dispatch it
or publish a curl/standalone installation channel for marketplace onboarding.
Owner-approved marketplace publication and exact native install verification
remain separate pending work in the [handoff](../docs/verification/onboarding.md).

For the same real-download check locally, run
`python3 -B scripts/smoke_bootstrap.py` from the source checkout. It uses only
synthetic temporary projects/homes and actual pip provisioning. Its loopback
transport override is `KKDESIGN_BOOTSTRAP_TEST_BASE_URL`; this is maintainer
verification, not evidence of public release availability or native discovery.

## Public skill versus private project kit

This command packages only the reusable skill's allowlisted scripts and public
resource directories. It never walks the selected product project or surrounding
workspace. Private project kits and task evidence stay in their selected project.

Within `agents/`, `references/`, `docs/`, `schemas/`, `templates/` and `examples/`,
collection skips hidden files/directories, dependency/cache/build trees, known
credential filenames, key containers, logs, ZIPs and Python bytecode. Excluded
directories are pruned before traversal; their contents are not read or deleted.
Public provider descriptors/catalogs are handled separately by the native
builders and remain included. A required resource that matches an exclusion
fails packaging rather than silently producing an incomplete kit.

For an existing receipted bundle, integrity is checked first. Private entries
inside those resource directories then refuse repackaging; the command does not
repair the receipt or silently remove its listed files.

This is a path-based guard, not a secret-content scanner. A secret in an ordinary
public-looking filename can still be collected. Keep private captures, profiles,
credentials and raw task evidence out of all public resource directories; build
from reviewed clean input and inspect every output inventory. Git ignore rules
alone do not define the archive's contents.

Local assistant state and development sessions belong outside Git tracking.
Ignoring a path does not remove existing tracked files or historical commits.
A project archive/export needs its own explicit content scope and distribution
authorization; `package` grants neither and never uploads an artifact.
