# Repository settings

`defaultBranch` names the branch used for shared tracking.

`taskWorkflow` defines the task statuses:

- `values` lists the statuses in display order. Sprint cards show one `### <status>` group per value, in this order.
- `default` is the status of a task without one. Without `default`, it is the first value.
- `transitions` maps each status to the statuses a task may move to from it. Without `transitions`, every change is allowed. For example, `"transitions": {"TODO": ["IN_PROGRESS"], "IN_PROGRESS": ["TODO", "DONE"], "DONE": ["IN_PROGRESS"]}` refuses moving a task from `TODO` straight to `DONE`.

`configVersion` numbers the configuration, and `migrations` keeps one step for each version change. To add a status, add it to `values` and keep `configVersion`: the commit adds its group to every open and running sprint and project order. To rename or drop task statuses, edit `values`, raise `configVersion` by one, and add a step:

```json
{"fromVersion": 1, "toVersion": 2, "taskWorkflow": {"TODO": "BACKLOG", "-": "DONE"}}
```

A step lists only the renamed statuses. A status that is neither in the new `values` nor renamed is dropped, and its tasks move to the status `"-"` names, or to the new `default` without it. A new status that no rename names is added. The commit then rewrites every task, open and running sprint, and project order that uses the old statuses. Commit a task status change on its own, without other card edits. Completed sprints keep theirs.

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
