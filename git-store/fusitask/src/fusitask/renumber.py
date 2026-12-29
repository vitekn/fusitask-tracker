"""Give unpublished cards the next free numbers after the published ones, for `git publish`."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from functools import cache
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from .card_changes import DATA_DIRECTORIES, uncommitted_files
from .git import GitError, list_paths, run_git
from .hooks import tracking_root
from .model.entities import get_entity
from .model.entity_ids import (
    EntityId, EpicId, ProjectId, SprintId, SprintListId, TaskId, create_id_from_path, directory_for_id_type,
)
from .model.object_storage import ObjectStorage
from .sync.cards import relist_sprint


_CARD_DIRECTORIES = tuple(directory_for_id_type(id_type).as_posix() for id_type in (EpicId, TaskId, SprintId))


def _merge_base(git_root: Path, upstream: str) -> str | None:
    """Return the best common ancestor of `HEAD` and `upstream`, or None for unrelated histories.

    Raises:
        GitError - a Git query fails
    """
    try:
        return run_git(git_root, "merge-base", "HEAD", upstream).strip()
    except GitError as error:
        if error.returncode == 1:
            return None
        raise


def _pathspecs(root: Path, directories: Iterable[str]) -> list[str]:
    """Return the `directories` of the tracker at `root`, relative to the Git root as `root` is."""
    return [(root / directory).as_posix() for directory in directories]


def _changed_blobs(git_root: Path, old: str, new: str, status: str,
                   paths: list[str]) -> list[tuple[str, str, str, Path]]:
    """Return the mode in `new`, blob IDs in `old` and `new`, and path of each file in `paths` that differs.

    The ID in `old` is all zeros for an added file. `status` is a `--diff-filter` value. Leave out symlinks and
    submodules.

    Raises:
        GitError - a Git query fails
    """
    records = iter(list_paths(git_root, "--literal-pathspecs", "diff-tree", "-r", "--no-renames",
                              f"--diff-filter={status}", old, new, "--", *paths))
    changes = []
    for details in records:
        _, mode, old_blob, blob, _ = details.split()
        path = Path(next(records))
        if mode.startswith("100"):
            changes.append((mode, old_blob, blob, path))
    return changes


def _published_files(git_root: Path, root: Path, upstream: str) -> dict[Path, str]:
    """Return the blob ID of each card and archive file of the tracker `root` in `upstream`, by path.

    Raises:
        GitError - a Git query fails
    """
    records = list_paths(git_root, "--literal-pathspecs", "ls-tree", "-r", upstream, "--",
                         *_pathspecs(root, (*_CARD_DIRECTORIES, "archive")))
    return {Path(path): details.split()[2] for details, path in (record.split("\t", 1) for record in records)}


def _new_cards(git_root: Path, root: Path, base: str) -> dict[EntityId, str]:
    """Return the blob ID in `HEAD` of each epic, task, and sprint that it adds to `base`.

    Raises:
        GitError - a Git query fails
    """
    cards = {}
    for _, _, blob, path in _changed_blobs(git_root, base, "HEAD", "A", _pathspecs(root, _CARD_DIRECTORIES)):
        try:
            cards[create_id_from_path(path.relative_to(root))] = blob
        except ValueError:
            # Not a card, such as .gitkeep.
            continue
    return cards


def _card_path(root: Path, card_id: EntityId) -> Path:
    """Return the path of the card `card_id` in the tracker `root`."""
    return root / card_id.path / card_id.filename


def _new_ids(git_root: Path, root: Path, base: str, upstream: str) -> dict[EntityId, EntityId]:
    """Return the new ID of each card that `HEAD` adds to `base` and whose number changes.

    The cards of each project and kind take the numbers after the highest live or archived one in `upstream`, in their
    current order. The hook would give a new card the same number. A card with the same content in `upstream` stays.

    Raises:
        GitError - a Git query fails
    """
    published = _published_files(git_root, root, upstream)
    names = []
    for path, blob in published.items():
        if not path.is_relative_to(root / "archive"):
            names.append(path.stem)
        elif path.name == "readme.md":
            catalog = run_git(git_root, "cat-file", "blob", blob).splitlines()
            names += [line[3:].strip() for line in catalog if line.startswith("## ")]
    highest: dict[str, int] = defaultdict(int)
    for name in names:
        prefix, _, number = name.rpartition("-")
        if number.isdecimal():
            highest[prefix] = max(highest[prefix], int(number))
    numbered = []
    for card_id, blob in _new_cards(git_root, root, base).items():
        if published.get(_card_path(root, card_id)) != blob:
            prefix, _, number = card_id.id.rpartition("-")
            numbered.append((prefix, int(number), card_id))
    new_ids = {}
    for prefix, current, card_id in sorted(numbered, key=lambda item: item[:2]):
        highest[prefix] += 1
        if current != highest[prefix]:
            new_ids[card_id] = type(card_id)(f"{prefix}-{highest[prefix]:04d}")
    return new_ids


def must_commit_first(git_root: Path, upstream: str) -> bool:
    """Return whether the uncommitted edits have to be committed before `HEAD` is rebased onto `upstream`.

    This is so when `renumber_cards()` has cards to renumber, when an uncommitted new card has the path of a published
    one, and when the hook would add untracked tracker files to an unpublished commit.

    Raises:
        ValueError - no usable tracking root, or a failed Git query
    """
    checkout = tracking_root(git_root)
    root = checkout.relative_to(git_root)
    base = _merge_base(git_root, upstream)
    if base is not None and _new_ids(git_root, root, base, upstream):
        return True
    published = _published_files(git_root, root, upstream)
    if any(root / path in published for directory in _CARD_DIRECTORIES
           for path in uncommitted_files(checkout, Path(directory))):
        return True
    return bool(run_git(git_root, "rev-list", "--max-count=1", f"{upstream}..HEAD")
                and list_paths(git_root, "--literal-pathspecs", "ls-files", "--others", "--exclude-standard", "--",
                               *_pathspecs(root, DATA_DIRECTORIES)))


def _any_id(card_ids: Iterable[EntityId]) -> str:
    """Return a regular expression with one group that matches any of `card_ids`, but not as a part of a longer name."""
    names = "|".join(re.escape(card_id.id) for card_id in card_ids)
    return rf"(?<![^\W_])(?<!\w-)({names})(?![^\W_]|[-_]\w)"


def _without_rows(text: str, old_text: str, card_ids: Iterable[EntityId]) -> str:
    """Return the project card or sprint list `text` without the rows the hook writes for `card_ids`.

    Put each epic row nested under a removed row back where `old_text` has it, and move other nested lines to the
    removed row's level. Keep a task row with text after its link.
    """
    marker = r"([ \t]*(?:[-+*]|[0-9]{1,9}[.)])[ \t]+)"
    new_row = re.compile(rf"{marker}\[{_any_id(card_ids)}\]\([^)]*\)(.*)")
    epic_row = re.compile(rf"{marker}\[(EPIC-[^\]]+)\]\(")
    old_lines = old_text.splitlines(keepends=True)
    old_rows = {match[2]: index for index, line in enumerate(old_lines) if (match := epic_row.match(line))}
    kept: list[str] = []
    returned = []
    # The indentation of each removed row that encloses the next line, and how far its nested rows are indented.
    enclosing: list[tuple[int, int]] = []
    for line in text.splitlines(keepends=True):
        indent = len(line) - len(line.lstrip(" "))
        while line.strip() and enclosing and indent <= enclosing[-1][0]:
            enclosing.pop()
        new, epic = new_row.match(line), epic_row.match(line)
        if new is not None and not (new[2].startswith("TASK-") and new[3].strip()):
            enclosing.append((indent, len(new[1]) - indent))
        elif enclosing and epic is not None and epic[2] in old_rows:
            returned.append(old_rows[epic[2]])
        else:
            kept.append(line[min(indent, sum(width for _, width in enclosing)):])
    for index in sorted(returned):
        # Follow the nearest line above it that is still there.
        above = (line for line in reversed(old_lines[:index]) if line.strip() and line in kept)
        position = next((kept.index(line) + 1 for line in above), len(kept))
        kept.insert(position, old_lines[index])
    return "".join(kept)


def renumber_cards(git_root: Path, upstream: str) -> None:
    """Give the cards that the unpublished commits add their numbers after those in `upstream`, and print each change.

    Rewrite the commits, keeping each message, author, and date, and move the branch to them. `HEAD` has no uncommitted
    edits. In each tracker file that a commit changes since the common ancestor, replace each old ID, also in prose, and
    remove the new cards' rows from the project files, which the hook adds again when the commit is replayed. Do nothing
    when every number is free or the histories are unrelated.

    Raises:
        ValueError - no usable tracking root, or a failed Git command
    """
    root = tracking_root(git_root).relative_to(git_root)
    base = _merge_base(git_root, upstream)
    new_ids = _new_ids(git_root, root, base, upstream) if base is not None else {}
    if base is None or not new_ids:
        return
    old_id = re.compile(_any_id(new_ids), re.IGNORECASE)
    names = {old.id: new.id for old, new in new_ids.items()}
    moved = {_card_path(root, old): _card_path(root, new) for old, new in new_ids.items()}
    added: dict[str, list[EntityId]] = defaultdict(list)
    for card_id in _new_cards(git_root, root, base):
        added[card_id.id.split("-")[1]].append(card_id)

    @cache
    def rewrite(old_blob: str, blob: str, path: Path) -> str:
        """Return the ID of the blob that replaces `blob` at `path`, where the common ancestor has `old_blob`."""
        text = run_git(git_root, "cat-file", "blob", blob)
        changed = text
        try:
            file_id = create_id_from_path(path.relative_to(root))
        except ValueError:
            file_id = None
        if isinstance(file_id, (ProjectId, SprintListId)) and file_id.project_code in added:
            old_text = run_git(git_root, "cat-file", "blob", old_blob) if old_blob.strip("0") else ""
            changed = _without_rows(text, old_text, added[file_id.project_code])
        changed = old_id.sub(lambda match: names[match[1].upper()], changed)
        return blob if changed == text else run_git(git_root, "hash-object", "-w", "--stdin", text=changed).strip()

    commits: dict[str, str] = {}
    with TemporaryDirectory() as directory:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(directory) / "index")}
        for line in run_git(git_root, "rev-list", "--topo-order", "--reverse", "--parents",
                            f"{base}..HEAD").splitlines():
            commit, *parents = line.split()
            entries: list[str] = []
            for mode, old_blob, blob, path in _changed_blobs(git_root, base, commit, "d",
                                                             _pathspecs(root, DATA_DIRECTORIES)):
                new_blob, new_path = rewrite(old_blob, blob, path), moved.get(path, path)
                if new_path != path:
                    # Remove every old path before a card can move there.
                    entries.insert(0, f"0 {'0' * len(blob)}\t{path.as_posix()}\0")
                if new_path != path or new_blob != blob:
                    entries.append(f"{mode} {new_blob}\t{new_path.as_posix()}\0")
            run_git(git_root, "read-tree", commit, env=env)
            run_git(git_root, "update-index", "-z", "--index-info", env=env, text="".join(entries))
            name, email, date, message, *_ = run_git(git_root, "log", "-1", "-z", "--no-show-signature", "--date=raw",
                                                     "--format=%an%x00%ae%x00@%ad%x00%B", commit).split("\0")
            commits[commit] = run_git(
                git_root, "commit-tree", run_git(git_root, "write-tree", env=env).strip(),
                *(argument for parent in parents for argument in ("-p", commits.get(parent, parent))),
                env={**os.environ, "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email, "GIT_AUTHOR_DATE": date},
                text=message).strip()
    run_git(git_root, "reset", "--quiet", "--keep", commits[run_git(git_root, "rev-parse", "HEAD").strip()])
    for old, new in new_ids.items():
        print(f"fusitask: renumbered {old.id} to {new.id}", file=sys.stderr)


def relist_new_sprints(git_root: Path, upstream: str) -> None:
    """List each staged changed sprint that `upstream` lacks in its project's list for its state.

    `renumber_cards()` removes the edits that moved these rows.

    Raises:
        ValueError - no usable tracking root, a broken card, or a failed Git query
        OSError - a card cannot be read or written
    """
    checkout = tracking_root(git_root)
    root = checkout.relative_to(git_root)
    paths = _pathspecs(root, [directory_for_id_type(SprintId).as_posix()])
    published = list_paths(git_root, "--literal-pathspecs", "ls-tree", "-r", "--name-only", upstream, "--", *paths)
    changed = list_paths(git_root, "--literal-pathspecs", "diff", "--cached", "--name-only", "--no-renames",
                         "--diff-filter=d", "HEAD", "--", *paths)
    storage = ObjectStorage(checkout)
    for path in sorted({*changed} - {*published}):
        if Path(path).name != ".gitkeep":
            relist_sprint(get_entity(storage, SprintId.from_path(Path(path).relative_to(root))))
    storage.sync()
