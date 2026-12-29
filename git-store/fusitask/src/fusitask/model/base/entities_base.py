"""Entity interface, change dispatch, and shared change logging."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
import logging
from pathlib import Path
from typing import ClassVar

from ..base_types import DocumentText, EntityText, SprintState
from ..entity_ids import EntityId, SprintId, TaskId, is_placeholder
from ..errors import ParseError
from ..fields import AssigneeField, Field, IdField, IdFieldT, field_row
from ...configuration import Configuration
from ..custom_fields import CustomFields
from .document import Document


logger = logging.getLogger("fusitask.card_changes")


class EntityStore(ABC):
    """Resolve card paths and load entities by typed ID."""

    tracking_root: Path
    # One aware UTC instant, in whole seconds, that every card read through this store uses as "now".
    reference_time: datetime

    @abstractmethod
    def resolve_file_path(self, id: EntityId) -> Path:
        """Return the absolute path of the card for `id`."""

    @abstractmethod
    def changed_lines(self, path: Path) -> set[int] | None:
        """Return the numbers of the lines in the card file `path` that differ from `HEAD`, None when all are new."""

    @abstractmethod
    def get_object(self, id: EntityId) -> Entity:
        """Return the entity for `id`."""

    @abstractmethod
    def sprint_state(self, id: SprintId) -> SprintState:
        """Return the state of the sprint `id`."""

    @abstractmethod
    def task_assignee(self, id: TaskId) -> AssigneeField:
        """Return the assignee row of the task `id`."""

    @property
    @abstractmethod
    def configuration(self) -> Configuration:
        """Return the tracker configuration."""

    @property
    @abstractmethod
    def account(self) -> str | None:
        """Return the contributor's account ID from the `fusitask.account` Git setting, or None without one."""

    @abstractmethod
    def project_sprint_order(self, code: str) -> tuple[str, ...]:
        """Return the active sprint group order of the project `code`."""


class Entity(ABC):
    """An entity: its typed ID, its parsed card, and the store that loads related entities.

    `field_handlers` maps a field name to the function that applies its change to this card. The `fusitask.sync`
    package applies changes to other cards.
    """

    id: EntityId
    document: Document
    field_id: IdField | None = None
    custom_fields: CustomFields | None = None
    field_handlers: ClassVar[Mapping[str, Callable[..., None]]] = {}

    def __init__(self, id: EntityId, document: Document, store: EntityStore) -> None:
        """Keep `id`, the parsed `document`, and `store`."""
        self.id = id
        self.document = document
        self.store = store

    def normalize(self) -> None:
        """Render the card. Override to rebuild its sections from the entity's members first."""
        self.document.normalize()

    @abstractmethod
    def write(self) -> None:
        """Render the entity's members into its card and write the file."""

    def on_field_changed(self, old: Field | None, new: Field | None, has_history: bool) -> None:
        """Log a changed `## Fields` row and pass `old`, `new`, and `has_history` to the handler for its name.

        A name without a handler goes to `custom_fields`, if any. `old` or `new` is None for an absent row.
        """
        _log_field_change(self, old, new)
        handler = self.field_handlers.get(get_field_name(old, new))
        if handler is not None:
            handler(self, old, new, has_history)
        elif self.custom_fields is not None:
            self.custom_fields.on_field_changed(old, new, has_history)

    def on_links_changed(self, old: Sequence[EntityText] | None, new: Sequence[EntityText] | None,
                         section_path: str) -> None:
        """Log the changed link section `section_path`. `old` or `new` is None for an absent section."""
        logger.info("on_links_changed entity=%s section=%r old=%r new=%r",
                    self.id.id, section_path, link_source_rows(old), link_source_rows(new))

    def check(self) -> None:
        """Check what needs the whole card. Override to add checks; the base has none.

        Raises:
            ParseError - a problem, at its line
        """

    def on_title_changed(self, old: str, new: str) -> None:
        """Log the title change from `old` to `new`."""
        logger.info("on_title_changed entity=%s old=%r new=%r", self.id.id, old, new)

    def on_card_added(self) -> None:
        """Log a card without a committed version and add its custom field defaults."""
        logger.info("on_card_added entity=%s", self.id.id)
        if self.custom_fields is not None:
            self.custom_fields.apply_defaults()


