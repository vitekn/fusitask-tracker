# Fusitask file format

Use this guide to author a tracker or read one from a Python tool or browser. Each project, epic, task, sprint, and user profile lives in one Markdown file, called a card. A relationship is a link stored on both cards it connects. To create a card, copy its template from `templates/` to its canonical path and fill in its title and ID.

## Tracking root and canonical paths

The tracking root contains `CONFIG/`, `all_tasks/`, `all_epics/`, `all_sprints/`, `all_users/`, `projects/`, and `archive/`. `templates/`, `docs/`, and `.gitkeep` files are outside entity discovery. Read live cards from the canonical locations below. Archive copies and catalog entries do not join the live inventory.

| Card | Example ID | Path from the tracking root |
| --- | --- | --- |
| Project | `PROJECT-FOO` | `projects/FOO/readme.md` |
| Project sprint lists | | `projects/FOO/sprints/active.md`, `backlog.md`, and `completed.md` |
| Epic | `EPIC-FOO-0001` | `all_epics/EPIC-FOO-0001.md` |
| Task | `TASK-FOO-0001` | `all_tasks/TASK-FOO-0001.md` |
| Sprint | `SPRINT-FOO-0001` | `all_sprints/SPRINT-FOO-0001.md` |
| User profile | `Ana_Silva` | `all_users/Ana_Silva.md` |

Project codes match `[A-Z][A-Z0-9]*`. Task and sprint numbers start at 1, and epic numbers also allow 0. Allocate numbers separately for each project and card kind, after the highest live, archived, or pending number. Pad numbers to at least four digits, adding only the zeros needed to reach four digits. Tasks numbered 10000 and above also live directly in `all_tasks/`. Before its first commit, a card in `all_epics/`, `all_tasks/`, or `all_sprints/` is a draft: the commit hook assigns its number and filename. Its ID row can use the placeholder number `0000`, such as `| FIELD_ID | TASK-FOO-0000 |`. Published IDs stay fixed: in a committed card, an emptied ID row or the placeholder `0000` gets the committed ID back, and an ID row naming another card stops the commit. From its first commit, a card keeps its path, so deleting, moving, or renaming a committed card is an error.

A user profile's ID is its filename stem, such as `Ana_Silva` or `Ana_Silva_platform`. Use Unicode letters and numbers, underscores, and hyphens. Before a profile's first commit, the hook capitalizes each hyphenated part of the first and last name in its filename and in a `FIELD_ID` row that holds the old name. It keeps the other letters and the suffix, so `ana_silva.md` becomes `Ana_Silva.md`. If another profile already has that name in any case, the commit stops and names both files.

Use exact case for IDs, directory names, and filenames. Compare the resolved destination against the stored path even on a case-insensitive filesystem. For example, `all_tasks/task-foo-0001.md` does not identify `all_tasks/TASK-FOO-0001.md`. Reject case-folding collisions and symlinks in canonical data.

### Sprints and sprint lists

Each sprint card lives in `all_sprints/`. The project's three sprint lists record its state: `active.md` for `RUNNING`, `backlog.md` for `OPEN`, and `completed.md` for `CLOSED`. A list has a title and one link per sprint. A commit that adds a sprint no list names appends it to the list for its state.

```markdown
# Active
- [SPRINT-FOO-0001](../../../all_sprints/SPRINT-FOO-0001.md) Checkout pilot [RUNNING]
```

To change a sprint's state, move its row to another list in the same edit. A sprint in two lists is an error, and removing a row without adding it elsewhere leaves the state as written. The commit is refused at the `FIELD_STATE` row when a sprint's state differs from the list that names it, so editing `FIELD_STATE` alone does not change the state. Moving a sprint to `active.md` sets `FIELD_STATE` to `RUNNING`. It supplies the current UTC time when the start is missing, and a `P14D` duration when the end and duration are both empty. Moving it to `completed.md` closes it: `FIELD_CLOSED_AT` records the closure time, and the end and duration are recomputed from the start. Moving it back to `active.md` reopens it. The members' task backlinks move to the matching state. A completed sprint's membership cannot change until it is reopened.

