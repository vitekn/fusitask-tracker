"""Entity link with shared path parsing and rendering."""

from __future__ import annotations

from os.path import relpath
from pathlib import Path
import re
from urllib.parse import quote, unquote

from ..base_types import DocumentText, EntityText
from ..entity_ids import EntityId
from ..errors import ParseError
from .entities_base import EntityStore, Entity


# A link's path, in angle brackets or bare, with backslash escapes, and the parenthesis that closes the link.
_DESTINATION = re.compile(r"(?:<((?:\\.|[^<>\\])+)>|((?:\\.|[^\s()<>\\])+))\)")
_ESCAPED_PUNCTUATION = re.compile(r"\\([!-/:-@\[-`{-~])")


def relative_link_path(target_id: EntityId, source_dir: str | Path) -> str:
    """Return the URL-quoted POSIX path from `source_dir`, `.` when empty, to the card of `target_id`."""
    return quote(Path(relpath(target_id.path / target_id.filename, source_dir or ".")).as_posix())


def render_link(identifier: EntityId, relative_path: str) -> str:
    """Return `[ID](relative_path)` for `identifier`, escaping brackets in the ID."""
    label = identifier.id.replace("[", r"\[").replace("]", r"\]")
    return f"[{label}]({relative_path})"


def _source_directory(original: DocumentText, store: EntityStore) -> Path:
    """Return the directory of the document holding `original`, relative to the store's tracking root.

    Return an empty path for text without a path.

    Raises:
        ValueError - directory outside the tracking root
    """
    return Path(original.path).absolute().relative_to(store.tracking_root) if original.path else Path()


def _resolve_path(source: str, destination: str) -> str | None:
    """Return the tracker-relative path that `destination` leads to from the document at `source`, without opening it.

    Return None for an absolute path, a trailing `/`, a `\\`, `:`, `?`, `#`, or NUL, bad percent-encoding, an encoded
    `.`, `..`, or separator, or a path above the tracking root.
    """
    if destination.startswith("/") or destination.endswith("/") or any(
        character in destination for character in "\\:?#\0"
    ):
        return None
    parts = source.split("/")[:-1]
    for component in destination.split("/"):
        try:
            part = unquote(component, errors="strict")
        except UnicodeDecodeError:
            return None
        if part != component and (part in {".", ".."} or any(char in part for char in "/\\\0")):
            return None
        if not part or part == ".":
            continue
        if part == "..":
            if not parts:
                return None
            parts.pop()
        else:
            parts.append(part)
    return "/".join(parts)


def _written_destination(line: str, start: int, source: Path) -> str | None:
    """Return the tracker-relative path of the link destination at `start` in `line`.

    Return None when the destination is invalid, empty, not followed by `)`, or does not resolve from `source`.
    """
    destination = _DESTINATION.match(line, start)
    if destination is None:
        return None
    return _resolve_path(source.as_posix(), _ESCAPED_PUNCTUATION.sub(r"\1", destination[1] or destination[2]))


class EntityLink(EntityText):
    """A relationship row naming an entity by ID, with its source text and normalized form."""

    label: EntityId
    container_relative_path: str

    def __init__(self, original: DocumentText, label: EntityId, store: EntityStore) -> None:
        """Keep the row `original`, its stripped text, the target `label`, `store`, and the row's directory."""
        super().__init__(original, original.get_text().strip())
        self.label = label
        self.store = store
        self.container_relative_path = _source_directory(original, store).as_posix()

    def normalize(self) -> None:
        """Leave the row as written. Override to render the canonical row."""

    def get_target(self) -> Entity:
        """Return the entity `label` names, loaded through the store.

        Raises:
            ParseError - at the row, the card is missing
        """
        try:
            return self.store.get_object(self.label)
        except FileNotFoundError as error:
            path = (self.label.path / self.label.filename).as_posix()
            raise ParseError(self.original, f"an existing card {path}") from error

    def written_path(self) -> str | None:
        """Return the tracker-relative path of the row's inline link: None without one, "" if it does not resolve."""
        line = self.original.get_text()
        start = line.find("](")
        if start < 0:
            return None
        source = _source_directory(self.original, self.store) / (self.original.filename or "document.md")
        return _written_destination(line, start + 2, source) or ""
