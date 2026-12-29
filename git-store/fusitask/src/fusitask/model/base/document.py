"""Base document for the version 2 model."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path

from ..base_types import DocumentText
from ..entity_ids import check_canonical_file_path
from ..errors import ParseError
from .sections_base import Section, create_sections, extract_unknown_sections


class Document():
    """A card file parsed into a tree of sections."""

    file_path: Path
    path: str
    filename: str
    body: dict[str,Section]
    structure: Mapping[str, object]
    normalized:str
    newline: str

    def __init__(self, file_path: Path, changed_lines: Callable[[Path], set[int] | None],
                 structure: Mapping[str, object], unknown_section_target: str = "*.Description") -> None:
        """Read the card at `file_path` and split it into the sections `structure` declares.

        `changed_lines(file_path)` marks the card's lines. Keep the first line's ending for writes. Move headings the structure lacks, with their text, under the
        section at the dotted path `unknown_section_target`; an empty path leaves them in `body`.

        Raises:
            FileNotFoundError - no card file
            ParseError - an unknown heading and no target section
        """
        self.file_path = file_path
        input_str = DocumentText.from_file(self.file_path, changed_lines)
        # Writes use the ending of the first line, so a CRLF card stays CRLF.
        first_line = next(iter(input_str), (0, ""))[1]
        self.newline = "\r\n" if first_line.endswith("\r\n") else "\n"
        unknown_sections, known_text = extract_unknown_sections(input_str, structure, 1)
        self.body = create_sections(known_text, structure, 1)
        self.body.update(unknown_sections)
        self.path = str(self.file_path.parent)
        self.filename = self.file_path.name
        self.structure = structure
        self.normalized = ""
        unknown = self.get_unknown_sections()
        if len(unknown) > 0 and len(unknown_section_target) > 0:
            spath = unknown_section_target.split(".")
            target_section = self.body.get(spath[0])
            for p in spath[1:]:
                target_section = target_section.sections.get(p) if target_section is not None else None
            if target_section is None:
                # A card without the target section, such as a sprint list, cannot hold custom headings.
                heading = unknown[0].heading
                # Only a heading in the file can be unknown.
                assert heading is not None
                raise ParseError(heading, "no heading after the title")
            for section in unknown:
                section.level = target_section.level + 1
                section.normalize()
                target_section.text.append(section.normalized)
                del self.body[section.header]

    @property
    def title(self) -> str:
        """Return the text of the title heading, `Untitled` without one."""
        return self.body["*"].header

    def normalize(self) -> None:
        """Render the declared root sections into `normalized`, in `structure` order."""
        self.normalized = ""
        for name in self.structure.keys():
            self.body[name].normalize()
            self.normalized += self.body[name].normalized

    def get_unknown_sections(self) -> list[Section]:
        """Return the sections in `body` that `structure` does not declare at its top level."""
        return [ s for (n,s) in self.body.items() if n not in self.structure]

    def write(self, path: Path | None = None) -> None:
        """Write `normalized` to `path`, by default the card's own file, with the card's line ending.

        Call `normalize()` first.

        Raises:
            ValueError - path containing ".." or a symlink
        """
        with check_canonical_file_path(path or self.file_path).open("w", encoding="utf-8", newline="") as file:
            file.write(self.normalized.replace("\r\n", "\n").replace("\n", self.newline))
