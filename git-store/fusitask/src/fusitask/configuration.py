"""Load the tracker configuration: the CONFIG files and the project sprint settings."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
from typing import Any, Literal, TypeVar, cast

from .model.base_types import DocumentText
from .model.errors import ParseError
from .model.field_definition import (
    FIELD_TYPES, FieldDefinition, FieldSchema, FieldType, matches_type,
)
from .model.fields import (
    AssigneeField, IdField, ProjectShortNameField, SprintClosedAtField,
    SprintDurationField, SprintEndTimeField, SprintStartTimeField, SprintStateField, TaskStatusField,
)
from .model.headings import fenced_blocks, heading_lines

SchemaKind = Literal["task", "epic", "project"]
_SCHEMA_FILES: dict[SchemaKind, str] = {
    "task": "task-fields.md", "epic": "epic-fields.md", "project": "project-fields.md",
}
_FORMAT_VERSION = 1
_TASK_STATUS = TaskStatusField.model_name
_WORKFLOW_KEY = "taskWorkflow"
_RESERVED_FIELDS = frozenset(field.model_name for field in (
    IdField, TaskStatusField, ProjectShortNameField, AssigneeField, SprintStateField,
    SprintStartTimeField, SprintEndTimeField, SprintClosedAtField, SprintDurationField,
))
_FIELD_NAME = re.compile(r"FIELD_[A-Z][A-Z0-9_]*")
_PROJECT_SCOPE = re.compile(r"project:[A-Z][A-Z0-9]*")
_INVALID_BRANCH_CHAR = re.compile(r"[\x00-\x20\x7f~^:?*\[\\\ud800-\udfff]")
_REPOSITORY_ACTIONS = frozenset({"config.edit", "permissions.edit", "repository.maintain"})
_ACTIONS = _REPOSITORY_ACTIONS | {
    "task.create", "task.edit", "task.archive",
    "epic.create", "epic.edit", "epic.membership", "epic.archive",
    "project.create", "project.edit", "project.archive",
    "sprint.create", "sprint.edit", "sprint.membership", "sprint.close", "sprint.reopen", "sprint.archive",
    "comment.add", "comment.edit-own", "comment.delete-own",
}


@dataclass(frozen=True)
class WorkflowMigration:
    """A `migrations` step: the task statuses renamed from `from_version` to `to_version`, `"-"` for dropped ones."""

    from_version: int
    to_version: int
    renames: Mapping[str, str]


@dataclass(frozen=True)
class RepositorySettings:
    """The `## Settings` of `CONFIG/repository.md`: its `taskWorkflow`, `configVersion`, and `migrations`."""

    format_version: int
    default_branch: str
    task_workflow: FieldDefinition
    config_version: int
    migrations: tuple[WorkflowMigration, ...]


@dataclass(frozen=True)
class Grant:
    """One permission grant: an account, a `repository` or `project:<CODE>` scope, and its actions."""

    subject: str
    scope: str
    actions: tuple[str, ...]


@dataclass(frozen=True)
class Configuration:
    """The repository settings, the field schemas by card kind, and the publication grants."""

    settings: RepositorySettings
    schemas: Mapping[SchemaKind, FieldSchema]
    grants: tuple[Grant, ...]

    @property
    def task_workflow(self) -> FieldDefinition:
        """Return the task status definition: the repository `taskWorkflow`."""
        return self.settings.task_workflow


T = TypeVar("T")


class _InvalidConfiguration(ValueError):
    """A JSON value that breaks a configuration rule."""


def load_configuration(root: str | Path) -> Configuration:
    """Read the five `CONFIG` files under the tracking root `root`.

    Raises:
        ValueError - a missing file, wrong path case, or a symlink, naming the path
        ParseError - at the file and line: a missing or repeated heading or JSON block, bad JSON, or a broken rule
        OSError - a file cannot be read
    """
    directory = Path(root).resolve() / "CONFIG"
    if not _exists_exactly(directory):
        raise ValueError(f"{directory}: the configuration directory is missing")

    def read(name: str, heading: str, parse: Callable[[object], T]) -> T:
        """Parse the JSON block under `heading` in the file `name` with `parse`."""
        path = directory / name
        if not _exists_exactly(path):
            raise ValueError(f"{path}: the configuration file is missing")
        return _load(path, heading, parse)

    settings = read("repository.md", "Settings", _read_settings)
    schemas = {kind: read(name, "Schema", lambda data: _read_schema(data, kind, settings.task_workflow))
               for kind, name in _SCHEMA_FILES.items()}
    return Configuration(settings, schemas, read("permissions.md", "Grants", _read_grants))


def load_sprint_order(root: str | Path, code: str, values: tuple[str, ...]) -> tuple[str, ...]:
    """Return the active sprint group order of project `code`: its `config.md` `taskStatusOrder`, or `values`.

    The order lists each workflow value in `values` once.

    Raises:
        ValueError - wrong path case or a symlink, naming the path
        ParseError - at the file and line: a missing or repeated heading or JSON block, bad JSON, or a broken rule
        OSError - the file cannot be read
    """
    path = Path(root).resolve() / "projects" / code / "config.md"
    if not _exists_exactly(path):
        return values

    def parse(value: object) -> tuple[str, ...]:
        """Check the sprint settings against `values` and return the order."""
        data = _record(value, "Sprint settings", {"version", "taskStatusOrder"})
        _check_version(data["version"], "sprint settings version")
        order = data["taskStatusOrder"]
        if not isinstance(order, list):
            raise _InvalidConfiguration("taskStatusOrder must be an array")
        for problem, found in (
            ("lists unknown values", [item for item in order if item not in values]),
            ("repeats", [item for index, item in enumerate(order) if item in order[:index]]),
            ("misses the workflow values", [item for item in values if item not in order]),
        ):
            if found:
                raise _InvalidConfiguration(f"taskStatusOrder {problem}: {', '.join(map(repr, found))}")
        return tuple(order)

    return _load(path, "Sprint settings", parse)


def _exists_exactly(path: Path) -> bool:
    """Return whether an entry named exactly `path` exists, False when no entry's name case-folds to its name.

    `path` is absolute.

    Raises:
        ValueError - `..` or a symlink in `path`, or an entry whose name differs from its name only in case
    """
    if path.resolve() != path:
        raise ValueError(f"{path}: a configuration path without symlinks or '..'")
    if not path.parent.is_dir():
        return False
    names = [name for name in os.listdir(path.parent) if name.casefold() == path.name.casefold()]
    other = next((name for name in names if name != path.name), None)
    if other is None:
        return bool(names)
    if path.name in names:
        raise ValueError(f"{path.parent / other}: its name collides with {path.name}; keep only {path.name}")
    raise ValueError(f"{path.parent / other}: rename it to the exact name {path.name}")


def _load(path: Path, heading: str, parse: Callable[[object], T]) -> T:
    """Parse the single `json` code block under the level-two `heading` of the file `path` with `parse`.

    Raises:
        ParseError - a missing or repeated heading or block, bad JSON, or a rule that `parse` reports
        OSError - the file cannot be read
    """
    text, opening, closing = find_json_block(path, heading)
    block = text.slice(opening, closing + 1)
    try:
        data = json.loads(text.get_text(opening + 1, closing), object_pairs_hook=_unique_object,
                          parse_constant=_reject_constant)
    except json.JSONDecodeError as error:
        raise ParseError(text.slice(opening + error.lineno, opening + error.lineno + 1),
                         instruction=f"Fix the JSON: {error.msg}.") from error
    except (ValueError, RecursionError) as error:
        raise ParseError(block, instruction=f"Fix the JSON: {error}.") from error
    try:
        return parse(data)
    except _InvalidConfiguration as error:
        raise ParseError(block, instruction=f"{error}.") from error


def find_json_block(path: Path, heading: str) -> tuple[DocumentText, int, int]:
    """Return the text of the file `path` and the fence line indexes of its `json` block under the `heading`.

    Raises:
        ParseError - a missing or repeated heading or block
        OSError - the file cannot be read
    """
    text = DocumentText.from_file(path)
    headings = list(heading_lines(text))
    matches = [position for position, (_, match) in enumerate(headings)
               if len(match[1]) == 2 and (match[2] or "").strip() == heading]
    if not matches:
        raise ParseError(text.slice(0, 0), instruction=f"Add a '## {heading}' section with one json code block.")
    if len(matches) > 1:
        index = headings[matches[1]][0]
        raise ParseError(text.slice(index, index + 1), instruction=f"Keep one '## {heading}' section.")
    start = headings[matches[0]][0]
    end = next((index for index, match in headings[matches[0] + 1:] if len(match[1]) <= 2), text.lines_count())

    blocks = [(opening, closing) for opening, closing, info in fenced_blocks(text)
              if start < opening < end and info == "json"]
    if not blocks:
        raise ParseError(text.slice(start, start + 1), instruction=f"Add one json code block under '## {heading}'.")
    if len(blocks) > 1:
        opening, closing = blocks[1]
        raise ParseError(text.slice(opening, closing + 1),
                         instruction=f"Keep one json code block under '## {heading}'.")

    opening, closing = blocks[0]
    return text, opening, closing


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Return the JSON object of `pairs`.

    Raises:
        ValueError - a repeated key
    """
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Repeated JSON key {key!r}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    """Raise ValueError for the non-JSON number `value`, such as `NaN`."""
    raise ValueError(f"{value} is not a JSON value")