Every sprint card has `FIELD_START_TIME`, `FIELD_DURATION`, `FIELD_END_TIME`, and `FIELD_CLOSED_AT` rows, in that order. Write UTC times as `YYYY-MM-DDTHH:MM:SSZ`. A duration uses positive whole days, hours, minutes, or seconds, such as `P14D`, `PT36H`, or `P1DT6H`. Any two of the start, duration, and end determine the third, and three values must agree. An active sprint needs a schedule. A backlog sprint may leave all three empty. A completed sprint can record equal start and end times with `PT0S`. Leave `FIELD_CLOSED_AT` empty until the sprint closes. Git history supplies a closed sprint's snapshot: the parent of the commit that closed it.

In an edited or new schedule row, you can write a date or a period the way you would say it, and writing the card replaces it with the canonical value. All rows of one run resolve against the same UTC instant.

| Row | Accepted forms | Example on Monday 2026-11-23 |
| --- | --- | --- |
| `FIELD_START_TIME`, `FIELD_END_TIME` | `today`, `tomorrow`, `yesterday`, `now`, `in 2 weeks`, `3 days ago`, `friday`, `next monday`, `25`, `05.12`, `05.12.2026`, `2026-12-05`, any of them followed by a UTC time such as `14:30` | `in a week` → `2026-11-30T09:00:00Z` |
| `FIELD_DURATION` | `2 weeks`, `a week`, `36h`, `1w 3d`, `1 week and 3 days`. Months and years count the days from the start. | `2 weeks` → `P14D` |

The units are minutes (`min`), hours (`h`), days (`d`), weeks (`w`), months (`mo`), and years (`y`), in full or abbreviated. Write `min` or `mo` rather than `m`, which could mean either. A date without a time is written at `09:00:00Z`. `DD.MM` puts the day first. A period alone is not a date: write `in 2 weeks` in a date row, or `2 weeks` in `FIELD_DURATION`. A form that is not understood is reported at its row with the forms it expects.

Older revisions kept sprint files in `projects/<CODE>/sprints/active/`, `backlog/`, and `completed/` folders. Read those paths only to view history.

### Path mapping for Git

Canonical paths and paths stored in historical records are relative to the tracking root. Links are relative to the file that contains them. The Git host maps a canonical path to a Git tree path only at the boundary.

| Setup | Owning repository | Git tree path for the example task |
| --- | --- | --- |
| Dedicated tracker repository | The tracker repository | `tracking/all_tasks/TASK-FOO-0001.md` |
| Submodule | The submodule repository | `tracking/all_tasks/TASK-FOO-0001.md` |
| Embedded under `task-tracking/` | The host repository | `task-tracking/all_tasks/TASK-FOO-0001.md` |

The installed client passes the tracking root from repository-local `fusitask.trackingRoot` to the reader. Use the configured folder, such as `tracking/` or `task-tracking/`, as the Git tree prefix. Keep that prefix fixed for published history. To read a historical file, run `git show <revision>:<tree-path>` in the owning repository. A submodule uses its own commit ID.

## Document structure

Start with a level-one title followed by `## Fields`. The table lists each card's reserved sections in canonical order and the fields it writes, in order. Writing a card puts every reserved section in place, including empty ones, at its canonical heading level.

| Card | Fields in written order | Reserved sections |
| --- | --- | --- |
| Project | `FIELD_ID`, `FIELD_SHORTNAME`, `FIELD_ASSIGNEE` | `## Fields`, `## Description`, `## Epics`, `## Tasks` |
| Epic | `FIELD_ID`, `FIELD_ASSIGNEE` | `## Fields`, `## Description`, `## Linked epics`, `## Tasks`, final `## Comments` |
| Task | `FIELD_ID`, `FIELD_ASSIGNEE`, `FIELD_STATUS` | `## Fields`, `## Description`, `## Epics`, `## Depends on`, `## Sprints` with `### Active`, `### Completed`, and `### Backlog`, final `## Comments` |
| Sprint | `FIELD_ID`, `FIELD_STATE`, `FIELD_START_TIME`, `FIELD_DURATION`, `FIELD_END_TIME`, `FIELD_CLOSED_AT` | `## Fields`, `## Description`, `## Tasks` with one `### <status>` per task status |
| User profile | `FIELD_ID` | `## Fields`, `## Epics`, `## Tasks` |

