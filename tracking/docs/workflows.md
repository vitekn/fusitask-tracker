# Workflows

Edit cards in a Markdown editor and commit with Git. The commit hooks apply each change to the cards it affects, check the cards that changed, and stage the result. A change to `CONFIG/` or a project's `config.md` checks every card. Install them once per clone: from the Git root, run `python3 git-store/install-hooks.py --tracking-root <folder>` with the tracker's folder, such as `tracking`. The [format guide](format.md) describes every card and link.

Paths below are relative to the tracking root. Prefix them with its folder, such as `tracking/` or `task-tracking/`, when you run Git from the Git root.

## Create a project

From the Git root, run the repository's `git-store/create-project.py` with the project code. It writes the project card, its three sprint lists, and an empty backlog sprint.

```sh
python3 git-store/create-project.py FOO
```

Create epics and tasks by copying `templates/epic.md` and `templates/task.md` to the next free number, such as `all_tasks/TASK-FOO-0002.md`, and filling in the placeholders. You can also save a draft under any name in `all_epics/`, `all_tasks/`, or `all_sprints/`, with the project in its ID row and the placeholder number `0000`, such as `| FIELD_ID | TASK-FOO-0000 |`. The commit gives each new card the next free number and its canonical filename, and reports `fusitask: placed <old> as <new>`. A new card numbered past the next free number is renumbered too, so link to a new card from other cards after its first commit.

## Find a task

Each task is one card at `all_tasks/<TASK-ID>.md`, such as `all_tasks/TASK-FOO-0001.md`. From the tracking root, search by ID or title words with Git:

```sh
git grep -n "TASK-FOO-0001" -- all_tasks all_epics all_sprints
git grep -il "shipping address" -- all_tasks
```

A task's `## Epics`, `## Depends on`, and `## Sprints` lists link to its related cards. Open the sprint lists in `projects/<CODE>/sprints/` to see which sprints are running.

## Update fields

Edit the value in the table under `## Fields`, such as `| FIELD_STATUS | IN_PROGRESS |`.

- **Status.** When you commit, the task's row moves to the matching `### <status>` group in each running sprint. Backlog and completed sprints keep their layout.
- **Assignee.** Write the profile's filename stem, such as `| FIELD_ASSIGNEE | Ana_Silva |`, or leave the cell empty to clear it. The commit updates the profile's `## Tasks` list and the task's `Assignee:[...]` marker in its sprints. You can also edit the marker in a running or backlog sprint row.
- **Sprint schedule.** Dates can be written as you would say them, such as `| FIELD_START_TIME | monday |` or `| FIELD_DURATION | 2 weeks |`. The commit writes the canonical value.

## Add a comment

Set your account ID once per clone:

```sh
git config fusitask.account ana
```

Add a draft anywhere in the task's or epic's `## Comments` section: a `### COMMENT` heading and the body. To start one, copy the `<!-- ### COMMENT -->` line under `## Comments` and remove `<!-- ` and ` -->`.

```markdown
### COMMENT
The address check needs the postcode first.
```

When you commit, the draft gets a new UUID, your account ID, and the current UTC time, and moves after the older comments:

```markdown
### COMMENT-4e7bdaca-28af-4a1a-b3a9-cc7dcc430370

_**ana** / 2026-11-23T09:00:00Z_

The address check needs the postcode first.
```

To write the whole record yourself, use any UUID, which the commit replaces with a new one, your account ID, and the current UTC time:

```sh
python3 -c "import uuid; print(uuid.uuid4())"
date -u +%Y-%m-%dT%H:%M:%SZ
```

Use level-four or deeper headings inside a comment. Edit only your own comments. A commit refuses removing a committed comment or changing its UUID.

## Give your agent a profile

An AI agent can have its own profile, so you can assign it tasks, and it can sign its own comments. Copy `templates/user.md` to `all_users/Claude_Code.md`, and replace `{{FULL_NAME}}` with `Claude Code` and `{{USER_ID}}` with `Claude_Code`. A profile ID needs two parts, so `Claude` alone is refused. Assign tasks to it like to a person, such as `| FIELD_ASSIGNEE | Claude_Code |`.

An agent that works in your clone signs its draft comments with your account. To sign as itself, it names its own account when it saves:

```sh
git -c fusitask.account=Claude_Code publish
```

That signs every draft in the commit, so save your own drafts first. It works with `commit` in place of `publish` too. An agent with its own clone sets its account once:

```sh
git config fusitask.account Claude_Code
```

Write the agent's account and command in the `AGENTS.md` or `CLAUDE.md` of the repository it works in:

```markdown
Your account in the task tracker is `Claude_Code`. Save your tracker edits with `git -c fusitask.account=Claude_Code publish`.
```

## Plan work in sprints and epics

Edit one end of a relationship. The commit writes the other end.

- **Add a task to a sprint.** In the sprint card, add `- TASK-FOO-0001` under the `### <status>` heading for the task's status, at the position you want. For a running sprint, you can instead add `- SPRINT-FOO-0001` under `### Active` in the task's `## Sprints`. A task that joins a running sprint leaves every backlog sprint.
- **Remove a task from a sprint.** Delete its row in the sprint card or its backlink in the task. A completed sprint's membership cannot change.
- **Start, close, or reopen a sprint.** Move its row between `projects/<CODE>/sprints/backlog.md`, `active.md`, and `completed.md`. Starting fills a missing start time and a `P14D` duration. Closing records the closure time. Commit the sprint's final tasks before closing it.
- **Add a task to an epic.** Add `- TASK-FOO-0001` under the epic's `## Tasks`, or `- EPIC-FOO-0001` under the task's `## Epics`.
- **Nest an epic.** Add `- EPIC-FOO-0002` under the parent's `## Linked epics`. An epic has one parent. To move it, remove it from the old parent and add it to the new one in the same commit. The commit moves the epic's row, with its children, in the project's `## Epics`. You can instead move the row there: indent it two spaces under its parent's row, with its own nested rows, or move it to the top level to leave it without a parent. The commit then updates both epics.