def _record(value: object, name: str, required: set[str], optional: tuple[str, ...] = ()) -> dict[str, Any]:
    """Return `value` as an object with the `required` keys and no keys outside `required` and `optional`.

    Raises:
        _InvalidConfiguration - not an object, an unknown key, or a missing key
    """
    if not isinstance(value, dict):
        raise _InvalidConfiguration(f"{name} must be an object")
    unknown = set(value).difference(required, optional)
    if unknown:
        raise _InvalidConfiguration(f"{name} has unknown keys: {', '.join(sorted(unknown))}")
    missing = required - value.keys()
    if missing:
        raise _InvalidConfiguration(f"{name} needs keys: {', '.join(sorted(missing))}")
    return value


def _check_version(value: object, name: str, expected: int = 1) -> None:
    """Raise `_InvalidConfiguration` unless `value` is the integer `expected`."""
    if type(value) is not int or value != expected:
        raise _InvalidConfiguration(f"Unsupported {name} {value!r}. Expected {expected}")


def _read_settings(value: object) -> RepositorySettings:
    """Return the repository settings in `value`; `taskWorkflow` is a required enum.

    Raises:
        _InvalidConfiguration - a broken key, version, branch name, workflow, or migration step
    """
    data = _record(value, "Settings", {"formatVersion", "defaultBranch", _WORKFLOW_KEY, "configVersion", "migrations"})
    _check_version(data["formatVersion"], "formatVersion", _FORMAT_VERSION)
    branch = data["defaultBranch"]
    if not isinstance(branch, str) or not _valid_branch_name(branch):
        raise _InvalidConfiguration("defaultBranch must be a valid Git branch name")
    options = _record(data[_WORKFLOW_KEY], _WORKFLOW_KEY, {"values"}, ("default", "transitions"))
    workflow = _read_field({"type": "enum", "required": True, **options}, _WORKFLOW_KEY)
    version = data["configVersion"]
    if type(version) is not int or version < 1:
        raise _InvalidConfiguration("configVersion must be a positive integer")
    return RepositorySettings(_FORMAT_VERSION, branch, workflow, version, _read_migrations(data["migrations"], version))


