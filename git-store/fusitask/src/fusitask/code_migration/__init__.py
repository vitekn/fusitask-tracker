"""Migrate a committed tracker from the code version that wrote it to this code's version."""

from __future__ import annotations

from pathlib import Path

from ..card_changes import DATA_DIRECTORIES
from ..git import head_commit, historical_tracking_root, list_paths, run_git, same_text
from . import migration0_1

# One step per version, in order: the step at index N edits a tracker of version N in place into version N + 1.
MIGRATIONS = (migration0_1.migrate,)
CODE_VERSION = len(MIGRATIONS)
_VERSION_FILE = "CONFIG/code-version"


def _parse_version(text: str) -> int:
    """Return the version number in `text`, the content of `CONFIG/code-version`.

    Raises:
        ValueError - not one whole number
    """
    if not (text.strip().isascii() and text.strip().isdecimal()):
        raise ValueError(f"{_VERSION_FILE}: expected one whole number, not {text.strip()!r}")
    return int(text)


def check_code_version(tracking_root: Path) -> None:
    """Check that the working `CONFIG/code-version` is `CODE_VERSION`. A missing file is version 0.

    Raises:
        ValueError - another version
        OSError - the file cannot be read
    """
    path = tracking_root / _VERSION_FILE
    version = _parse_version(path.read_text(encoding="utf-8")) if path.is_file() else 0
    if version > CODE_VERSION:
        raise ValueError(f"{_VERSION_FILE} is {version}, but these tools are at version {CODE_VERSION}: update git-store/")
    if version != CODE_VERSION:
        raise ValueError(f"{_VERSION_FILE} is {version}, but these tools are at version {CODE_VERSION}. A commit or "
                         "fusitask.py --compare migrates a committed tracker. A new tracker, or one already migrated, "
                         f"needs {CODE_VERSION} in this file")


def _committed_version(tracking_root: Path) -> int | None:
    """Return the code version of the tracker in `HEAD`, 0 without a version file, or None without a tracker there.

    Raises:
        ValueError - a broken version file
        GitError - git fails
    """
    if head_commit(tracking_root) is None:
        return None
    names = list_paths(tracking_root, "ls-tree", "--name-only", "HEAD", "--", "CONFIG/repository.md", _VERSION_FILE)
    if _VERSION_FILE in names:
        return _parse_version(run_git(tracking_root, "show", f"HEAD:./{_VERSION_FILE}"))
    return 0 if names else None


def _read_data(tracking_root: Path) -> dict[str, bytes]:
    """Return the content of each file in the data directories of `tracking_root`, by its tracker-relative path.

    Raises:
        OSError - a file cannot be read
    """
    return {path.relative_to(tracking_root).as_posix(): path.read_bytes()
            for name in DATA_DIRECTORIES for path in (tracking_root / name).rglob("*") if path.is_file()}


def migrate_code_version(tracking_root: Path) -> int | None:
    """Migrate the working tracker when `HEAD` holds it at a version below `CODE_VERSION`. Return that version, or None.

    Run each missing step in order on a checkout of `HEAD`, then copy the result to the data directories. Every working
    file there must match `HEAD` or the result, ignoring files that Git ignores, so a repeated run changes nothing.

    Raises:
        ValueError - a version above `CODE_VERSION`, a changed data file, or a card a step cannot read; nothing is
            written. Without a migration, a working version other than `CODE_VERSION`
        OSError - a file cannot be read or written
        GitError - git fails
    """
    version = _committed_version(tracking_root)
    if version is None or version == CODE_VERSION:
        check_code_version(tracking_root)
        return None
    if version > CODE_VERSION:
        raise ValueError(f"The committed {_VERSION_FILE} is {version}, but these tools are at version {CODE_VERSION}: "
                         "update git-store/")
    commit = run_git(tracking_root, "rev-parse", "HEAD").strip()
    with historical_tracking_root(tracking_root, commit) as root:
        committed = _read_data(root)
        for migrate in MIGRATIONS[version:]:
            migrate(root)
        (root / _VERSION_FILE).write_text(f"{CODE_VERSION}\n", encoding="utf-8", newline="\n")
        migrated = _read_data(root)

    ignored = set(list_paths(tracking_root, "ls-files", "--others", "--ignored", "--exclude-standard", "--",
                             *DATA_DIRECTORIES))
    working = {path: content for path, content in _read_data(tracking_root).items() if path not in ignored}
    changed = sorted(path for path in committed.keys() | migrated.keys() | working.keys()
                     if not same_text(working.get(path), committed.get(path))
                     and not same_text(working.get(path), migrated.get(path)))
    if changed:
        raise ValueError(f"This commit migrates the tracker from version {version} to {CODE_VERSION} and cannot include "
                         "other tracker changes. Restore or stash these files, then commit them afterwards:\n"
                         + "\n".join(changed))
    for path in committed.keys() | migrated.keys():
        if path not in migrated:
            (tracking_root / path).unlink(missing_ok=True)
        elif not same_text(working.get(path), migrated[path]):
            (tracking_root / path).parent.mkdir(parents=True, exist_ok=True)
            (tracking_root / path).write_bytes(migrated[path])
    return version
