"""The task workflow that statuses and sprint groups follow."""

from __future__ import annotations

from .base.entities_base import EntityStore
from .field_definition import FieldDefinition


def task_workflow(store: EntityStore) -> FieldDefinition:
    """Return the task workflow of the tracker `store` reads: its configured `taskWorkflow`.

    Raises:
        ValueError - a missing or broken configuration file
        OSError - a file cannot be read
    """
    return store.configuration.task_workflow


def default_status(workflow: FieldDefinition) -> str:
    """Return the status of a task without one: the `workflow` default, or its first value without a default."""
    return workflow.default if isinstance(workflow.default, str) else workflow.values[0]