def _read_migrations(value: object, version: int) -> tuple[WorkflowMigration, ...]:
    """Return the `migrations` steps in `value`, each advancing by one version and the last ending at `version`.

    Raises:
        _InvalidConfiguration - a broken step, a gap between steps, or a last step that does not end at `version`
    """
    if not isinstance(value, list):
        raise _InvalidConfiguration("migrations must be an array")
    steps: list[WorkflowMigration] = []
    for index, item in enumerate(value):
        name = f"migrations[{index}]"
        data = _record(item, name, {"fromVersion", "toVersion", _WORKFLOW_KEY})
        start, end, renames = data["fromVersion"], data["toVersion"], data[_WORKFLOW_KEY]
        if type(start) is not int or start < 1 or type(end) is not int or end != start + 1:
            raise _InvalidConfiguration(f"{name} must go from a positive configVersion to the next one")
        if steps and start != steps[-1].to_version:
            raise _InvalidConfiguration(f"{name} must start at configVersion {steps[-1].to_version}")
        if not isinstance(renames, dict) or not all(_enum_value(key) and _enum_value(target)
                                                    for key, target in renames.items()):
            raise _InvalidConfiguration(f"{name}.{_WORKFLOW_KEY} must map task statuses to task statuses")
        steps.append(WorkflowMigration(start, end, dict(renames)))
    if steps and steps[-1].to_version != version:
        raise _InvalidConfiguration(f"migrations must end at configVersion {version}")
    return tuple(steps)