## Record dependencies

Add a row to one task's `## Depends on`, such as `- is blocked by TASK-FOO-0002`. The commit writes the link and adds `blocks` to the other task. The roles are `is blocked by`, `blocks`, `duplicates`, `is duplicated by`, `clones`, `is cloned by`, and `relates to`.

## Review and commit

Check your edits before committing:

```sh
git status
git diff
```

Stage the cards you edited, or use `git commit -a`, then commit. Git decides whether a commit is empty before the hook runs, so a commit with nothing staged fails even when the hook has staged cards. The hook prints `fusitask: applied <ID>` for each card it applied and `fusitask: updated <ID>` for each other card it rewrote, and stages them. After the commit, review the whole result with `git show --stat HEAD` and `git show HEAD`.

Where the hooks were installed with `--publish`, `git publish` commits and shares your work in one step. See [Share your work](#share-your-work).

When the hook finds a problem, it stops the commit and prints the file, the line, and what it expected there. Cards it already applied stay written. Fix the reported line and commit again.

## Share your work

Run `git publish` where the hooks were installed with `--publish`:

1. It fetches `origin` and moves your branch to the commits others published, keeping your edits. It puts your unpublished commits on top, and each one runs the hook again to fit the published cards. When someone published a card with the number of your new task, epic, or sprint, yours takes the next free number.
2. It commits every new and changed file in the repository, if any, as `update from <user.name> at <UTC time>`.
3. It pushes the branch, with any commits you made with `git commit`.

It prints `fusitask: renumbered <old ID> to <new ID>` for each of your cards that got another number, and changes that ID in every tracker file your unpublished commits changed. Commit messages keep the old number. For this, it commits your edits before it takes in the published commits. It does the same when you have both unpublished commits and new tracker files.

It does not fetch or push when `origin` is not set. When it cannot reach `origin`, it stops before committing: use `git commit` to save your work offline.

When it stops, fix the files it names and run `git publish` again. It continues where it stopped:

- **Your edits or an unpublished commit conflict with published ones.** Both versions are marked in the card. Edit the card to keep what you want, and remove the marker lines.
- **An unpublished commit no longer fits the published cards,** such as a task added to a sprint that someone completed. The hook's message names the card and line to fix. Your commit keeps its message.
- **One side deleted a file that the other changed.** Run `git add` to keep the file or `git rm` to delete it.
- **The push is rejected.** Someone published at the same moment. Run `git publish` again.

When it stopped at an unpublished commit, `git rebase --abort` takes you back to where you started, except that renumbered cards keep their new numbers and edits it already committed stay committed. `git publish` does not continue a merge or rebase that you started yourself: finish it with Git first.

Without `git publish`, use native Git. The examples use `main` as the shared branch.

```sh
git fetch origin
git rebase origin/main
git push origin HEAD:main
```

Resolve conflicts in tracker cards like any text conflict, keeping both sides' rows where both are meant. Git does not run the commit hook for commits replayed by a rebase, and others may commit without the hooks, so after a pull or rebase run `python3 git-store/fusitask.py --check` from the Git root. It checks every card and exits with status 1 on a problem, so a CI job can run it too. If the push is rejected because the shared branch moved, fetch, rebase, and push again.

## Make a report from the history

Git records who changed each card, what changed, and when, so a report needs no export. Ask an agent that works in your clone, for example:

- "What did we finish each week this month?"
- "Which tasks moved back from DONE?"
- "What did Ana work on last week?"

For a report you make often, write a script. This one counts the tasks finished each week:

```python
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
import re
import subprocess

log = subprocess.check_output(["git", "log", "--reverse", "-p", "--format=day %as", "--", "all_tasks"], encoding="utf-8")
finished = {}  # The Monday of the week each task was finished.
for line in log.splitlines():
    if line.startswith("day "):
        day = date.fromisoformat(line[4:])
    elif line.startswith("+++ "):
        task = Path(line).stem
    # Before version 0.1.0, the row was {FIELD_STATUS}:{DONE}.
    elif status := re.match(r"\+[|{] ?FIELD_STATUS\W+(\w+)", line):
        if status[1] == "DONE":
            finished.setdefault(task, day - timedelta(days=day.weekday()))
        else:
            finished.pop(task, None)
for week, count in sorted(Counter(finished.values()).items()):
    print(week, count)
```

Save it as `finished.py` in the tracking root and run `python3 finished.py` there. It prints the Monday of each week and the number of tasks finished in it:

```text
2026-11-02 2
2026-11-09 3
```

A task counts in the week it last became `DONE`. One that moved back stops counting until it is finished again. If your last status has another name, change `DONE` in the script.

The history holds only committed changes. A task that goes from `TODO` to `DONE` in one commit shows when it was finished, but not how long it took. To report on how long work takes, commit when you start a task, with its status set to `IN_PROGRESS`, and again when you finish it. Run reports in a full clone, because a shallow one lacks the older commits.