A reserved heading is recognized by its name at any level, and repeated reserved headings merge into one section. Other headings, such as `## Implementation`, move with their text to the end of `## Description` as level-three headings. A user profile has no `## Description`, so its other headings move into the text before `## Fields`. Headings in code fences are text. Every heading below `## Comments` belongs to the comments. A project sprint list has only its title and sprint links.

Start a user profile with the person's full name as its title. Its `## Epics` and `## Tasks` lists show the epics and tasks assigned to that person and follow changes to their `FIELD_ASSIGNEE`.

### Fields and prose

Write the fields as a table directly under `## Fields`. It starts with the lines `| Name | Value |` and `| --- | --- |`, then has one row per field, such as `| FIELD_STATUS | TODO |`. Leave a blank line before and after the table. The reader accepts any cell padding and delimiter width, and it checks every nonblank line up to the next heading. Field names match `FIELD_[A-Z][A-Z0-9_]*`. A value is one line, without surrounding spaces. Write a `|` inside a value as `\|`. An optional field that is absent or has an empty cell counts as absent. Duplicate fields and malformed rows are errors. Rows a card does not model are kept after its own fields.

Every card has `FIELD_ID`, matching its filename. Projects also need `FIELD_SHORTNAME`, which holds the project code, and `FIELD_ASSIGNEE`. Epics and tasks need `FIELD_ASSIGNEE`, and tasks need `FIELD_STATUS`. Sprints need `FIELD_STATE` and the schedule rows. When a task's ID, status, or assignee row is missing or empty, writing the task fills it from the path, the creation status `TODO`, or an empty assignee. An empty ID on any other card also comes from its path. A user profile's `FIELD_ID` is its filename stem.

Write `| FIELD_ASSIGNEE | |` for unassigned work, or the exact filename stem of a profile in `all_users/`, such as `| FIELD_ASSIGNEE | Ana_Silva |`. The task statuses are the `taskWorkflow` values in `CONFIG/repository.md`: `TODO`, `IN_PROGRESS`, and `DONE` in the starter. Use `CONFIG/*-fields.md` to add custom fields for tasks, epics, and projects.

Write authored text under `## Description`. Writing a card keeps prose and the text of each comment record as written, orders comment records by creation time, and puts field and relationship rows in canonical form. Create files as UTF-8 with LF. Keep the LF or CRLF line endings of an existing file.

### Relationship links

Write one top-level list item per target, with one inline Markdown link labeled with the target ID. Blank lines are allowed. Nested lists, except in a project's [epic list](#epic-trees), additional links in an item, and duplicate targets are errors. Links in prose are navigation. Before a commit, you can write a bare ID instead of the link, such as `- TASK-FOO-0002` or `- [TASK-FOO-0002]`. Writing the card replaces it with the canonical row.