def _valid_branch_name(branch: str) -> bool:
    """Return whether `branch` is a valid literal Git branch name."""
    # Apply Git's literal branch/ref rules without interpreting checkout shorthand.
    return (
        branch != "HEAD"
        and not branch.startswith("-")
        and not branch.endswith(".")
        and ".." not in branch
        and "@{" not in branch
        and not _INVALID_BRANCH_CHAR.search(branch)
        and all(part and not part.startswith(".") and not part.endswith(".lock") for part in branch.split("/"))
    )


def _read_schema(value: object, kind: SchemaKind, task_workflow: FieldDefinition) -> FieldSchema:
    """Return the field schema of `kind` cards in `value`. A task schema starts with `FIELD_STATUS`: `task_workflow`.

    Raises:
        _InvalidConfiguration - a broken key, version, field name, or definition; a reserved field
    """
    data = _record(value, "Schema", {"version", "fields"})
    _check_version(data["version"], "schema version")
    if not isinstance(data["fields"], dict):
        raise _InvalidConfiguration("fields must be an object")
    fields: dict[str, FieldDefinition] = {}
    if kind == "task":
        fields[_TASK_STATUS] = task_workflow
    for name, definition in data["fields"].items():
        if not _FIELD_NAME.fullmatch(name):
            raise _InvalidConfiguration(f"Invalid field name {name!r}")
        if name in _RESERVED_FIELDS:
            raise _InvalidConfiguration(f"{name} is reserved")
        fields[name] = _read_field(definition, name)
    return fields


def _read_field(value: object, name: str) -> FieldDefinition:
    """Return the definition of the field `name` in `value`.

    Raises:
        _InvalidConfiguration - a broken key, type, requiredness, enum value, transition, or default
    """
    data = _record(value, name, {"type", "required"}, ("default", "values", "transitions"))
    if not isinstance(data["type"], str) or data["type"] not in FIELD_TYPES:
        raise _InvalidConfiguration(f"{name}.type must be a supported field type")
    kind = cast(FieldType, data["type"])
    required = data["required"]
    if not isinstance(required, bool):
        raise _InvalidConfiguration(f"{name}.required must be a Boolean")

    values: tuple[str, ...] = ()
    transitions: Mapping[str, tuple[str, ...]] | None = None
    if kind == "enum":
        raw_values = data.get("values")
        if not isinstance(raw_values, list) or not raw_values or not all(map(_enum_value, raw_values)):
            raise _InvalidConfiguration(f"{name}.values must list nonempty, single-line enum values")
        values = tuple(raw_values)
        if len(set(values)) != len(values):
            raise _InvalidConfiguration(f"{name}.values must be unique")
        if "transitions" in data:
            transitions = _read_transitions(data["transitions"], name, values)
    elif "values" in data or "transitions" in data:
        raise _InvalidConfiguration(f"{name} can declare values or transitions only for an enum")

    default = data.get("default")
    if "default" in data and not _valid_default(default, kind, required, values):
        raise _InvalidConfiguration(f"{name}.default is invalid for {kind}: {default!r}")
    return FieldDefinition(kind, required, default, values, transitions)


