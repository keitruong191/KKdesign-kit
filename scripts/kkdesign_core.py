#!/usr/bin/env python3
"""Portable Stage-A contracts. Does not call an agent, Figma, Git, or memory."""
import argparse
import datetime as dt
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import sys
from typing import NamedTuple
from urllib.parse import unquote, urlsplit
import time
import uuid

ROOT = Path(__file__).resolve().parent.parent
LESSON_HEADING = re.compile(r'^### (DL-\d{3}) · (.+)$', re.M)
LESSON_META = re.compile(r'<!-- kkdesign-lesson (\{[^\n]+\}) -->')
KINDS = {'task-template': 'task', 'design-task': 'task',
         'task-evidence': 'task-evidence', 'lesson-index': 'lesson-index',
         'product-profile': 'product-profile'}


def package_version():
    """Return the installed package version from manifest.json, or None if unavailable."""
    try:
        version = load(ROOT / 'manifest.json').get('version')
    except (OSError, ValueError, AttributeError):
        return None
    return version if isinstance(version, str) and version else None


def sha256(data):
    """Hex SHA-256 of bytes."""
    return hashlib.sha256(data).hexdigest()


digest = sha256


def json_bytes(value, sort_keys=False):
    """Canonical on-disk JSON: UTF-8, two-space indent, non-ASCII kept, trailing LF."""
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=sort_keys) + '\n').encode('utf-8')


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def save(path, data):
    atomic_write_bytes(path, json_bytes(data))


def _fsync_directory(directory):
    if os.name == 'nt':
        return
    fd = os.open(str(directory), os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_new_file(path, data):
    """Create path exclusively (FileExistsError if present) and durably write data to it.

    A file this call created is removed again if writing it fails.
    """
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0)
    fd = os.open(str(path), flags, 0o666)
    try:
        with os.fdopen(fd, 'wb') as stream:
            fd = None
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        if fd is not None:
            os.close(fd)
        try:
            os.unlink(str(path))
        except OSError:
            pass
        raise


def _publish_no_clobber(source, target):
    """Atomically give a complete file at source the name target; False if target exists.

    On success source no longer exists. Uses rename on Windows (which never replaces) and a
    hard link on POSIX; filesystems without hard links fall back to reserving target with an
    exclusive create and then replacing the reservation.
    """
    if os.name == 'nt':
        try:
            os.rename(source, target)
        except FileExistsError:
            return False
        return True
    try:
        os.link(source, target)
    except FileExistsError:
        return False
    except OSError as exc:
        if exc.errno not in (errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EMLINK,
                             errno.EXDEV, errno.ENOSYS):
            raise
        try:
            os.close(os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666))
        except FileExistsError:
            return False
        os.replace(source, target)
        return True
    os.unlink(source)
    return True


def atomic_write_bytes(path, data, temp=None, overwrite=True):
    """Durably write data to path; readers see the old file or the complete new one.

    The bytes go to a temporary file in the destination directory (a unique name unless a
    caller-owned ``temp`` path is given; it must not exist), are flushed and fsynced, and the
    temporary file is renamed over path. The temporary file is removed on failure. With
    ``overwrite=False`` an existing path is never replaced (FileExistsError).
    """
    path = Path(path)
    temp = Path(temp) if temp is not None else path.with_name(
        '.' + path.name + '.' + uuid.uuid4().hex + '.tmp')
    _write_new_file(temp, data)
    try:
        if overwrite:
            os.replace(temp, path)
        elif not _publish_no_clobber(temp, path):
            raise FileExistsError(errno.EEXIST, 'Refusing to overwrite existing file', str(path))
    except BaseException:
        try:
            temp.unlink()
        except OSError:
            pass
        raise
    _fsync_directory(path.parent)


# Advisory lock files with safe stale-owner recovery.

class LockHandle(NamedTuple):
    path: Path
    record: bytes


def process_alive(pid):
    """Whether a local process ID is running. Raises OSError when it cannot be determined."""
    if os.name != 'nt':
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True
    # os.kill(pid, 0) terminates processes on Windows; query a handle instead.
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel.GetExitCodeProcess.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        if ctypes.get_last_error() == 87:
            return False
        raise OSError('Lock owner cannot be queried')
    try:
        status = wintypes.DWORD()
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(status)):
            raise OSError('Lock owner status is unavailable')
        return status.value == 259
    finally:
        kernel.CloseHandle(handle)


