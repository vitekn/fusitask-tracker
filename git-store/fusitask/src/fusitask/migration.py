"""Migrate the cards that use the task workflow from the committed `configVersion` to the working one."""

from __future__ import annotations

from collections.abc import Mapping
import json
from pathlib import Path
from typing import TypeVar

from .configuration import Configuration, find_json_block
from .model.base_types import SprintStateValue
from .model.documents import TaskCard
from .model.entities import get_entity
from .model.entity_ids import SprintId, create_id_from_path
from .model.fields import TaskStatusField, field_row
from .model.object_storage import ObjectStorage
from .model.workflow import default_status

T = TypeVar("T")


def plan_workflow_migration(committed: Configuration, working: Configuration) -> dict[str, str] | None:
    """Return the working status of each committed task status, or None when the task workflow is unchanged.

    With `configVersion` unchanged, each committed status maps to itself when the working values contain them all.
    Otherwise the steps from the committed to the working `configVersion` apply their renames in turn. A status whose
    result is not a working value is dropped: it maps to the `"-"` target of the latest step with one, renamed by the
    later steps, or to the working default.

    Raises:
        ValueError - an unchanged version whose working workflow lacks a committed status, a lower working version,
            no step from the committed version, a first-step rename of a status the committed workflow lacks, or a
            last-step or `"-"` target the working workflow lacks
    """
    old_version, version = committed.settings.config_version, working.settings.config_version
    old_values, values = committed.task_workflow.values, working.task_workflow.values
    if version == old_version:
        dropped = [value for value in old_values if value not in values]
        if dropped:
            raise ValueError(f"taskWorkflow drops {', '.join(dropped)}: raise configVersion and add a migrations step")
        return None if values == old_values else {value: value for value in old_values}
    if version < old_version:
        raise ValueError(f"configVersion {version} is below the committed configVersion {old_version}")
    steps = [step for step in working.settings.migrations if step.from_version >= old_version]
    if not steps or steps[0].from_version != old_version:
        raise ValueError(f"migrations need a step from the committed configVersion {old_version}")
    unknown = [name for name in steps[0].renames if name != "-" and name not in old_values]
    if unknown:
        raise ValueError(f"migrations rename {', '.join(unknown)}, which the committed taskWorkflow lacks")
    mapping = {value: value for value in old_values}
    fallback: str | None = None
    for step in steps:
        mapping = {old: step.renames.get(new, new) for old, new in mapping.items()}
        if "-" in step.renames:
            fallback = step.renames["-"]
        elif fallback is not None:
            fallback = step.renames.get(fallback, fallback)
    targets = [*steps[-1].renames.values(), *([fallback] if fallback is not None else [])]
    missing = [target for target in targets if target not in values]
    if missing:
        raise ValueError(f"migrations target {', '.join(missing)}, which the working taskWorkflow lacks")
    dropped_to = fallback or default_status(working.task_workflow)
    return {old: new if new in values else dropped_to for old, new in mapping.items()}


def merge_groups(groups: Mapping[str, list[T]], mapping: Mapping[str, str], kept: set[str]) -> dict[str, list[T]]:
    """Return `groups` renamed through `mapping`, in order.

    A group whose new name is in `kept` adds its items after that group's own. Another takes the new name in place.
    """
    merged: dict[str, list[T]] = {}
    moved = []
    for name, items in groups.items():
        target = mapping.get(name, name)
        if target != name and target in kept:
            moved.append((target, items))
        else:
            merged.setdefault(target, []).extend(items)
    for target, items in moved:
        merged.setdefault(target, []).extend(items)
    return merged


def migrate_workflow(storage: ObjectStorage, mapping: Mapping[str, str]) -> None:
    """Write each card whose task statuses `mapping` changes or that lacks a working `taskWorkflow` value.

    Through `storage`, project `config.md` orders come first, then task `FIELD_STATUS` rows, then open and running
    sprint groups. Completed sprints and unaffected cards stay as written.

    Raises:
        ParseError - a broken card or `config.md`
        ValueError - a sprint `write()` rejects, or bad JSON in a `config.md`
        OSError - a file cannot be read or written
    """
    root = storage.tracking_root
    values = storage.configuration.task_workflow.values
    for path in sorted(root.glob("projects/*/config.md")):
        _migrate_order(path, mapping, values)
    for path in sorted(root.glob("all_tasks/*.md")):
        card = TaskCard(create_id_from_path(path.relative_to(root)), storage)
        row = card.get_fields().present_fields().get(TaskStatusField.model_name)
        status = row.field_value.normalized if row is not None else None
        if row is not None and status is not None and mapping.get(status, status) != status:
            (number, _), = row.original
            _replace_lines(path, number - 1, number, field_row(TaskStatusField.model_name, mapping[status]))
            storage.mark_rewritten(path)
    for path in sorted(root.glob("all_sprints/*.md")):
        sprint = get_entity(storage, SprintId.from_path(path.relative_to(root)))
        if sprint.field_state.state.normalized == SprintStateValue.CLOSED.value:
            continue
        written = [name for name, group in sprint.document.task_groups.items() if group.section.heading is not None]
        kept = {name for name in written if mapping.get(name, name) == name}
        if len(kept) == len(written) and kept.issuperset(values):
            continue
        sprint.groups = merge_groups(sprint.groups, mapping, kept)
        for name in set(written) - kept:
            del sprint.document.task_groups[name]
        sprint.write()


def _migrate_order(path: Path, mapping: Mapping[str, str], values: tuple[str, ...]) -> None:
    """Rewrite the `taskStatusOrder` in the `config.md` at `path` through `mapping`, then append the missing `values`.

    Raises:
        ParseError - no single `## Sprint settings` json block
        ValueError - bad JSON or no `taskStatusOrder` list
        OSError - the file cannot be read or written
    """
    text, opening, closing = find_json_block(path, "Sprint settings")
    data = json.loads(text.get_text(opening + 1, closing))
    order = data.get("taskStatusOrder") if isinstance(data, dict) else None
    if not isinstance(order, list):
        raise ValueError(f"{path}: taskStatusOrder must be an array")
    kept = {name for name in order if mapping.get(name, name) == name}
    renamed = list(merge_groups({name: [] for name in order}, mapping, kept))
    renamed += [value for value in values if value not in renamed]
    if renamed != order:
        data["taskStatusOrder"] = renamed
        _replace_lines(path, opening + 1, closing, json.dumps(data))


def _replace_lines(path: Path, start: int, end: int, text: str) -> None:
    """Replace the lines at indexes `start` up to `end` of the file `path` with the line `text` and the file's ending.

    Raises:
        OSError - the file cannot be read or written
    """
    with path.open(encoding="utf-8", newline="") as file:
        lines = file.readlines()
    ending = "\r\n" if lines and lines[0].endswith("\r\n") else "\n"
    lines[start:end] = [text + ending]
    with path.open("w", encoding="utf-8", newline="") as file:
        file.writelines(lines)