def _enum_value(value: object) -> bool:
    """Return whether `value` is a nonempty single-line string without surrounding blanks."""
    return (
        isinstance(value, str) and bool(value)
        and matches_type(value, "string", ())
        and value == value.strip(" \t")
    )


def _read_transitions(value: object, name: str, values: tuple[str, ...]) -> Mapping[str, tuple[str, ...]]:
    """Return the transitions in `value`: each previous value, current or retired, maps to targets in `values`.

    Raises:
        _InvalidConfiguration - not an object, a broken previous value, or a target outside `values`
    """
    if not isinstance(value, dict):
        raise _InvalidConfiguration(f"{name}.transitions must be an object mapping old values to arrays")
    result: dict[str, tuple[str, ...]] = {}
    for previous, targets in value.items():
        if not _enum_value(previous) or not isinstance(targets, list):
            raise _InvalidConfiguration(f"{name}.transitions[{previous!r}] must map a previous value to an array")
        if not all(isinstance(target, str) and target in values for target in targets):
            raise _InvalidConfiguration(f"{name}.transitions[{previous!r}] must target current enum values")
        result[previous] = tuple(targets)
    return result


def _valid_default(value: object, kind: FieldType, required: bool, values: tuple[str, ...]) -> bool:
    """Return whether `value` is a JSON default of type `kind`; a required field's string default is nonempty."""
    if kind == "integer":
        return type(value) is int
    if kind == "boolean":
        return isinstance(value, bool)
    return isinstance(value, str) and (bool(value) or not required) and matches_type(value, kind, values)


def _read_grants(value: object) -> tuple[Grant, ...]:
    """Return the grants in `value`.

    Raises:
        _InvalidConfiguration - a broken key, version, subject, scope, or action, or a repository-only action in a
            project scope
    """
    data = _record(value, "Permissions", {"version", "grants"})
    _check_version(data["version"], "permissions version")
    if not isinstance(data["grants"], list):
        raise _InvalidConfiguration("grants must be an array")
    grants = []
    for index, raw_grant in enumerate(data["grants"]):
        name = f"grants[{index}]"
        grant = _record(raw_grant, name, {"subject", "scope", "actions"})
        subject, scope, actions = grant["subject"], grant["scope"], grant["actions"]
        if not isinstance(subject, str) or not subject.strip() or "\r" in subject or "\n" in subject:
            raise _InvalidConfiguration(f"{name}.subject must be a nonempty account ID")
        if not isinstance(scope, str) or (scope != "repository" and not _PROJECT_SCOPE.fullmatch(scope)):
            raise _InvalidConfiguration(f"{name}.scope must be repository or project:<CODE>")
        if not isinstance(actions, list):
            raise _InvalidConfiguration(f"{name}.actions must be an array")
        for action in actions:
            if not isinstance(action, str) or action not in _ACTIONS:
                raise _InvalidConfiguration(f"{name}.actions contains an unknown action: {action!r}")
            if scope != "repository" and action in _REPOSITORY_ACTIONS:
                raise _InvalidConfiguration(f"{name}.actions contains a repository-only action: {action!r}")
        grants.append(Grant(subject, scope, tuple(actions)))
    return tuple(grants)
