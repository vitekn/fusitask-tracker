"""Create a project and its first backlog sprint."""

from contextlib import ExitStack
from pathlib import Path

from .configuration import load_configuration
from .model.entity_ids import ProjectId, SprintId, SprintListId, check_canonical_file_path
from .model.fields import field_row, field_table


def create_project(tracking_root: Path, short_name: str) -> Path:
    """Create the project `short_name` and its backlog sprint and return the project directory.

    The sprint has a status group for each configured `taskWorkflow` value.

    Raises:
        ValueError - a bad code or a missing or broken configuration
        FileExistsError - the project or its sprint exists
        OSError - a file cannot be read or written
    """
    project = ProjectId(f"PROJECT-{short_name.strip().upper()}")
    code = project.project_code
    sprint = SprintId(f"SPRINT-{code}-0001")
    root = tracking_root.resolve()
    project_dir = check_canonical_file_path(root / project.path)
    sprint_dir = check_canonical_file_path(root / sprint.path)
    lists_dir = root / SprintListId.from_project(project, "backlog").path
    groups = "".join(f"### {status}\n" for status in load_configuration(root).task_workflow.values)

    files = {
        project_dir / project.filename: (
            f"# {code}\n\n## Fields\n"
            + field_table([field_row("FIELD_ID", project.id), field_row("FIELD_SHORTNAME", code),
                           field_row("FIELD_ASSIGNEE", "")])
            + "## Description\n## Epics\n## Tasks\n"
        ),
        sprint_dir / sprint.filename: (
            "# Backlog\n\n## Fields\n"
            + field_table([field_row("FIELD_ID", sprint.id), field_row("FIELD_STATE", "OPEN"),
                           *(field_row(name, "") for name in ("FIELD_START_TIME", "FIELD_DURATION", "FIELD_END_TIME",
                                                              "FIELD_CLOSED_AT"))])
            + "## Description\n## Tasks\n" + groups
        ),
        lists_dir / "active.md": "# Active\n",
        lists_dir / "backlog.md": f"# Backlog\n- [{sprint.id}](../../../{sprint.path.as_posix()}/{sprint.filename}) Backlog [OPEN]\n",
        lists_dir / "completed.md": "# Completed\n",
    }

    with ExitStack() as rollback:
        project_dir.mkdir(parents=True)
        rollback.callback(project_dir.rmdir)
        lists_dir.mkdir()
        rollback.callback(lists_dir.rmdir)
        sprint_dir.mkdir(parents=True, exist_ok=True)
        for path, content in files.items():
            with path.open("x", encoding="utf-8", newline="\n") as output:
                rollback.callback(path.unlink)
                output.write(content)
        rollback.pop_all()
    return project_dir
