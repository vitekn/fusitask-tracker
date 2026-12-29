"""Links to sprints."""

from __future__ import annotations

import re
from ..base.entities_base import EntityStore
from ..base_types import DocumentText
from ..entity_ids import SprintId, SPRINT_ID_PATTERN
from ..errors import ParseError
from ..base.links_base import EntityLink, relative_link_path, render_link


_SPRINT_LINK_ID = re.compile(rf"(?<![\w-]){SPRINT_ID_PATTERN.pattern}(?![\w-])", re.IGNORECASE | re.ASCII)


class SprintLink(EntityLink):
    """A row linking a sprint, written `- [SPRINT-ID](path) Title [STATE]`."""

    label: SprintId

    #sprint link normalize format - " - [id](path)Sprint title= the header from * section [SPRINT_STATE]"
    def __init__(self, input_str: DocumentText, store: EntityStore) -> None:
        """Parse the row `input_str` as a link to the sprint ID it contains.

        Raises:
            ParseError - no sprint ID
        """
        match = _SPRINT_LINK_ID.search(input_str.get_text())
        if match is None:
            raise ParseError(input_str, "a sprint ID such as SPRINT-FOO-0001")
        super().__init__(input_str, SprintId(match[0]), store)

    def normalize(self) -> None:
        """Render the canonical row with the sprint's current title and state.

        Raises:
            ParseError - the sprint card is missing
        """
        title = self.get_target().document.title
        state = self.store.sprint_state(self.label).normalized
        relative_path = relative_link_path(self.label, self.container_relative_path)
        link = render_link(self.label, relative_path)
        self.normalized = f"- {link} {title} [{state}]"