| Section | Target | Canonical row |
| --- | --- | --- |
| Task `## Epics` | Epic | `- [EPIC-FOO-0001](../all_epics/EPIC-FOO-0001.md)` |
| Task `## Depends on` | Task | `- blocks [TASK-FOO-0002](TASK-FOO-0002.md) Enable checkout` |
| Task `## Sprints` | Sprint | `- [SPRINT-FOO-0001](../all_sprints/SPRINT-FOO-0001.md) Checkout pilot [RUNNING]` under the sprint's state |
| Epic `## Linked epics` | Epic | `- [EPIC-FOO-0002](EPIC-FOO-0002.md)` for a child, `- has parent [EPIC-FOO-0001](EPIC-FOO-0001.md) Checkout` for the parent |
| Epic `## Tasks` | Task | `- [TASK-FOO-0001](../all_tasks/TASK-FOO-0001.md) Validate the shipping address` |
| Sprint `## Tasks` | Task | `- [TASK-FOO-0002](../all_tasks/TASK-FOO-0002.md) Enable checkout Assignee:[]` under the task's status |
| User profile `## Epics` and `## Tasks` | Epic or task | The task `## Epics` and epic `## Tasks` forms |
| Project sprint list | Sprint | The task `## Sprints` form |
| Project `## Epics` | Epic | `- [EPIC-FOO-0001](../../all_epics/EPIC-FOO-0001.md) Checkout`, [nested](#epic-trees) under its parent. A commit that adds an epic adds its row |
| Project `## Tasks` | Task | Navigation kept as written. A commit that adds a task appends its link |

A task link includes the task's title after the link, and a sprint link adds its state in brackets. The ID and path identify the target, so a title change leaves the link valid. Normalizing a card whose title changed rewrites the rows that show that title in its linked cards: a task's rows in its epics, reciprocal task links, sprints, and assignee profile; a sprint's backlinks and its sprint list row; and an epic's named rows in linked epics and its row in its own project. Use a relative destination with `/` separators. Resolve it from the containing file, keeping `..` resolution inside the tracking root, and check the resulting stored path, target type, and ID. For filenames with spaces, use `%20` or surround the destination with angle brackets. Encode a literal `#` as `%23` and a literal `%` as `%25`. A live destination is a file path without a URL scheme, query, or fragment. [CommonMark link syntax](https://spec.commonmark.org/0.31.2/#links)

Each relationship is stored on both cards. Epic membership is in the epic's `## Tasks` and the task's `## Epics`. Sprint membership is in the sprint's `## Tasks` and the task's `## Sprints`. The epic hierarchy is in both epics' `## Linked epics`, and task-to-task links are in both tasks' `## Depends on`. When one end changes, commit processing adds or removes the row at the other end. Sprint membership changes from either end. A backlink added under the task's `### Active` adds the task's row to the running sprint, in the group for its status. A backlog sprint needs the row in its own card, under the status heading and at the position you choose, so a backlink added only under `### Backlog` is an error. A completed sprint's membership cannot change. Removing a backlink removes the row. When a task joins an active sprint, from either card or because its sprint moved to `active.md`, it leaves every backlog sprint, and the other backlog rows keep their order. Editing both ends the same way is accepted, and a disagreeing edit at the other end is an error. Without the commit hooks, edit both ends yourself.

### Task-to-task links

A task's `## Depends on` holds all four task relationship types. Each row starts with a role that describes the relationship from this task to its target. The reader also accepts the listed words anywhere before the link. A row that is not edited keeps its spelling.

| Role written on the line | Also accepted | Meaning from this task | Reciprocal role on the target |
| --- | --- | --- | --- |
| `is blocked by` | `prerequisite`, `blocked` | Is blocked by the target | `blocks` |
| `blocks` | | Blocks the target | `is blocked by` |
| `duplicates` | `duplicate` | Duplicates the target | `is duplicated by` |
| `is duplicated by` | `duplicated` | Is duplicated by the target | `duplicates` |
| `clones` | `clone` | Was cloned from the target | `is cloned by` |
| `is cloned by` | `cloned` | Is cloned by the target | `clones` |
| `relates to` | `related`, `relates` | Relates to the target | `relates to` |

Only `is blocked by` and `blocks` can point to the same task. Task links can cross project boundaries, and prerequisites can form cycles. They leave task status and scheduling as written.

### Sprint task lists and assignees

A sprint's `## Tasks` has one `### <status>` group per task status, including empty groups. An active sprint orders them by its project's `taskStatusOrder`, or the `taskWorkflow` order without one. A backlog sprint keeps the order you wrote and appends missing statuses in workflow order. A completed sprint keeps its groups as written at closure, including retired statuses, and gains no new groups. Each task appears once. Each row ends with an assignee marker: `Assignee:[Ana_Silva]` names a profile, and `Assignee:[]` means unassigned. A row without a marker takes the task's current assignee.

```markdown
## Tasks
### TODO
- [TASK-FOO-0002](../all_tasks/TASK-FOO-0002.md) Enable checkout Assignee:[]
### IN_PROGRESS
### DONE
- [TASK-FOO-0001](../all_tasks/TASK-FOO-0001.md) Validate the shipping address Assignee:[Ana_Silva]
```

In an active or backlog sprint, adding a row under a group adds the task to the sprint and sets its status from the group. Removing a row removes the task from the sprint unless another group still lists it. Changing a marker reassigns the task: its `FIELD_ASSIGNEE`, its markers in other sprints, and the profiles of the old and new assignees follow. When a task's status changes, its row moves to the matching group in every active sprint, and rows already in the right group keep their place. Backlog and completed sprints keep their rows where they are.

### Epic trees

A parent epic lists each direct child as a bare link under `## Linked epics`. The child records the reciprocal `has parent` row with the parent's title. An epic has at most one parent, and the tree has no cycle: a row that gives an epic a second parent, or makes an epic its own ancestor, is an error at that row. To move a child, remove it from the old parent and add it to the new one in the same change. Other rows use the task roles, such as `blocks`. For example, in `all_epics/EPIC-FOO-0001.md` and `all_epics/EPIC-FOO-0002.md`:

```markdown
## Linked epics
- [EPIC-FOO-0002](EPIC-FOO-0002.md)
```

```markdown
## Linked epics
- has parent [EPIC-FOO-0001](EPIC-FOO-0001.md) Checkout
```

An epic can have at most one parent. Self-links and cycles are errors. Each child stays in its own canonical file under `all_epics/`, may belong to another project, and keeps its own project code.

A project's `## Epics` shows the tree as a nested list, with each child's row indented under its parent's, two spaces per level:

```markdown
## Epics
- [EPIC-FOO-0001](../../all_epics/EPIC-FOO-0001.md) Checkout
  - [EPIC-FOO-0002](../../all_epics/EPIC-FOO-0002.md) Payments
```

A list item whose first line names an epic is that epic's row. Rows in code blocks and HTML comments are ignored, and other HTML is read as text. Writing the project card completes the row with the link and the epic's current title in place of any other text on that line, and keeps its indentation and bullet. Put notes on their own lines with a blank line before them: a note directly below a row belongs to that row. Indent a note between rows to the level of the rows around them, or put it after the nested rows: an unindented note ends the list, so the rows below it are no longer nested. A row must be indented where Markdown nests it, at the text of the row above it: two spaces under a `- ` row. The same epic listed twice, a row for a missing epic, and a row indented otherwise are errors. The commit keeps the tree in step with `## Linked epics`. An epic that gains, changes, or loses its parent moves to the end of the new parent's rows, or to the end of the section at the top level, and takes everything nested under it along. A parent that the project does not list counts as none, and other rows and notes keep their order.

You can also change the hierarchy by moving rows. Nesting an epic's row under another row makes that epic the parent, and moving it to the top level removes the parent; the commit writes `## Linked epics` on both cards. An epic whose parent's row you delete keeps its parent when its own row is at the top level, and deleting an epic's row does not change its parent. Only rows of the project's own epics set a parent. A row of another project's epic can be a parent, but its own place means nothing. A moved row is an error when the epic's card names a different parent, when the epic and its new parent already have another link, such as `blocks`, or when the move makes the epic its own ancestor, also through another project's epics. A commit also refuses a row of the project's own epic that is not where the epic cards place it, such as one left by a merge. It belongs under its parent when the project lists the parent, otherwise at the top level.

Renaming an epic updates its row in its own project. Another project that lists the epic shows the new title the next time its card is written.

### Archive links

Archive requests copy a card to the same relative path under `archive/`. For an epic, that is `archive/all_epics/EPIC-FOO-0001.md`. Accepted archive entries are headings with the entity ID, in the catalog for that card kind. Their `FIELD_REVISION` and `FIELD_PATH` identify the final accepted file. The catalog fragment uses the lowercased ID, with URL escapes where needed, such as `#task-foo-0002`. With archive support, closed sprint lists, curated project links, and duplicate, clone, and related task links can point to catalog entries. Active prerequisites and membership lists point to live cards.

### Comments

A task or epic comment begins at a top-level `### COMMENT-<UUID>` within `## Comments`. Follow it with the author line between blank lines, such as `_**Ana Silva** / 2026-11-19T09:00:00Z_`, then the Markdown body. The line shows the account ID with its underscores as spaces, so `Ana Silva` is `Ana_Silva`, and the creation time. Use a UUID and a UTC RFC 3339 creation timestamp ending in `Z`. A commit gives each record that the card has not committed a new random UUID, so a record copied from another card gets its own. A commit refuses a committed record that is removed or whose UUID changed: a committed comment cannot be deleted. Body headings use level four or deeper. The author and creation time stay fixed. Writing a task or epic keeps the text of each comment record exactly as written and orders the records by creation time, oldest first. Records with the same time keep their written order. Reordered records are separated by one blank line. On publication, the server authenticates the author of comment changes.

A draft comment is a `### COMMENT` heading followed by the body. Writing the card completes it: the heading gets a random UUID, and the author line goes before the body, with the account ID from the `fusitask.account` Git setting and the current UTC time. Without `fusitask.account`, the draft heading is an error.

The templates put the line `<!-- ### COMMENT -->` first under `## Comments`. Markdown viewers hide it, and the reader ignores it. To start a comment, copy it into the section and remove `<!-- ` and ` -->`. Once filled, the draft moves after the older records.

## Configuration

Each of the five `CONFIG/` documents has one designated top-level `json` fenced block under the named heading. Text outside the block is documentation. Report missing or duplicate designated headings or blocks, invalid JSON, duplicate keys, unknown keys, and unsupported versions.

| File | Heading | Starter JSON payload |
| --- | --- | --- |
| `repository.md` | `## Settings` | `{"formatVersion": 1, "defaultBranch": "main", "taskWorkflow": {"values": ["TODO", "IN_PROGRESS", "DONE"], "default": "TODO"}, "configVersion": 1, "migrations": []}` |
| `task-fields.md`, `epic-fields.md`, and `project-fields.md` | `## Schema` | `{"version": 1, "fields": {}}` |
| `permissions.md` | `## Grants` | `{"version": 1, "grants": []}` |

Write a configuration file like this:

````markdown
# Repository settings

## Settings

```json
{
  "formatVersion": 1,
  "defaultBranch": "main",
  "taskWorkflow": {
    "values": ["TODO", "IN_PROGRESS", "DONE"],
    "default": "TODO"
  },
  "configVersion": 1,
  "migrations": []
}
```
````

`defaultBranch` is the shared branch name. The required `taskWorkflow` defines the task statuses. `values` lists them in display and sprint group order. The optional `default` is the status of a task without one; without it, the first value. The optional `transitions` maps each status to the statuses a task may move to from it; without it, every change is allowed. The starter's workflow is `TODO`, `IN_PROGRESS`, and `DONE`, with `TODO` as the default. `CONFIG/task-fields.md` cannot define `FIELD_STATUS`.

`configVersion` is a positive integer that numbers the configuration, and `migrations` keeps one step per version change, each from a `fromVersion` to the next `toVersion`, ending at `configVersion`. To add a task status, add it to `values` and keep `configVersion`: the hook and `fusitask.py --compare` add its group to every open and running sprint and append it to each project `taskStatusOrder`, in the same commit. Renaming or dropping a status without raising `configVersion` is reported at the `## Settings` block. To rename or drop task statuses, edit `values`, raise `configVersion` by one, and add a step such as `{"fromVersion": 1, "toVersion": 2, "taskWorkflow": {"TODO": "BACKLOG", "-": "DONE"}}`. A step lists only the renamed statuses. A status that is neither in the new `values` nor renamed is dropped, and its tasks move to the status `"-"` names, or to the new `default` without it. Commit a task workflow change on its own: the hook reports another changed tracker file outside `CONFIG` at the `## Settings` block. When the commit raises `configVersion` above the committed one, the hook and `fusitask.py --compare` rewrite every task, open and running sprint group, and project `taskStatusOrder` that uses an old status, in the same commit. Completed sprints keep their groups. A renamed group keeps its place; a dropped group's rows move after the rows of its new group.

Each custom field requires a `type` and a Boolean `required` flag. An optional `default` must have the declared type. Use JSON numbers for integers, JSON booleans for booleans, and strings for other values.

Task, epic, and project cards can hold only the custom fields their `CONFIG/*-fields.md` declares, beside their built-in fields; another field row is reported at its line. A value must have its field's type, and an empty value counts as absent. When a commit adds a card, it writes each declared `default` the card leaves out; committed cards keep their rows as written. A required field without a value is reported at `## Fields`, so a schema that adds a required field needs a value on every live card in the same commit. A changed `date` or `datetime` row accepts the date forms of [sprint schedule rows](#sprints-and-sprint-lists), such as `| FIELD_DUE | tomorrow |`, and is written as the resolved value. Sprint and user cards keep extra rows unchecked.

| Type | Text in the value cell |
| --- | --- |
| `string` | Single-line text, without surrounding spaces |
| `integer` | Decimal integer, optionally starting with `-`. Use no leading zeros except for zero. |
| `boolean` | `true` or `false` |
| `date` | Calendar date as `YYYY-MM-DD` |
| `datetime` | UTC RFC 3339 timestamp ending in `Z` |
| `enum` | An exact member of `values`, an ordered list of unique nonempty strings |

An enum can also declare a `transitions` object. Each key is a previous value and its array names allowed new values. A key can be a retired value for a migration, whereas targets must be in the current `values` array. With a map present, a changed value needs an explicit edge. Without a map, any valid new value is allowed. Creation has no previous value, and an unchanged value does not need an edge. Check value types and required fields from a single snapshot. Check transitions against the parent at commit time. Commit schema changes and their required entity updates together.

A grant contains `subject`, `scope`, and `actions`. Use a stable authenticated account ID as the subject. Scope is `repository` or `project:<CODE>`. Use only these action names:

| Applies to | Actions |
| --- | --- |
| Project | `project.create`, `project.edit`, `project.archive` |
| Epic | `epic.create`, `epic.edit`, `epic.membership`, `epic.archive` |
| Task | `task.create`, `task.edit`, `task.archive` |
| Sprint | `sprint.create`, `sprint.edit`, `sprint.membership`, `sprint.close`, `sprint.reopen`, `sprint.archive` |
| Comment | `comment.add`, `comment.edit-own`, `comment.delete-own` |
| Repository only | `config.edit`, `permissions.edit`, `repository.maintain` |

The file reader checks grant syntax. The publication validator evaluates grants against the authenticated pusher and the accepted policy. Lifecycle checks also need Git history to confirm a closure revision, an archive copy, or a normalized commit.

### Code version

`CONFIG/code-version` holds one whole number: the code version that wrote the tracker's files. This guide describes version 1. A tracker without the file is at version 0, which wrote each field as `{FIELD_NAME}:{VALUE}`. The number is separate from `configVersion`, which numbers the task workflow, and from `formatVersion`. Do not edit it by hand.

When the tools in `git-store/` are newer than the committed tracker, the next commit migrates it: each missing step runs in order, such as 0 to 1, then 1 to 2. That commit cannot include other changes in the tracker data directories, and the hook lists the files to restore or stash. Tools, guides, and templates can change in the same commit. `fusitask.py --compare` previews the migration. Migrate an open branch in its own commit before merging it with a migrated one. Tools older than the committed tracker refuse to run.

### Project sprint settings

An optional `projects/<CODE>/config.md` sets the group order of the project's active sprints in one `json` block under `## Sprint settings`. `taskStatusOrder` lists each `taskWorkflow` value exactly once; an unknown, repeated, or missing value is reported. A `migrations` step updates it; otherwise update it in the same commit when the workflow values change.

````markdown
# FOO sprint settings

## Sprint settings

```json
{"version": 1, "taskStatusOrder": ["IN_PROGRESS", "TODO", "DONE"]}
```
````

## Complete example

These cards use the starter configuration above. Project `FOO` has an epic, two tasks, a running sprint, and a user profile. The project's backlog and completed lists hold only their titles, `# Backlog` and `# Completed`.

### `projects/FOO/readme.md`

```markdown
# Storefront

## Fields

| Name | Value |
| --- | --- |
| FIELD_ID | PROJECT-FOO |
| FIELD_SHORTNAME | FOO |
| FIELD_ASSIGNEE | Ana_Silva |

## Description

Track improvements to checkout.
## Epics
- [EPIC-FOO-0001](../../all_epics/EPIC-FOO-0001.md) Checkout
## Tasks
- [TASK-FOO-0002](../../all_tasks/TASK-FOO-0002.md) Enable checkout
```

### `projects/FOO/sprints/active.md`

```markdown
# Active
- [SPRINT-FOO-0001](../../../all_sprints/SPRINT-FOO-0001.md) Checkout pilot [RUNNING]
```

### `all_epics/EPIC-FOO-0001.md`

```markdown
# Checkout

## Fields

| Name | Value |
| --- | --- |
| FIELD_ID | EPIC-FOO-0001 |
| FIELD_ASSIGNEE | Ana_Silva |

## Description

Prepare checkout for its first release.
## Linked epics
## Tasks
- [TASK-FOO-0001](../all_tasks/TASK-FOO-0001.md) Validate the shipping address
- [TASK-FOO-0002](../all_tasks/TASK-FOO-0002.md) Enable checkout
## Comments
<!-- ### COMMENT -->
```

### `all_tasks/TASK-FOO-0001.md`

```markdown
# Validate the shipping address

## Fields

| Name | Value |
| --- | --- |
| FIELD_ID | TASK-FOO-0001 |
| FIELD_ASSIGNEE | Ana_Silva |
| FIELD_STATUS | DONE |

## Description

Reject an incomplete address before checkout.
## Epics
- [EPIC-FOO-0001](../all_epics/EPIC-FOO-0001.md)
## Depends on
- blocks [TASK-FOO-0002](TASK-FOO-0002.md) Enable checkout
## Sprints
### Active
- [SPRINT-FOO-0001](../all_sprints/SPRINT-FOO-0001.md) Checkout pilot [RUNNING]
### Completed
### Backlog
## Comments
<!-- ### COMMENT -->
```

### `all_tasks/TASK-FOO-0002.md`

```markdown
# Enable checkout

## Fields

| Name | Value |
| --- | --- |
| FIELD_ID | TASK-FOO-0002 |
| FIELD_ASSIGNEE | |
| FIELD_STATUS | TODO |

## Description

Enable checkout for the pilot.
## Epics
- [EPIC-FOO-0001](../all_epics/EPIC-FOO-0001.md)
## Depends on
- is blocked by [TASK-FOO-0001](TASK-FOO-0001.md) Validate the shipping address
## Sprints
### Active
- [SPRINT-FOO-0001](../all_sprints/SPRINT-FOO-0001.md) Checkout pilot [RUNNING]
### Completed
### Backlog
## Comments
<!-- ### COMMENT -->

### COMMENT-4e7bdaca-28af-4a1a-b3a9-cc7dcc430370

_**vitek** / 2026-11-19T09:00:00Z_

Enable the pilot once address validation is ready.
```

### `all_sprints/SPRINT-FOO-0001.md`

```markdown
# Checkout pilot

## Fields

| Name | Value |
| --- | --- |
| FIELD_ID | SPRINT-FOO-0001 |
| FIELD_STATE | RUNNING |
| FIELD_START_TIME | 2026-11-23T09:00:00Z |
| FIELD_DURATION | P14D |
| FIELD_END_TIME | 2026-12-07T09:00:00Z |
| FIELD_CLOSED_AT | |

## Description

Release checkout to the pilot group.
## Tasks
### TODO
- [TASK-FOO-0002](../all_tasks/TASK-FOO-0002.md) Enable checkout Assignee:[]
### IN_PROGRESS
### DONE
- [TASK-FOO-0001](../all_tasks/TASK-FOO-0001.md) Validate the shipping address Assignee:[Ana_Silva]
```

### `all_users/Ana_Silva.md`

```markdown
# Ana Silva

## Fields

| Name | Value |
| --- | --- |
| FIELD_ID | Ana_Silva |

## Epics
- [EPIC-FOO-0001](../all_epics/EPIC-FOO-0001.md)
## Tasks
- [TASK-FOO-0001](../all_tasks/TASK-FOO-0001.md) Validate the shipping address
```
