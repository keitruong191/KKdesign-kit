# Setup in the agent

Read this guide from the host-supplied absolute skill directory (`SKILL_DIR`).
Opening the menu or installing the plugin never authorizes provisioning. Show
**Plugin: loaded**, **Runtime: not checked / Setup required** and **External
tools: unverified** separately. Reading the menu needs no shell or Python.

Run Setup only when the user explicitly chooses it. Pass the selected
project's absolute root (never the executor CWD) as
`--project-root "$PROJECT_ROOT"` (Windows: `-ProjectRoot $PROJECT_ROOT`) on every
Setup call. Without it only user-scope discovery runs and the result reports
`project-scope-unchecked`: runtime readiness, not proof that the project has no
duplicate installation. `SKILL_DIR` is the absolute directory containing the
activated SKILL.md (including Codex's nested layout); never infer it from CWD.
These are agent execution steps, not terminal homework for the user.

1. **Check the session.** Without local execution, stop: "Setup needs a local
   session that allows execution and user-cache writes. Open the installed
   plugin in an authorized local provider session." If host policy denies
   execution, report it and ask the administrator for an approved environment;
   never disable policy or retry a denial.
2. **Run the OS entrypoint.** Identify the OS with the local executor. On macOS
   and GNU/Linux, even when system Python exists:

   ```sh
   /bin/sh "$SKILL_DIR/scripts/kkdesign_setup_posix.sh" --package-root "$SKILL_DIR" --project-root "$PROJECT_ROOT"
   ```

   On native Windows use Windows PowerShell 5.1, even if the executor defaults
   to PowerShell 7:

   ```powershell
   & "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -File "$SKILL_DIR\scripts\kkdesign_setup_windows.ps1" -PackageRoot "$SKILL_DIR" -ProjectRoot "$PROJECT_ROOT"
   ```

   Neither needs Python, Node, WSL, Git Bash or dev tools on PATH (a pinned
   CPython replaces system Python; never send the user to manual
   installation). Linux needs host
   curl, GNU tar/coreutils and glibc 2.28+ on x86_64/ARM64 (musl or other CPUs
   fail before download). Windows targets x64/ARM64 with native tar (10 1803+).
   If the host blocks scripts or executables, report that policy and stop;
   never add ExecutionPolicy bypass flags, change policy or unblock files.
   Native acceptance: [macOS](../docs/verification/macos-runtime.md),
   [Linux](../docs/verification/linux-runtime.md),
   [Windows](../docs/verification/windows-runtime.md).
3. **Explain and ask.** The entrypoint reports checking, then either verifies an
   existing trusted runtime or returns `consent-required` without any KKdesign
   runtime/state write, download, venv creation or new-runtime execution.
   Explain plainly the returned cache location, downloads, purpose and
   permissions, including the pinned CPython 3.12.12 archive (Astral
   python-build-standalone 20251014; source and SHA-256 pinned in the
   entrypoint) under `~/.kkdesign-kit/bootstrap/`, verified with curl/tar/SHA-256
   on POSIX or .NET HTTPS/native tar/SHA-256 on Windows. For example:

   "KKdesign needs to create a private Python environment and download its
   validation dependencies from the package index. It will store them at
   [returned location], outside your project and the plugin. This needs network
   access, writes to your user cache and local execution, with no admin access
   or changes to system Python or shell settings. May I proceed?"

   Wait for an explicit yes. A Setup request, install, schema pass or tool
   approval is not consent. On refusal or cancel, stop. After yes, rerun the
   same entrypoint with `--consent` (Windows: `-Consent`), which carries the
   agent's observed permission; no file or test establishes human approval.
4. **Show progress.** Turn streamed JSON phases into short updates: checking →
   consent required → downloading pinned Python → preparing runtime (venv and
   `requirements.txt` in the private user cache, bounded subprocesses) →
   verifying helpers → complete or failed. No standalone installer or hooks run.
5. **Use the result.** Call helpers through the entrypoint's helper mode per
   [helper invocation](helpers.md); the dispatcher checks runtime ownership,
   requirements and receipt on every call, so new sessions need no remembered
   path, activation or repeated Setup. Helper mode never provisions; a missing
   or changed cache needs explicit Setup/repair.
6. **Report.** Only `ready`, after real synthetic workspace materialization and
   dependency-backed helper validation, establishes runtime readiness. Reuse
   re-verifies the cache and reruns helpers without download or new consent.
   External tools stay **unverified** until connected and tested; helper checks
   prove neither provider behavior, design quality nor human approval.

**Failures** return `runtime: error` with a code, diagnostic and next action.
Map network/package-index errors to restoring approved network access, cache
write errors to writable user storage, and policy errors to an
administrator-approved session. Stop and resolve the cause before retrying.
Preserve caches on trust/ownership errors; never execute a project-provided
runtime path or silently repair an unowned cache. A failed new runtime removes
only its own incomplete files and never records ready. A directory or old
standalone marker is not verification.

## Standalone conflicts and migration

Setup discovers both harnesses' user, selected-project and ancestor skill
locations plus legacy Codex skills and Claude command files, reporting location,
scope, version, ownership and reason. It never picks a version silently. A missing or
invalid ledger, symlink, unsafe ownership, modified bytes or unmanaged copy is a
conflict: preserve it and ask the owner to resolve it. Never force-delete,
overwrite or create an alias/fallback copy.

For intact managed copies, show the target plugin location/version and every
standalone location/version, then ask to migrate. Migration moves each copy and
its ledger into that owner's `.kkdesign-kit/installations/<harness>/migrated/`
archive, keeping all bytes, backups, project data and runtime caches, without
the old uninstall. Refusal changes nothing. Runtime consent and migration
consent are separate.

After explicit consent for **all** disclosed locations, rerun Setup with the
same project root and one `--migrate "ABSOLUTE_LOCATION"` per copy. Inside
native Windows PowerShell 5.1 use `-Migrate @('LOCATION', 'ANOTHER')`; `-File`
does not forward arrays, so from another executor host use `-Command`:

```powershell
$quote = { param($value) "'" + $value.Replace("'", "''") + "'" }
$list = ($locations | ForEach-Object { & $quote $_ }) -join ','
$invoke = "& {0} -PackageRoot {1} -ProjectRoot {2} -Migrate @({3})" -f `
    (& $quote "$SKILL_DIR\scripts\kkdesign_setup_windows.ps1"), `
    (& $quote $SKILL_DIR), (& $quote $PROJECT_ROOT), $list
& "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command $invoke
```

Add the runtime consent flag (Windows: append ` -Consent` to `$invoke`) only
when runtime acquisition was separately authorized. Before moving anything,
Setup requires a verified bundle/matching plugin descriptor, trusted runtime and
real helper validation, then locks and rechecks every owner; changes,
new conflicts or busy owners stop it, and move failures restore copies and
ledgers. After an interruption the owner inspects retained locks/archives.

Only `migration.status=migrated` means deactivation is complete. Open a fresh
provider session so cached discovery drops old registrations. Plugin
registration/enablement stays under provider control; never use the archived
standalone installer.

## Native update, enable/disable and removal

Use the provider's plugin controls for update, enable/disable and uninstall,
never the historical standalone installer. Install/update/enable is not consent
to provision. After an update (and any restart the host needs), run Setup
without the consent flag before using workflows.

A version change alone reuses a compatible runtime after full cache
verification and real helper checks. Compatibility is keyed on the exact
`requirements.txt` digest and bundled `RUNTIME_CONTRACT` version; a change
selects a new private cache and asks consent first. Declining keeps old caches,
but the new package cannot run helpers with the old environment; the dispatcher
enforces this even if Setup was skipped.

Enable/disable only changes host availability. Uninstall removes what the
provider removes; project design data, lessons, task history and shared private
runtime/bootstrap caches are kept, with no automatic garbage collection or
custom uninstall/rollback. Reinstall re-runs the same cache checks; an unowned
or corrupt cache stays an error, even with consent, and is never overwritten.

## Trust boundary

Cached CPython is reused only after checking its archive and full
file/link/directory inventory; Windows also checks NTFS ownership and ACLs,
rejects reparse points and creates storage with a protected DACL. The
user-owned private cache is the trust boundary: hashes detect corruption, not
publisher identity or a same-account attacker, so install only from a trusted
provider or reviewed source. On conflicts or checksum failures, preserve data
and stop; never delete a suspicious cache or fall back to another interpreter.
Cache retention never grants tool authentication or approval. Provider/OS
acceptance is separate from coding checks: see the
[support matrix](../docs/compatibility.md) and
[acceptance handoff](../docs/verification/onboarding.md).
