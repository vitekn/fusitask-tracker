"""Give uncommitted epic, task, and sprint drafts their IDs and canonical filenames, and profiles their filenames."""

from collections.abc import Callable, Iterator
from functools import cache
from itertools import chain
import os
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory
from typing import TypeVar

from .card_changes import uncommitted_files
from .git import unstage
from .model.base.document import Document
from .model.documents import EpicCard, FieldCard, SprintCard, TaskCard, UserCard
from .model.entities import ENTITY_TYPE_BY_ID
from .model.entity_ids import (
    EntityId, EpicId, FileId, SprintId, TaskId, UserId, check_canonical_file_path, directory_for_id_type,
    is_placeholder,
)
from .model.errors import ParseError
from .model.fields import Field, IdField, field_row
from .model.object_storage import ObjectStorage
from .model.workflow import task_workflow

_CARD_TYPE_BY_ID: dict[type[EntityId], Callable[[EntityId, ObjectStorage], FieldCard]] = {
    EpicId: EpicCard, TaskId: TaskCard,
    SprintId: lambda id, storage: SprintCard(id, storage, task_workflow(storage).values),
}
# A draft ID row for each type. Its number 0000 is a placeholder for the next free number.
_EXAMPLE_ID: dict[type[EntityId], str] = {
    EpicId: "EPIC-<PROJECT>-0000", TaskId: "TASK-<PROJECT>-0000", SprintId: "SPRINT-<PROJECT>-0000",
}


def _place_card(card: Document, target: Path) -> None:
    """Write the rendered `card` to `target` and remove its source file, keeping the file mode.

    Write a temporary file beside the source first. A case-only rename replaces the source; otherwise a hard link
    creates `target`, which is removed again if the source cannot be.

    Raises:
        ValueError - `unstage()` refuses a case-only rename
        OSError - `target` exists or a file operation fails
        GitError - git fails
    """
    source = card.file_path
    with TemporaryDirectory(dir=source.parent) as directory:
        staged = Path(directory) / target.name
        card.write(staged)
        staged.chmod(stat.S_IMODE(source.stat().st_mode))
        if target.exists() and target.samefile(source):
            # Where the file system ignores case, Git would keep the staged spelling of the name.
            unstage(source)
            staged.replace(source)
            source.replace(target)
        else:
            os.link(staged, target)
            try:
                source.unlink()
            except OSError:
                target.unlink()
                raise


def _entity_id_order(entity_id: EntityId) -> tuple[str, int]:
    """Return the prefix and sequence number of a numbered entity ID."""
    prefix, number = entity_id.id.rsplit("-", 1)
    return prefix, int(number)


IdT = TypeVar("IdT", bound=EntityId)


def _check_draft_id(source_id: EntityId, storage: ObjectStorage,
                    id_type: type[EntityId]) -> Field | None:
    """Return the ID row of the draft `source_id` when it holds a `0000` placeholder, otherwise None.

    A valid ID, or an empty or missing row in a draft whose filename gives the ID, returns None.

    Raises:
        ParseError - no usable ID, with a row to copy
    """
    fields = _CARD_TYPE_BY_ID[id_type](source_id, storage).get_fields()
    row = next((field for field in fields.parsed_fields if field.field_name.normalized == IdField.model_name), None)
    value = row.field_value.normalized if row is not None else ""
    if value:
        placeholder = is_placeholder(value)
        try:
            id_type(value.rpartition("-")[0] + "-0001" if placeholder else value)
            return row if placeholder else None
        except ValueError:
            pass
    elif isinstance(source_id, id_type):
        # An empty or missing row takes the ID from a valid filename.
        return None
    example = _EXAMPLE_ID[id_type]
    id_row = field_row(IdField.model_name, example)
    action = f"Set this row to {id_row}" if row is not None else f"Add the row {id_row} to the table under ## Fields"
    raise ParseError(row.original if row is not None else fields.section.text,
                     instruction=f"{action}, replacing <PROJECT> with the project code. Placement assigns the next free "
                     "number. If there is no project yet, create one with create-project.py.")


