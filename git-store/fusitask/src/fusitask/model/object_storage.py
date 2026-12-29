"""Load and cache entity documents by their typed identifiers."""

from datetime import datetime, timezone
from functools import cached_property
from pathlib import Path

from ..configuration import Configuration, load_configuration, load_sprint_order
from ..git import GitError, changed_files, changed_lines, run_git
from .base_types import SprintState
from .entities import ENTITY_TYPE_BY_ID, EntityStore, Entity, get_entity
from .entity_ids import EntityId, SprintId, TaskId, check_canonical_file_path
from .fields import AssigneeField


class ObjectStorage(EntityStore):
    """Load the entities of one tracker checkout by ID, each at most once until `sync()`, and its configuration."""

    def __init__(self, tracking_root: Path) -> None:
        """Use the tracker directory `tracking_root`, resolved to an absolute path, and empty caches.

        Set `reference_time`, the cards' "now", to the current UTC second.
        """
        self.tracking_root = tracking_root.resolve()
        self.reference_time = datetime.now(timezone.utc).replace(microsecond=0)
        self._objects: dict[EntityId, Entity] = {}
        self._sprint_orders: dict[str, tuple[str, ...]] = {}
        self._rewritten: set[Path] = set()

    @cached_property
    def configuration(self) -> Configuration:
        """Read the `CONFIG` files of the tracking root on first use and return them after.

        Raises:
            ValueError - a missing file, wrong path case, or a symlink
            ParseError - a broken configuration file
            OSError - a file cannot be read
        """
        return load_configuration(self.tracking_root)

    @cached_property
    def account(self) -> str | None:
        """Read the `fusitask.account` Git setting of the repository holding the tracking root on first use.

        Return the account ID, or None when the setting is unset or empty.

        Raises:
            GitError - Git fails other than for an unset setting
        """
        try:
            return run_git(self.tracking_root, "config", "--get", "fusitask.account").strip() or None
        except GitError as error:
            # Exit status 1 means the setting is unset.
            if error.returncode == 1:
                return None
            raise

    def project_sprint_order(self, code: str) -> tuple[str, ...]:
        """Return the active sprint group order of the project `code`, read on first use.

        It is the project's `config.md` order, or the task workflow order without one.

        Raises:
            ValueError - wrong path case or a symlink, or a configuration error
            ParseError - a broken `config.md` or configuration file
            OSError - a file cannot be read
        """
        if code not in self._sprint_orders:
            values = self.configuration.task_workflow.values
            self._sprint_orders[code] = load_sprint_order(self.tracking_root, code, values)
        return self._sprint_orders[code]

    def resolve_file_path(self, id: EntityId) -> Path:
        """Return the absolute path of the card for `id` under the tracking root. The file need not exist.

        Raises:
            ValueError - absolute ID path, or ".." or a symlink in the result
        """
        path = id.path / id.filename
        if path.anchor:
            raise ValueError(f"Expected a tracker-relative entity path, got {path}")
        return check_canonical_file_path(self.tracking_root / path)

    @cached_property
    def _changed_files(self) -> dict[Path, set[int] | None]:
        """Read `changed_files()` of the tracking root on first use and return it after.

        Raises:
            GitError - git fails, including for a tracking root outside a Git repository
        """
        return changed_files(self.tracking_root)

    def changed_lines(self, path: Path) -> set[int] | None:
        """Return the numbers of the lines in the card file `path` that differ from `HEAD`, None when all are new.

        One Git listing on the first call answers for every file but those passed to `mark_rewritten()`.

        Raises:
            GitError - git fails, including for a tracking root outside a Git repository
        """
        lines = changed_lines(path) if path in self._rewritten else self._changed_files.get(path, set())
        # The caller edits its markers.
        return lines if lines is None else set(lines)

    def mark_rewritten(self, path: Path) -> None:
        """Ask Git again for the changed lines of the card file `path`, written or moved there since the first read."""
        self._rewritten.add(path)

    def get_object(self, id: EntityId) -> Entity:
        """Return the entity for `id`, reading its card on the first request and returning the cached entity after.

        `ENTITY_TYPE_BY_ID` gives the entity class for the ID's type. Recheck the path, cache loaded entities.

        Raises:
            ValueError - bad path
            FileNotFoundError - no card file
            ParseError - card does not parse
            TypeError - unsupported ID type
        """
        cached = self._objects.get(id)
        if cached is not None:
            self.resolve_file_path(id)
            return cached

        create_entity = ENTITY_TYPE_BY_ID.get(type(id))
        if create_entity is None:
            raise TypeError(f"Unsupported entity ID type {type(id).__name__}")
        entity = create_entity(id, self)
        self._objects[id] = entity
        return entity

    def sprint_state(self, id: SprintId) -> SprintState:
        """Return the state of the sprint `id`, loaded with `get_object()`.

        Raises:
            ValueError - bad path
            FileNotFoundError - no card file
            ParseError - card does not parse
        """
        return get_entity(self, id).field_state.state

    def task_assignee(self, id: TaskId) -> AssigneeField:
        """Return the assignee row of the task `id`, loaded with `get_object()`.

        Raises:
            ValueError - bad path
            FileNotFoundError - no card file
            ParseError - card does not parse
        """
        return get_entity(self, id).field_assignee

    def sync(self) -> None:
        """Write every entity loaded so far, then empty the cache so later lookups reread their files.

        Skip entities loaded while writing, such as link targets. A failed write keeps the earlier writes and the cache.
        """
        for entity in list(self._objects.values()):
            self.mark_rewritten(entity.document.file_path)
            entity.write()
        self._objects.clear()
