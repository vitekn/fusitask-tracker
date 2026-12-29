"""Observer callbacks for changes to parsed card fields and link sections."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from .model.base.entities_base import link_source_rows
from .model.base_types import EntityText
from .model.entities import Entity
from .model.fields import Field
from .model.links import EntityLink
from .sync.dispatch import sync_field, sync_links, sync_new_card, sync_title


def comparison_value(item: Field | Sequence[EntityText] | None) -> str | list[str] | None:
    """Return what decides whether `item` changed: a field's value, a link list's source rows, or None."""
    if isinstance(item, Field):
        return item.field_value.normalized
    return link_source_rows(item)


@dataclass(frozen=True)
class ChangeContext:
    """The working entity a change belongs to, its section path, and whether the card has a committed version."""

    entity: Entity
    section_path: str
    has_history: bool


class CardChangeObserver(Protocol):
    """Receive the changes `compare_card_items` finds between a committed and a working card."""

    def on_field_changed(self, old: Field | None, new: Field | None, context: ChangeContext) -> None:
        """Handle a changed `## Fields` row. `old` or `new` is None for an absent row."""

    def on_links_changed(self, old: Sequence[EntityLink] | None, new: Sequence[EntityLink] | None,
                         context: ChangeContext) -> None:
        """Handle a changed link section. `old` or `new` is None for an absent section."""

    def on_title_changed(self, old: str, new: str, context: ChangeContext) -> None:
        """Handle a committed card's title change from `old` to `new`."""

    def on_card_added(self, context: ChangeContext) -> None:
        """Handle a card without a committed version."""


class EntityChangeDispatcher:
    """Forward each change to its entity, which logs it, then to the `sync` package, which updates other cards."""

    def on_field_changed(self, old: Field | None, new: Field | None, context: ChangeContext) -> None:
        """Call `on_field_changed` of the context's entity, then `sync_field()`, with the rows and `has_history`."""
        context.entity.on_field_changed(old, new, context.has_history)
        sync_field(context.entity, old, new, context.has_history)

    def on_links_changed(self, old: Sequence[EntityLink] | None, new: Sequence[EntityLink] | None,
                         context: ChangeContext) -> None:
        """Call `on_links_changed` of the context's entity, then `sync_links()`, with the links and section path."""
        context.entity.on_links_changed(old, new, context.section_path)
        sync_links(context.entity, old, new, context.section_path)

    def on_title_changed(self, old: str, new: str, context: ChangeContext) -> None:
        """Call `on_title_changed` of the context's entity, then `sync_title()`."""
        context.entity.on_title_changed(old, new)
        sync_title(context.entity)

    def on_card_added(self, context: ChangeContext) -> None:
        """Call `on_card_added` of the context's entity, then `sync_new_card()`."""
        context.entity.on_card_added()
        sync_new_card(context.entity)
