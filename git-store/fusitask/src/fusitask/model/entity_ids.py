"""Entity and account identifiers for version 2 documents."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
import re
from typing import ClassVar

from .base_types import DocumentText, EntityText


_PROJECT_CODE = r"[A-Z][A-Z0-9]*"
_SEQUENCE_NUMBER = r"(?:(?!0000)[0-9]{4}|[1-9][0-9]{4,})"
_TASK_ID_PREFIX = "TASK-"
_EPIC_ID_PREFIX = "EPIC-"
_SPRINT_ID_PREFIX = "SPRINT-"
_SPRINT_LIST_ID_PREFIX = "SPRINTLIST-"
_PROJECT_ID_PREFIX = "PROJECT-"
_TASK_DIRECTORY = "all_tasks"
_EPIC_DIRECTORY = "all_epics"
_SPRINT_DIRECTORY = "all_sprints"
_PROJECT_DIRECTORY = "projects"
_SPRINT_LIST_DIRECTORY = "sprints"
SPRINT_LIST_FILENAMES = ("active.md", "backlog.md", "completed.md")
_USER_DIRECTORY = "all_users"
_PROJECT_FILENAME = "readme.md"
_ENTITY_ID_PATTERN = re.compile(r"[^\r\n]+")
TASK_ID_PATTERN = re.compile(rf"{_TASK_ID_PREFIX}{_PROJECT_CODE}-{_SEQUENCE_NUMBER}")
EPIC_ID_PATTERN = re.compile(rf"{_EPIC_ID_PREFIX}{_PROJECT_CODE}-(?:[0-9]{{4}}|[1-9][0-9]{{4,}})")
SPRINT_ID_PATTERN = re.compile(rf"{_SPRINT_ID_PREFIX}{_PROJECT_CODE}-{_SEQUENCE_NUMBER}")
_SPRINT_LIST_ID_PATTERN = re.compile(rf"{_SPRINT_LIST_ID_PREFIX}({_PROJECT_CODE})-(ACTIVE|BACKLOG|COMPLETED)")
_PROJECT_ID_PATTERN = re.compile(rf"{_PROJECT_ID_PREFIX}{_PROJECT_CODE}")
_USER_ID_PATTERN = re.compile(r"(?:[^\W_]|-)+_(?:[^\W_]|-)+(?:_[\w-]+)?")


def check_canonical_file_path(path: Path) -> Path:
    """Return the absolute card `path` unchanged.

    Raises:
        ValueError - `..` or a symlink in it
    """
    if path.resolve() != path:
        raise ValueError(f"Expected a canonical entity file path, got {path}")
    return path


def _card_stem(path: Path, directory: str, pattern: re.Pattern[str]) -> str:
    """Return the stem of `path`, a Markdown file directly in `directory` whose stem matches `pattern`.

    Raises:
        ValueError - another directory, suffix, or stem
    """
    if path.parent.parts != (directory,) or path.suffix != ".md" or pattern.fullmatch(path.stem) is None:
        raise ValueError(f"Invalid entity path {path!s}. Expected {directory}/<ID>.md with ID matching {pattern.pattern}")
    return path.stem


class EntityId(ABC):
    """Base class for tracking IDs with a directory and filename."""

    directory: ClassVar[Path | None] = None
    id: str
    path: Path
    filename: str

    @abstractmethod
    def __init__(self, input_str: str) -> None:
        """Trim `input_str`, replace spaces with hyphens, and uppercase it as `id`.

        Raises:
            ValueError - empty or several lines
        """
        self.id = input_str.strip().replace(" ", "-").upper()
        if _ENTITY_ID_PATTERN.fullmatch(self.id) is None:
            raise ValueError(f"Invalid {type(self).__name__} {input_str!r}. Expected {_ENTITY_ID_PATTERN.pattern}")

    def __eq__(self, other: object) -> bool:
        """Compare the type and `id` with another entity ID."""
        if not isinstance(other, EntityId):
            return NotImplemented
        return type(self) is type(other) and self.id == other.id

    def __hash__(self) -> int:
        """Hash the type and `id`."""
        return hash((type(self), self.id))

    @staticmethod
    def from_path(path: Path) -> EntityId:
        """Return the ID of the card at the tracker-relative `path`.

        Raises:
            ValueError - not a card path
        """
        return create_id_from_path(path)


class ProjectEntityId(EntityId):
    """Base class for the ID of a project or of a card that belongs to one."""

    @property
    def project_code(self) -> str:
        """Return the project code in the ID, such as `FOO` in `TASK-FOO-0001`."""
        return self.id.split("-")[1]


class FileId(EntityId):
    """The identifier of a file at an arbitrary path."""

    def __init__(self, path: Path, filename: str) -> None:
        """Identify the file `filename` in the directory `path`. The `id` is its POSIX path."""
        self.path = path
        self.filename = filename
        self.id = (path / filename).as_posix()

    @staticmethod
    def from_path(path: Path) -> FileId:
        """Return the ID of the file at `path`."""
        return FileId(path.parent, path.name)


class TaskId(ProjectEntityId):
    """The identifier of a task."""

    directory = Path(_TASK_DIRECTORY)

    def __init__(self, input_str: str) -> None:
        """Parse `input_str` as a task ID, adding `TASK-` when missing. The card is `all_tasks/<ID>.md`.

        Raises:
            ValueError - not `TASK-<PROJECT>-<number>` with a number from 0001
        """
        super().__init__(input_str)
        if not self.id.startswith(_TASK_ID_PREFIX):
            self.id = _TASK_ID_PREFIX + self.id
        if TASK_ID_PATTERN.fullmatch(self.id) is None:
            raise ValueError(f"Invalid TaskId {input_str!r}. Expected {TASK_ID_PATTERN.pattern}")
        self.path = self.directory
        self.filename = f"{self.id}.md"

    @staticmethod
    def from_path(path: Path) -> TaskId:
        """Return the ID of the task card at `path`.

        Raises:
            ValueError - not `all_tasks/<ID>.md`
        """
        return TaskId(_card_stem(path, _TASK_DIRECTORY, TASK_ID_PATTERN))


class EpicId(ProjectEntityId):
    """The identifier of an epic."""

    directory = Path(_EPIC_DIRECTORY)

    def __init__(self, input_str: str) -> None:
        """Parse `input_str` as an epic ID, adding `EPIC-` when missing. The card is `all_epics/<ID>.md`.

        Raises:
            ValueError - not `EPIC-<PROJECT>-<number>` with a number from 0000
        """
        super().__init__(input_str)
        if not self.id.startswith(_EPIC_ID_PREFIX):
            self.id = _EPIC_ID_PREFIX + self.id
        if EPIC_ID_PATTERN.fullmatch(self.id) is None:
            raise ValueError(f"Invalid EpicId {input_str!r}. Expected {EPIC_ID_PATTERN.pattern}")
        self.path = self.directory
        self.filename = f"{self.id}.md"

    @staticmethod
    def from_path(path: Path) -> EpicId:
        """Return the ID of the epic card at `path`.

        Raises:
            ValueError - not `all_epics/<ID>.md`
        """
        return EpicId(_card_stem(path, _EPIC_DIRECTORY, EPIC_ID_PATTERN))


class SprintId(ProjectEntityId):
    """The identifier of a sprint."""

    directory = Path(_SPRINT_DIRECTORY)

    def __init__(self, input_str: str) -> None:
        """Parse `input_str` as a sprint ID, adding `SPRINT-` when missing. The card is `all_sprints/<ID>.md`.

        Raises:
            ValueError - not `SPRINT-<PROJECT>-<number>` with a number from 0001
        """
        super().__init__(input_str)
        if not self.id.startswith(_SPRINT_ID_PREFIX):
            self.id = _SPRINT_ID_PREFIX + self.id
        if SPRINT_ID_PATTERN.fullmatch(self.id) is None:
            raise ValueError(f"Invalid SprintId {input_str!r}. Expected {SPRINT_ID_PATTERN.pattern}")
        self.path = self.directory
        self.filename = f"{self.id}.md"

    @staticmethod
    def from_path(path: Path) -> SprintId:
        """Return the ID of the sprint card at `path`.

        Raises:
            ValueError - not `all_sprints/<ID>.md`
        """
        return SprintId(_card_stem(path, _SPRINT_DIRECTORY, SPRINT_ID_PATTERN))


class ProjectId(ProjectEntityId):
    """The identifier of a project."""

    directory = Path(_PROJECT_DIRECTORY)

    def __init__(self, input_str: str) -> None:
        """Parse `input_str` as a project ID, adding `PROJECT-` when missing.

        The card is `projects/<CODE>/readme.md`.

        Raises:
            ValueError - not `PROJECT-<CODE>`
        """
        super().__init__(input_str)
        if not self.id.startswith(_PROJECT_ID_PREFIX):
            self.id = _PROJECT_ID_PREFIX + self.id
        if _PROJECT_ID_PATTERN.fullmatch(self.id) is None:
            raise ValueError(f"Invalid ProjectId {input_str!r}. Expected {_PROJECT_ID_PATTERN.pattern}")
        self.path = self.directory / self.project_code
        self.filename = _PROJECT_FILENAME

    @staticmethod
    def from_path(path: Path) -> ProjectId:
        """Return the ID of the project card at `path`.

        Raises:
            ValueError - not `projects/<CODE>/readme.md`
        """
        parts = path.parts
        if (
            len(parts) != 3
            or parts[0] != _PROJECT_DIRECTORY
            or parts[2] != _PROJECT_FILENAME
            or re.fullmatch(_PROJECT_CODE, parts[1]) is None
        ):
            raise ValueError(f"Invalid project path {path!s}. Expected projects/<PROJECT_CODE>/readme.md")
        return ProjectId(parts[1])


class SprintListId(ProjectEntityId):
    """The project and kind identify one sprint-list document."""

    directory = ProjectId.directory

    def __init__(self, input_str: str) -> None:
        """Parse `input_str` as `SPRINTLIST-<CODE>-<KIND>`, adding the prefix when missing.

        The card is `projects/<CODE>/sprints/<kind>.md`, where the kind is `ACTIVE`, `BACKLOG`, or `COMPLETED`.

        Raises:
            ValueError - another form
        """
        super().__init__(input_str)
        if not self.id.startswith(_SPRINT_LIST_ID_PREFIX):
            self.id = _SPRINT_LIST_ID_PREFIX + self.id
        match = _SPRINT_LIST_ID_PATTERN.fullmatch(self.id)
        if match is None:
            raise ValueError(f"Invalid SprintListId {input_str!r}. Expected {_SPRINT_LIST_ID_PATTERN.pattern}")
        self.path = self.directory / match[1] / _SPRINT_LIST_DIRECTORY
        self.filename = f"{match[2].lower()}.md"

    @staticmethod
    def from_project(project_id: ProjectId, kind: str) -> SprintListId:
        """Return the ID of the `kind` sprint list of `project_id`."""
        return SprintListId(f"{project_id.project_code}-{kind}")

    @staticmethod
    def from_path(path: Path) -> SprintListId:
        """Return the ID of the sprint list at `path`.

        Raises:
            ValueError - not `projects/<CODE>/sprints/<kind>.md`
        """
        parts = path.parts
        if (
            len(parts) != 4
            or parts[0] != _PROJECT_DIRECTORY
            or re.fullmatch(_PROJECT_CODE, parts[1]) is None
            or parts[2] != _SPRINT_LIST_DIRECTORY
            or path.name not in SPRINT_LIST_FILENAMES
        ):
            raise ValueError(f"Invalid sprint list path {path!s}")
        return SprintListId(f"{parts[1]}-{path.stem}")


class UserId(EntityId):
    """The filename stem of a user profile."""

    directory = Path(_USER_DIRECTORY)

    def __init__(self, input_str: str) -> None:
        """Parse `input_str`, a profile filename stem such as `Ana_Silva`. The card is `all_users/<stem>.md`.

        Raises:
            ValueError - not two or more names joined by underscores
        """
        if _USER_ID_PATTERN.fullmatch(input_str) is None:
            raise ValueError(f"Invalid UserId {input_str!r}. Expected {_USER_ID_PATTERN.pattern}")
        super().__init__(input_str)
        self.path = self.directory
        self.filename = f"{input_str}.md"

    @staticmethod
    def from_path(path: Path) -> UserId:
        """Return the ID of the profile at `path`.

        Raises:
            ValueError - not `all_users/<stem>.md`
        """
        return UserId(_card_stem(path, _USER_DIRECTORY, _USER_ID_PATTERN))


def is_placeholder(value: str) -> bool:
    """Return whether the ID text `value` has the number `0000`, which stands for an unassigned number."""
    return value.endswith("-0000")


def directory_for_id_type(id_type: type[EntityId]) -> Path:
    """Return the top-level directory of `id_type`, relative to the tracking root.

    Raises:
        ValueError - the type has no fixed directory
    """
    if id_type.directory is None:
        raise ValueError(f"{id_type.__name__} has no fixed directory")
    return id_type.directory


# Sprint lists share the project directory, so `create_id_from_path()` recognizes them by their path.
_ID_TYPES: tuple[type[EntityId], ...] = (TaskId, EpicId, SprintId, ProjectId, UserId)
_ID_TYPE_BY_DIRECTORY = {directory_for_id_type(id_type).name: id_type for id_type in _ID_TYPES}


def create_id_from_path(path: Path) -> EntityId:
    """Return the entity ID of the card at the tracker-relative `path`.

    Raises:
        ValueError - not a card path
    """
    parts = path.parts
    if len(parts) == 4 and parts[0] == _PROJECT_DIRECTORY and parts[2] == _SPRINT_LIST_DIRECTORY:
        return SprintListId.from_path(path)
    entity_type = _ID_TYPE_BY_DIRECTORY.get(parts[0]) if parts else None
    if entity_type is None:
        raise ValueError(f"Unrecognized entity path {path!s}")
    return entity_type.from_path(path)


class AccountId(EntityText):
    """The account identifier stored as a comment's author."""

    def __init__(self, input_str: DocumentText) -> None:
        """Keep the account ID `input_str` as written."""
        super().__init__(input_str, input_str.get_text())