def _write_id_row(row: Field, value: str) -> None:
    """Set the draft's ID row to `value` in its file, keeping the other lines and the row's line ending."""
    path = Path(row.original.path) / row.original.filename
    with path.open(encoding="utf-8", newline="") as file:
        lines = file.readlines()
    number, line = next(iter(row.original))
    ending = line[len(line.rstrip("\r\n")):]
    lines[number - 1] = field_row(IdField.model_name, value) + ending
    with path.open("w", encoding="utf-8", newline="") as file:
        file.write("".join(lines))


def place_draft(source_id: EntityId, storage: ObjectStorage, highest_number: Callable[[str], int],
                id_type: type[IdT]) -> IdT:
    """Give the draft `source_id` the next free ID of its project and the canonical filename. Return the ID.

    Write the number into a `0000` placeholder first. `highest_number(prefix)` gives the project's highest number.
    Leave a draft that already has the ID and filename unchanged.

    Raises:
        ParseError - unusable ID row or card
        ValueError - another file has the target name, or `unstage()` refuses a case-only rename
        OSError - the move fails
        GitError - git fails
    """
    placeholder = _check_draft_id(source_id, storage, id_type)
    if placeholder is not None:
        # A reader rejects 0000 or takes the filename's ID, so write the assigned ID before reading the draft.
        prefix = placeholder.field_value.normalized.rpartition("-")[0].upper()
        _write_id_row(placeholder, id_type(f"{prefix}-{highest_number(prefix) + 1:04d}").id)
        storage.mark_rewritten(storage.resolve_file_path(source_id))
    entity = ENTITY_TYPE_BY_ID[id_type](source_id, storage)
    # Every epic, task, and sprint has an ID row.
    assert entity.field_id is not None
    path = entity.document.file_path
    current_id = entity.field_id.entity_id
    prefix, _ = _entity_id_order(current_id)
    assigned_id = id_type(f"{prefix}-{highest_number(prefix) + 1:04d}")
    target = path.with_name(assigned_id.filename)
    if any(entry.name != path.name and entry.name.casefold() == target.name.casefold() for entry in path.parent.iterdir()):
        raise ValueError(f"{path}: {assigned_id.id} is already in use")
    if path.name != target.name or current_id != assigned_id:
        entity.id = assigned_id
        entity.field_id = entity.field_id.from_id(assigned_id)
        entity.normalize()
        _place_card(entity.document, target)
        storage.mark_rewritten(target)
    return assigned_id