def check_id_matches_path(entity: Entity) -> None:
    """Check that the FIELD_ID of `entity` names the card at its path. Cards without FIELD_ID pass.

    Raises:
        ParseError - at FIELD_ID, naming another card
    """
    field = entity.field_id
    if field is not None and field.entity_id.id != entity.id.id:
        raise ParseError(field.original, f"the ID {entity.id.id} from the filename")


def read_id_row(rows: Mapping[str, Field], source: DocumentText, id: EntityId, id_field_type: type[IdFieldT],
                example: str) -> IdFieldT:
    """Return the ID row of a card from its `## Fields` text `source`, whose filled rows by name are `rows`.

    When `id`, from the filename, has the field's ID type, it replaces a missing row or a `-0000` placeholder.

    Raises:
        ParseError - an invalid ID; at `source`, with the ID `example`, no row and no ID in the filename
    """
    row = rows.get(IdField.model_name)
    has_id = isinstance(id, id_field_type.id_type)
    if row is not None and not (has_id and is_placeholder(row.field_value.normalized)):
        return id_field_type(row)
    if has_id:
        return id_field_type.from_id(id)
    raise ParseError(source, f"a FIELD_ID row such as {field_row(IdField.model_name, example)}, since the filename gives no ID")


def restore_committed_id(entity: Entity, old: Field | None, new: Field | None,
                         id_field_type: type[IdField]) -> IdField:
    """Return the ID row of the committed card `entity` after its ID row changed from `old` to `new`.

    An absent or empty `new`, or a `-0000` placeholder, gets the committed row back, or a row with the card's ID.
    A `new` naming the card's own ID is kept.

    Raises:
        ParseError - at `new`, another ID
    """
    value = new.field_value.normalized if new is not None else ""
    if new is not None and value and not is_placeholder(value):
        field = id_field_type(new)
        if field.entity_id != entity.id:
            raise ParseError(new.original, instruction=f"Set this row back to {field_row(IdField.model_name, entity.id.id)} "
                             "or clear it: a committed card keeps its ID. If you copied another card over this file, restore "
                             "the file with git restore.")
        return field
    return id_field_type(old) if old is not None and old.field_value.normalized else id_field_type.from_id(entity.id)


def on_id_row_changed(entity: Entity, old: Field | None, new: Field | None, has_history: bool) -> None:
    """Apply a changed ID row of `entity`, which has `field_id`: a committed card restores or keeps its ID.

    Raises:
        ParseError - at `new`, another ID
    """
    # A new card has no committed ID to restore.
    if has_history:
        assert entity.field_id is not None
        entity.field_id = restore_committed_id(entity, old, new, type(entity.field_id))


def get_field_name(old: Field | None, new: Field | None) -> str:
    """Return the normalized name of `old`, or of `new` when `old` is None. One of them is a row."""
    field = old if old is not None else new
    assert field is not None
    return field.field_name.normalized


def _log_field_change(entity: Entity, old: Field | None, new: Field | None) -> None:
    """Log a `## Fields` row change of `entity` with its old and new values, None for an absent row."""
    before = old.field_value.normalized if old is not None else None
    after = new.field_value.normalized if new is not None else None
    logger.info("on_field_changed entity=%s section='Fields' field=%s old=%r new=%r",
                entity.id.id, get_field_name(old, new), before, after)


def link_source_rows(links: Sequence[EntityText] | None) -> list[str] | None:
    """Return the source text of each link in `links`, or None for None. A CRLF counts as LF."""
    # A checkout can convert line endings, so the committed row and the working one can differ in them.
    return [link.original.get_text().replace("\r\n", "\n") for link in links] if links is not None else None
