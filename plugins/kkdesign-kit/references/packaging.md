# Package the kit

`package` is a maintainer-only command. It builds a portable ZIP of this
package's canonical allowlisted resources for inspection or archiving; it is not
a plugin installation, Setup fallback, release or publication channel. Provider
marketplace artifacts use the maintainer builders and native review flows for
[Claude Code](../docs/claude-marketplace.md) and [Codex](../docs/codex-marketplace.md).
The standalone `update`/`rollback`/`uninstall` lifecycle, source-only
maintainer commands and the historical release workflow are legacy; see
[legacy maintenance](../docs/legacy-maintenance.md).

Run the package command through the verified runtime prepared by Setup, using
the `$KK` launcher from [helpers.md](helpers.md) (Windows: its PowerShell form):

```sh
$KK kkdesign_install package --output "$OUTPUT_ZIP"
```

Ask for an output location only when none can be inferred from the user's request.
Output must be outside the installed skill. Existing files are never overwritten.
The archive contains a single `kkdesign-kit/` directory and `bundle.json` with
SHA-256 for every payload file. Helper invocation needs no system Python,
activation or special CWD. Resource selection and its privacy limits are
described below.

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
A project archive/export needs its own explicit content scope; `package` never
uploads an artifact.