def place_drafts(tracking_root: Path, id_type: type[EntityId]) -> Iterator[tuple[str, str]]:
    """Place the uncommitted drafts of `id_type`. Yield the old and new filename of each renamed draft.

    Drafts whose filename is no ID come last, by filename.

    Raises:
        ParseError - unusable ID row or card
        ValueError - a target name in use, or `unstage()` refuses a case-only rename
        OSError - a move fails
        GitError - git fails
    """
    relative_dir = directory_for_id_type(id_type)
    card_dir = check_canonical_file_path(tracking_root / relative_dir)
    if not card_dir.exists():
        return

    drafts = uncommitted_files(tracking_root, relative_dir)
    if not drafts:
        return
    valid_ids: list[EntityId] = []
    invalid_ids: list[FileId] = []
    for path in drafts:
        try:
            entity_id = id_type.from_path(path.with_name(path.stem.upper() + path.suffix.lower()))
            # Read the draft at its actual filename until placement writes the canonical one.
            entity_id.filename = path.name
            valid_ids.append(entity_id)
        except ValueError:
            invalid_ids.append(FileId.from_path(path))
    pending_filenames = {entity_id.filename for entity_id in valid_ids}
    highest: dict[str, int] = {}
    for entry in card_dir.iterdir():
        if entry.name in pending_filenames or not entry.is_file():
            continue
        try:
            project, number = _entity_id_order(id_type.from_path(relative_dir / entry.name))
        except ValueError:
            continue
        highest[project] = max(highest.get(project, 0), number)

    @cache
    def archived_max(prefix: str) -> int:
        """Return the highest number of `prefix` in its archive catalog, 0 without a catalog."""
        catalog_dir = relative_dir
        if id_type is SprintId:
            catalog_dir = Path("projects") / prefix.removeprefix("SPRINT-") / "sprints"
        catalog = tracking_root / "archive" / catalog_dir / "readme.md"
        archive = catalog.read_text(encoding="utf-8").splitlines() if catalog.is_file() else []
        numbers = (_entity_id_order(id_type(line[3:]))[1] for line in archive if line.startswith(f"## {prefix}-"))
        return max(numbers, default=0)

    def highest_number(project: str) -> int:
        """Return the highest live or archived number of `project`, without pending drafts."""
        return max(highest.get(project, 0), archived_max(project))

    def placement_order(entity_id: EntityId) -> tuple[bool, bool, str, int]:
        """Return a draft's sort key: numbered above its project's highest first, then taken numbers, then `0000`."""
        project, number = _entity_id_order(entity_id)
        return number == 0, number <= highest_number(project), project, number

    valid_ids.sort(key=placement_order)
    invalid_ids.sort(key=lambda file_id: file_id.filename)

    storage = ObjectStorage(tracking_root)
    for source_id in chain(valid_ids, invalid_ids):
        placed = place_draft(source_id, storage, highest_number, id_type)
        project, number = _entity_id_order(placed)
        highest[project] = number
        if source_id.filename != placed.filename:
            yield source_id.filename, placed.filename


def _profile_stem(stem: str) -> str:
    """Return the profile filename `stem` with each hyphenated part of its first two names capitalized.

    Keep the other letters and the optional suffix, so `jean-luc_mcDonald_ops` gives `Jean-Luc_McDonald_ops`.
    """
    first, last, *suffix = stem.split("_", 2)
    names = (re.sub(r"(?:^|-)\w", lambda match: match[0].upper(), name) for name in (first, last))
    return "_".join([*names, *suffix])


def place_profiles(tracking_root: Path) -> Iterator[tuple[str, str]]:
    """Give each uncommitted profile its `_profile_stem()` filename, also in an ID row that holds the old one.

    Yield the old and new filename of each renamed profile. Skip a filename that is no profile ID.

    Raises:
        ParseError - a malformed profile to rename
        ValueError - another profile whose name differs only in case, or `unstage()` refuses a case-only rename
        OSError - a file operation fails
        GitError - git fails
    """
    storage = ObjectStorage(tracking_root)
    for path in uncommitted_files(tracking_root, UserId.directory):
        try:
            user_id = UserId.from_path(path)
        except ValueError:
            continue
        source = check_canonical_file_path(storage.tracking_root / path)
        target = source.with_name(f"{_profile_stem(path.stem)}.md")
        for entry in source.parent.iterdir():
            if entry.name != source.name and entry.name.casefold() == target.name.casefold():
                raise ValueError(f"{path.as_posix()}: the name differs only in case from "
                                 f"{path.with_name(entry.name).as_posix()}; rename or remove one of them")
        if source.name == target.name:
            continue
        row = UserCard(user_id, storage).get_fields().present_fields().get(IdField.model_name)
        if target.exists():
            # The file system ignores case, so Git would keep the staged spelling of the name.
            unstage(source)
        if row is not None and row.field_value.normalized == source.stem:
            _write_id_row(row, target.stem)
        source.replace(target)
        yield source.name, target.name


def place_all_drafts(tracking_root: Path) -> Iterator[tuple[str, str]]:
    """Place the uncommitted profiles and epic, task, and sprint drafts, in that order. Yield the filenames of each renamed one."""
    yield from place_profiles(tracking_root)
    for id_type in (EpicId, TaskId, SprintId):
        yield from place_drafts(tracking_root, id_type)
