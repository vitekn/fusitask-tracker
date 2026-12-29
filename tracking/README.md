# Fusitask tracker

This folder holds the tracker: projects, epics, tasks, sprints, and user profiles in Markdown. It starts with empty archive catalogs, default configuration, and templates. The [format guide](docs/format.md) describes the file syntax and folder layout, and the [workflow guide](docs/workflows.md) shows day-to-day edits. The examples assume the commit hooks are installed, as the repository's README shows.

## Create the first project and its work

From the Git root, create the project with `git-store/create-project.py`. It writes `projects/FOO/readme.md`, the project's three sprint lists, and an empty backlog sprint, `all_sprints/SPRINT-FOO-0001.md`, listed in `backlog.md`. It finds the tracker through the installed hooks' `fusitask.trackingRoot`, or takes `--tracking-root`. This example uses project code `FOO`.

```sh
python3 git-store/create-project.py FOO
```

From the tracking root, copy the epic and task templates to their canonical paths, using the first epic and task numbers.

```sh
cp templates/epic.md all_epics/EPIC-FOO-0001.md
cp templates/task.md all_tasks/TASK-FOO-0001.md
```

Replace the placeholders in each copy. Keep each field in its table row, as in `| FIELD_ID | EPIC-FOO-0001 |`.

| File | `{{TITLE}}` | Other placeholders |
| --- | --- | --- |
| `all_epics/EPIC-FOO-0001.md` | Checkout | `{{EPIC_ID}}` is `EPIC-FOO-0001` |
| `all_tasks/TASK-FOO-0001.md` | Validate the shipping address | `{{TASK_ID}}` is `TASK-FOO-0001` |

The project's title is its code, and the sprint's title is `Backlog`. Rename either by editing its first line; the commit updates the rows that show the title. The task starts at `TODO`, and the sprint starts at `OPEN` with an empty schedule. If you change `taskWorkflow` in `CONFIG/repository.md`, use its creation default for the task and its values for the sprint's status headings. To add more sprints later, copy `templates/sprint.md` to the next number. The commit lists it in `backlog.md`.

To assign work, create a profile for each person: copy `templates/user.md` to `all_users/<Name_Surname>.md`, such as `all_users/Ana_Silva.md`, and replace `{{FULL_NAME}}` with `Ana Silva` and `{{USER_ID}}` with `Ana_Silva`. Add an optional suffix to tell people with the same name apart, such as `Ana_Silva_platform`.

Add each relationship at one end, by ID. The commit writes the full link and the other end.

In the epic, add the task under `## Tasks`. In the sprint, add the task under `### TODO`.

```markdown
- TASK-FOO-0001
```

The commit adds each new epic and task to its project's `## Epics` or `## Tasks`, such as `- [EPIC-FOO-0001](../../all_epics/EPIC-FOO-0001.md) Checkout`. Epic rows show the epic's current title and are [nested](docs/format.md#epic-trees) under their parent epic. Task rows and notes you write there stay as written.

From the Git root, stage the tracking folder, such as `git add -- tracking`, and commit. The hook adds the epic and the sprint to the task's lists and writes each row as a full link.

To start the sprint, move its row from `backlog.md` to `active.md` and commit. The hook sets `FIELD_STATE` to `RUNNING`, fills in the start time and a `P14D` duration, and moves the task's sprint link to `### Active`.

Open the links in your Markdown editor, or run `git show HEAD`. The project, epic, and sprint should lead to the same task, and the task's links should lead back to the epic and the sprint.