def _lock_record():
    record = {'nonce': uuid.uuid4().hex, 'hostname': socket.gethostname(), 'pid': os.getpid(),
              'createdAt': dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
              .replace('+00:00', 'Z')}
    return (json.dumps(record, sort_keys=True) + '\n').encode('utf-8')


def _sharing_retry(operation, *args):
    """Run a file operation, retrying Windows sharing violations for up to ~2 seconds.

    Windows refuses to rename, delete or sometimes read a file while another process has it
    open (WinError 32/5), or while it is pending deletion. Lock files are read by every
    contender, so these collisions are expected and brief; on other platforms the operation
    runs once. ``open()`` reports them through the C runtime as plain EACCES with no
    ``winerror``, so that shape is retried too.
    """
    for attempt in range(200):
        try:
            return operation(*args)
        except PermissionError as exc:
            if os.name != 'nt' or not _is_sharing_violation(exc) or attempt == 199:
                raise
            time.sleep(0.01)


def _is_sharing_violation(exc):
    winerror = getattr(exc, 'winerror', None)
    if winerror is None:
        return exc.errno == errno.EACCES
    return winerror in (5, 32)


def _read_lock(path):
    """Return (raw bytes for comparison, owner pid, hostname or None) or None if absent.

    Understands the current JSON record plus two legacy shapes: a file holding only a PID,
    and a directory holding an ``owner`` file with a PID. Raises ValueError if malformed.
    """
    legacy_directory = path.is_dir()
    try:
        if legacy_directory:
            raw = b'dir:' + _sharing_retry((path / 'owner').read_bytes)
            text = raw[4:]
        else:
            raw = text = _sharing_retry(path.read_bytes)
    except FileNotFoundError:
        if legacy_directory and path.is_dir():
            raise ValueError('lock owner is missing') from None
        return None
    except OSError as exc:
        raise ValueError('unreadable lock owner') from exc
    try:
        decoded = text.decode('utf-8').strip()
        if re.fullmatch(r'\d+', decoded):
            pid, host = int(decoded), None
        else:
            record = json.loads(decoded)
            pid, host = record['pid'], record['hostname']
            if not isinstance(record.get('nonce'), str) or not isinstance(host, str):
                raise ValueError('malformed lock record')
    except (UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
        raise ValueError('malformed lock record') from exc
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        raise ValueError('lock has an invalid process owner')
    return raw, pid, host


def _owner_is_stale(owner):
    """True only when the owner is verifiably a dead process on this host."""
    _, pid, host = owner
    if host is not None and host != socket.gethostname():
        return False
    return not process_alive(pid)


def _remove_lock_entry(path):
    if path.is_dir():
        for child in path.iterdir():
            if child.name != 'owner' or child.is_symlink() or not child.is_file():
                raise ValueError('Unexpected content in stale lock directory: ' + str(path))
        _sharing_retry((path / 'owner').unlink)
        _sharing_retry(path.rmdir)
    else:
        _sharing_retry(path.unlink)


def _take_stale_lock(path, seen, unverifiable):
    """Remove the stale lock whose raw bytes are ``seen`` without touching a newer lock.

    Recovery is serialized by an exclusive guard file and re-checks the lock under it. The
    stale lock is then renamed to a unique name and removed only if the renamed entry still
    holds the bytes judged stale; anything else is put back. Returns True when the caller
    should retry acquisition and False when another process holds or is recovering the lock.
    """
    guard = path.with_name(path.name + '.recover')
    record = _lock_record()
    temp = guard.with_name('.' + guard.name + '.' + uuid.uuid4().hex + '.tmp')
    _write_new_file(temp, record)
    try:
        guarded = _publish_no_clobber(temp, guard)
    finally:
        if temp.exists():
            temp.unlink()
    if not guarded:
        # A guard left by a crashed recoverer is cleared only if it is still unchanged.
        try:
            owner = _read_lock(guard)
            if owner is None:
                return True
            if _owner_is_stale(owner):
                current = _read_lock(guard)
                if current is not None and current[0] == owner[0]:
                    _sharing_retry(guard.unlink)
                    return True
        except (ValueError, OSError, OverflowError):
            pass
        return False
    try:
        # Under the guard only a dead owner's lock can be judged stale, and a new lock can
        # appear only once that one is gone, so re-checking here closes the read/rename race.
        try:
            current = _read_lock(path)
        except ValueError:
            return False
        if current is None or current[0] != seen:
            return True
        aside = path.with_name(path.name + '.stale-' + uuid.uuid4().hex)
        try:
            _sharing_retry(os.rename, path, aside)
        except FileNotFoundError:
            return True
        try:
            moved = _read_lock(aside)
        except ValueError:
            moved = None
        if moved is not None and moved[0] == seen:
            _remove_lock_entry(aside)
            return True
        # Another process's lock was moved: put it back without replacing a newer lock.
        try:
            if aside.is_dir():
                _sharing_retry(os.rename, aside, path)
                restored = True
            else:
                restored = _publish_no_clobber(aside, path)
        except OSError:
            restored = False
        if not restored:
            raise ValueError(unverifiable + ' (displaced lock kept at ' + str(aside) + ')')
        return False
    finally:
        _unlink_owned(guard, record)


def _unlink_owned(path, expected):
    """Unlink path if it still holds expected bytes; never raise."""
    try:
        if _sharing_retry(path.read_bytes) == expected:
            _sharing_retry(path.unlink)
    except OSError:
        pass


def acquire_lock(path, busy, unverifiable):
    """Create the lock file at path or raise ValueError(busy / unverifiable).

    The lock records a nonce, hostname, PID and timestamp. A lock whose owner is verifiably
    dead on this host is recovered safely; a live, foreign or unreadable owner is never removed.
    """
    path = Path(path)
    record = _lock_record()
    for _ in range(3):
        temp = path.with_name('.' + path.name + '.' + uuid.uuid4().hex + '.tmp')
        _write_new_file(temp, record)
        try:
            if _publish_no_clobber(temp, path):
                _fsync_directory(path.parent)
                return LockHandle(path, record)
        finally:
            if temp.exists():
                temp.unlink()
        try:
            owner = _read_lock(path)
            if owner is None:
                continue
            stale = _owner_is_stale(owner)
        except (ValueError, OSError, OverflowError) as exc:
            raise ValueError(unverifiable + ' (lock: ' + str(path) + ')') from exc
        if not stale:
            raise ValueError(busy)
        if not _take_stale_lock(path, owner[0], unverifiable):
            raise ValueError(busy)
    raise ValueError(busy)


def release_lock(handle):
    """Remove the lock only if it still holds this owner's record."""
    _unlink_owned(handle.path, handle.record)


def local_path(base, reference, boundary):
    """Resolve a local reference without escaping the project (including symlinks)."""
    parsed = urlsplit(reference)
    if parsed.scheme:
        if parsed.scheme != 'https' or not parsed.netloc:
            raise ValueError('Only HTTPS remote evidence is supported: ' + reference)
        return None
    if parsed.netloc or not parsed.path or Path(unquote(parsed.path)).is_absolute():
        raise ValueError('Expected project-relative evidence: ' + reference)
    target = (base / unquote(parsed.path)).resolve()
    if not target.is_relative_to(boundary.resolve()):
        raise ValueError('Reference escapes project: ' + reference)
    if not target.exists():
        raise ValueError('Missing reference: ' + reference)
    return target


def _validate_web_artifacts(project, task, require_delivery=False):
    """Return web artifact contract errors without launching or modifying anything."""
    if task.get('delivery') not in ('html_prototype', 'react_prototype'):
        return []

    project = Path(project).resolve()
    task_id = task.get('taskId')
    expected_root = 'design/prototypes/' + str(task_id)
    errors = []

    def relative_path(value, label):
        if not isinstance(value, str) or not value or '\\' in value:
            errors.append(label + ': expected a project-relative path')
            return None
        parsed = urlsplit(value)
        if parsed.scheme or parsed.netloc or parsed.query or parsed.fragment:
            errors.append(label + ': URLs are not project-relative paths')
            return None
        path = Path(value)
        if path.is_absolute() or any(part == '..' for part in value.split('/')):
            errors.append(label + ': absolute paths and traversal are not allowed')
            return None
        if path.as_posix() != value or value == '':
            errors.append(label + ': expected a normalized project-relative path')
            return None
        return path

    def checked_path(path, label, want):
        current = project
        for part in path.parts:
            current = current / part
            if current.is_symlink():
                errors.append(label + ': symlink paths are not allowed')
                return None
            if want == 'optional-directory' and current.exists() and not current.is_dir():
                errors.append(label + ': expected a directory')
                return None
        resolved = (project / path).resolve()
        if not resolved.is_relative_to(project):
            errors.append(label + ': path escapes project')
            return None
        if want == 'file' and not resolved.is_file():
            errors.append(label + ': expected an existing file')
        elif want == 'directory' and not resolved.is_dir():
            errors.append(label + ': expected an existing directory')

        return resolved

    destination = task.get('target', {}).get('destination') if isinstance(task.get('target'), dict) else None
    root_path = relative_path(destination, 'target.destination')
    if root_path is None:
        return errors
    if destination != expected_root or len(root_path.parts) != 3:
        errors.append('target.destination: must be exactly ' + expected_root)
        return errors
    artifact_root = checked_path(root_path, 'target.destination', 'optional-directory')

    handoff = task.get('handoff')
    artifacts = handoff.get('artifacts') if isinstance(handoff, dict) else None
    if artifacts is None:
        artifacts = []
    if not isinstance(artifacts, list):
        errors.append('handoff.artifacts: expected an array')
        return errors
    if require_delivery and not artifacts:
        errors.append('handoff.artifacts: web delivery requires at least one artifact')
    if artifact_root is None:
        return errors

    for index, artifact in enumerate(artifacts):
        label = 'handoff.artifacts[' + str(index) + ']'
        if not isinstance(artifact, dict):
            errors.append(label + ': expected an object')
            continue
        for field in ('entry', 'instructions'):
            rel = relative_path(artifact.get(field), label + '.' + field)
            if rel is None:
                continue
            resolved = checked_path(rel, label + '.' + field, 'file')
            if resolved is not None and not resolved.is_relative_to(artifact_root):
                errors.append(label + '.' + field + ': must be inside target.destination')
            if field == 'entry' and task.get('delivery') == 'html_prototype' and rel.suffix.lower() not in ('.html', '.htm'):
                errors.append(label + '.entry: HTML delivery requires an HTML entry')

        launch = artifact.get('launch')
        if not isinstance(launch, dict):
            errors.append(label + '.launch: expected an object')
            continue
        mode = launch.get('mode')
        if mode not in ('file', 'command'):
            errors.append(label + '.launch.mode: expected file or command')
        if task.get('delivery') == 'react_prototype' and mode != 'command':
            errors.append(label + '.launch.mode: React delivery requires command mode')
        if 'cwd' in launch:
            cwd = relative_path(launch['cwd'], label + '.launch.cwd')
            if cwd is not None:
                checked_path(cwd, label + '.launch.cwd',
                             'directory' if mode == 'command' else 'optional')
        elif mode == 'command':
            errors.append(label + '.launch.cwd: command mode requires a working directory')
        if mode == 'command':
            argv = launch.get('argv')
            if not isinstance(argv, list) or not argv or any(not isinstance(arg, str) for arg in argv):
                errors.append(label + '.launch.argv: command mode requires a nonempty string array')
    return errors


def build_lesson_index(design):
    design = Path(design).resolve()
    source = design / 'LESSON.md'
    raw = source.read_bytes()
    text = raw.decode('utf-8')
    headings = list(LESSON_HEADING.finditer(text))
    entries = []
    seen = set()
    for pos, match in enumerate(headings):
        lesson_id, title = match.groups()
        if lesson_id in seen:
            raise ValueError('Duplicate lesson ID: ' + lesson_id)
        seen.add(lesson_id)
        end = headings[pos + 1].start() if pos + 1 < len(headings) else len(text)
        section = text[match.start():end]
        meta = LESSON_META.findall(section)
        if len(meta) != 1:
            raise ValueError('Exactly one metadata block required: ' + lesson_id)
        record = json.loads(meta[0])
        if record.get('id') != lesson_id:
            raise ValueError('Lesson metadata ID mismatch: ' + lesson_id)
        if '<a id="' + lesson_id + '"></a>' not in text[max(0, match.start()-100):match.start()]:
            raise ValueError('Missing explicit lesson anchor: ' + lesson_id)
        if not re.search(r'\*\*(?:Verification|Kiểm chứng):\*\*', section):
            raise ValueError('Missing verification instructions: ' + lesson_id)
        entries.append(dict(record, title=title, anchor=lesson_id,
                            sectionHash=digest(section.encode('utf-8'))))
    if not entries:
        raise ValueError('LESSON.md has no machine-addressable lessons')
    return {'schemaVersion': '1.0.0', 'kind': 'lesson-index',
            'source': 'LESSON.md', 'sourceHash': digest(raw), 'lessons': entries}


def schema_errors(document, schema_file):
    from jsonschema import Draft202012Validator, FormatChecker
    schema = load(schema_file)
    Draft202012Validator.check_schema(schema)
    # Contracts are self-contained; never fetch schema references over the network.
    def walk(value):
        if isinstance(value, dict):
            if '$ref' in value and not value['$ref'].startswith('#/'):
                raise ValueError('Schema has non-local $ref: ' + str(schema_file))
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)
    walk(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    return [('/'.join(map(str, error.path)) or '$') + ': ' + error.message
            for error in validator.iter_errors(document)]


def is_task_evidence(document):
    """True when a JSON document claims to be a wrapped task-evidence record.

    Only such records are validated and citable as evidence. Other JSON in a task folder
    (raw captures, design-tool readbacks, payloads, unwrapped 0.5.x evidence) is history.
    """
    if not isinstance(document, dict):
        return False
    schema = document.get('$schema')
    return document.get('kind') == 'task-evidence' or (
        isinstance(schema, str) and schema.replace('\\', '/').rsplit('/', 1)[-1] == 'task-evidence.schema.json')


def validate_foundation(design, schemas=None):
    design = Path(design).resolve()
    boundary = design.parent
    schemas = Path(schemas).resolve() if schemas else design / 'schemas'
    errors, warnings = [], []
    lessons = {}
    profiles = {}
    checked = []

    def problem(label, operation):
        try:
            return operation()
        except (ValueError, OSError, KeyError, TypeError) as exc:
            errors.append(label + ': ' + str(exc))
            return None

    def check_ref(base, ref):
        return problem(str(base), lambda: local_path(base, ref, boundary))

    def check_document(path, family):
        document = problem(str(path), lambda: load(path))
        if not isinstance(document, dict):
            errors.append(str(path) + ': document must be an object')
            return None
        expected_schema = schemas / (family + '.schema.json')
        claimed_schema = document.get('$schema')
        if not claimed_schema:
            errors.append(str(path) + ': missing $schema')
        else:
            actual = problem(str(path), lambda: local_path(path.parent, claimed_schema, boundary))
            if actual != expected_schema.resolve():
                errors.append(str(path) + ': incorrect schema for ' + family)
        issues = problem(str(path), lambda: schema_errors(document, expected_schema))
        errors.extend(str(path) + ':' + issue for issue in (issues or []))
        checked.append(str(path.relative_to(design)))
        if issues is None or issues:
            return None
        return document

    index_path = design / 'lessons-index.json'
    index = check_document(index_path, 'lesson-index')
    generated = problem('LESSON.md', lambda: build_lesson_index(design))
    if generated and index:
        comparable = {k: v for k, v in index.items() if k != '$schema'}
        if comparable != generated:
            errors.append('lessons-index.json: stale index; rebuild from LESSON.md')
        for item in generated['lessons']:
            lessons[item['id']] = item
            for ref in item.get('evidence', []):
                check_ref(design, ref)

    for path in sorted((design / 'profiles').glob('*.json')):
        profile = check_document(path, 'product-profile')
        if not profile:
            continue
        pid = profile.get('id')
        if pid in profiles:
            errors.append('Duplicate product profile ID: ' + str(pid))
        profiles[pid] = profile
        sources = {s.get('id'): s for s in profile.get('sources', [])}
        if len(sources) != len(profile.get('sources', [])):
            errors.append(str(path) + ': duplicate source IDs')
        for source in sources.values():
            target = check_ref(boundary, source.get('location', ''))
            if target and source.get('sha256') and target.is_file():
                if digest(target.read_bytes()) != source['sha256']:
                    errors.append(str(path) + ': stale source ' + source['id'])
        ids = set()
        for decision in profile.get('decisions', []):
            if decision.get('id') in ids:
                errors.append(str(path) + ': duplicate decision ID')
            ids.add(decision.get('id'))
            for sid in decision.get('sourceIds', []):
                if sid not in sources:
                    errors.append(str(path) + ': unknown source ' + sid)
            if decision.get('status') in ('confirmed', 'observed') and not decision.get('sourceIds'):
                errors.append(str(path) + ': confirmed/observed decision lacks evidence')

    historical_lessons = {}

    def task_lessons(source_hash):
        """Resolve a pinned source without rewriting the task's historical claims."""
        if index and source_hash == index.get('sourceHash'):
            return lessons
        if not isinstance(source_hash, str) or not re.fullmatch(r'[0-9a-f]{64}', source_hash):
            return None
        if source_hash in historical_lessons:
            return historical_lessons[source_hash]
        snapshot = design / 'lesson-history' / source_hash
        try:
            source_path = local_path(design, 'lesson-history/' + source_hash + '/LESSON.md', boundary)
            index_path = local_path(design, 'lesson-history/' + source_hash + '/lessons-index.json', boundary)
            if digest(source_path.read_bytes()) != source_hash:
                raise ValueError('historical lesson source hash mismatch')
            saved = load(index_path)
            if schema_errors(saved, schemas / 'lesson-index.schema.json'):
                raise ValueError('invalid historical lesson index')
            generated = build_lesson_index(snapshot)
            if {k: v for k, v in saved.items() if k != '$schema'} != generated:
                raise ValueError('historical lesson index mismatch')
            result = {item['id']: item for item in generated['lessons']}
        except (ValueError, OSError, KeyError, TypeError):
            result = None
        historical_lessons[source_hash] = result
        return result

    tasks_root = design / 'tasks'
    attachments = {}
    paths = [design / 'task-template.json'] + sorted(tasks_root.rglob('*.json'))
    for path in paths:
        parts = path.relative_to(tasks_root).parts if path.is_relative_to(tasks_root) else ()
        task_dir = tasks_root / parts[0] if len(parts) > 1 else path.parent
        if not parts or parts[1:] == ('task.json',):
            family = 'task'
        else:
            try:
                claimed = load(path)
            except (ValueError, OSError):
                claimed = None
            if not is_task_evidence(claimed):
                # Raw captures, readbacks, payloads and unwrapped 0.5.x evidence are kept
                # as task history. They are not evidence, so nothing can cite them.
                attachments.setdefault(parts[0] if len(parts) > 1 else '.', []).append(
                    path.relative_to(design).as_posix())
                continue
            family = 'task-evidence'
        doc = check_document(path, family)
        if not doc:
            continue
        if family == 'task-evidence':
            record = doc.get('record', {})
            tid = record.get('taskId')
            if len(parts) < 2 or tid != task_dir.name:
                errors.append(str(path) + ': record.taskId differs from directory')
            if not (task_dir / 'task.json').is_file():
                errors.append(str(path) + ': evidence has no task.json')
            payload = {k: v for k, v in doc.items() if k not in ('$schema', 'schemaVersion', 'kind', 'record')}
            payload_hash = digest(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
            if payload_hash != record.get('payloadSha256'):
                errors.append(str(path) + ': evidence payload hash mismatch')
            for ref in record.get('references', []):
                check_ref(path.parent, ref)
            continue
        review = doc.get('lessonReview', {})
        status = review.get('status')
        entries = review.get('entries', [])
        if path.name == 'task-template.json':
            if doc.get('kind') != 'task-template' or doc.get('status') != 'template':
                errors.append('Shared task-template.json contains an active task')
            if status != 'pending' or entries:
                errors.append('Shared template must have a pending, empty lessonReview')
        else:
            if doc.get('kind') != 'design-task' or doc.get('status') == 'template':
                errors.append(str(path) + ': active task has template identity')
            if doc.get('taskId') != path.parent.name:
                errors.append(str(path) + ': taskId differs from directory')
            if doc.get('delivery') in ('html_prototype', 'react_prototype'):
                delivered = doc.get('status') in ('design_delivered', 'design_verified_review_pending')
                errors.extend(str(path) + ': ' + issue for issue in
                              _validate_web_artifacts(design.parent, doc, require_delivery=delivered))
            if doc.get('productProfileId') not in profiles:
                errors.append(str(path) + ': unknown productProfileId')
            else:
                profile_platform = profiles[doc['productProfileId']]['platform']
                if profile_platform not in ('adaptive', str(doc.get('platform')).lower()):
                    errors.append(str(path) + ': product profile platform mismatch')
            if doc.get('status') in ('design_delivered', 'design_verified_review_pending', 'complete', 'done', 'delivered') and status == 'pending':
                errors.append(str(path) + ': delivered task still has pending lesson review')
            if status == 'retrospective':
                warnings.append(str(path.relative_to(design)) + ': retrospective mapping is not proof of pre-task reading')
        reviewed_lessons = lessons
        if status in ('reviewed', 'retrospective', 'not-applicable'):
            reviewed_lessons = task_lessons(review.get('sourceHash'))
            if reviewed_lessons is None:
                errors.append(str(path) + ': lessonReview sourceHash is stale or historical snapshot is invalid')
                reviewed_lessons = lessons
            elif index and review.get('sourceHash') != index.get('sourceHash'):
                warnings.append(str(path.relative_to(design)) + ': historical lesson source verified; not proof of prior reading or a new pass')
        if status == 'reviewed' and not entries:
            errors.append(str(path) + ': reviewed task has no lesson decisions')
        if status in ('retrospective', 'not-applicable') and not review.get('reason'):
            errors.append(str(path) + ': lessonReview requires a reason')
        used = set()
        for entry in entries:
            lid = entry.get('lessonId')
            if lid in used:
                errors.append(str(path) + ': duplicate lesson decision ' + str(lid))
            used.add(lid)
            if lid not in reviewed_lessons:
                errors.append(str(path) + ': unknown lesson ID ' + str(lid))
            elif reviewed_lessons[lid].get('status') != 'active' and entry.get('decision') == 'apply':
                errors.append(str(path) + ': applying inactive lesson ' + str(lid))
            elif entry.get('decision') == 'apply':
                platforms = reviewed_lessons[lid].get('platforms', [])
                if 'any' not in platforms and str(doc.get('platform')).lower() not in platforms:
                    errors.append(str(path) + ': lesson platform mismatch ' + str(lid))
            if entry.get('verification') in ('pass', 'evidence-mapped') and not entry.get('evidence'):
                errors.append(str(path) + ': verification claim lacks evidence ' + str(lid))
            if entry.get('decision') == 'not-applicable' and entry.get('verification') != 'not-applicable':
                errors.append(str(path) + ': inapplicable lesson must not claim verification ' + str(lid))
            if status == 'retrospective' and entry.get('verification') == 'pass':
                errors.append(str(path) + ': retrospective mapping cannot declare new pass results')
            for ref in entry.get('evidence', []):
                check_ref(path.parent, ref)

    for task_id, names in sorted(attachments.items()):
        warnings.append('tasks/' + task_id + ': ' + str(len(names)) + ' JSON file(s) are not wrapped task '
                        'evidence and were kept as unchecked attachments that cannot be cited as evidence (e.g. '
                        + ', '.join(names[:3]) + ')')

    # Validate the entry guide and lesson references, including explicit lesson anchors.
    for path in [boundary / 'DESIGN.md', design / 'LESSON.md']:
        text = problem(str(path), lambda: path.read_text(encoding='utf-8'))
        if text is None:
            continue
        for reference in re.findall(r'\[[^\]]+\]\(([^)]+)\)', text):
            if reference.startswith(('https://', '#')):
                continue
            target = check_ref(path.parent, reference)
            fragment = urlsplit(reference).fragment
            if target and target.name == 'LESSON.md' and fragment:
                if fragment not in lessons:
                    errors.append(str(path) + ': unknown lesson anchor ' + fragment)
    return {'status': 'fail' if errors else 'pass', 'version': package_version(),
            'checkedFiles': checked, 'lessons': len(lessons), 'profiles': len(profiles),
            'errors': errors, 'warnings': warnings,
            'scope': 'Offline contract integrity; not fresh Figma/runtime evidence or approval.'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['validate', 'lessons-index'])
    parser.add_argument('--design', required=True, type=Path)
    parser.add_argument('--schemas', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == 'lessons-index':
            data = build_lesson_index(args.design)
            data = {'$schema': 'schemas/lesson-index.schema.json', **data}
            issues = schema_errors(data, (args.schemas or args.design / 'schemas') / 'lesson-index.schema.json')
            if issues:
                raise ValueError('; '.join(issues))
            save(args.design / 'lessons-index.json', data)
            print(json.dumps({'status': 'generated', 'lessons': len(data['lessons'])}))
            return 0
        result = validate_foundation(args.design, args.schemas)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return int(result['status'] != 'pass')
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'status': 'fail', 'errors': [str(exc)]}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
