# Fusitask Git store

The Python package requires Python 3.10 or newer. From this directory, use a virtual environment with a current version of pip to install the package.

```sh
python -m pip install .
```

Import the package from another folder: in this one, `import fusitask` finds the script `fusitask.py`.

Use `fusitask.configuration.load_configuration(tracking_root)` to read the five files under `CONFIG/`. It returns the typed settings, field schemas, and grants, and raises at the file and line of the first problem. `Configuration.task_workflow` is the task status definition, the required repository `taskWorkflow`. `load_sprint_order(tracking_root, code, values)` reads a project's `config.md` sprint group order. `ObjectStorage` loads both on first use as `configuration` and `project_sprint_order(code)`.

Use `fusitask.validate.validate_cards(tracking_root)` to check the live working tree. It reads every card with `fusitask.model.object_storage.ObjectStorage` and returns the number of cards read and one message per problem. With `paths`, a list of tracker-relative card paths, it reads only those cards and the sprint lists of each listed sprint's project, and skips the project epic trees. Outside a Git repository it reads no card and returns Git's message. It reports a broken configuration file, a broken project `config.md`, a card that fails to parse, a card whose path differs only in case from another card's, a `FIELD_ID` that differs from the filename, a link or assignee that names a missing card, a link whose path does not lead to the card of its ID, a sprint whose `FIELD_STATE` differs from the project list that names it, a comment ID used in more than one task, an epic listed twice in a project, an epic listed as a child by two parents, a cycle in the epic tree, and a project epic row that is not nested under the epic's listed parent, or not at the top level when the project lists no parent.

Use `fusitask.card_changes.sync_card_changes(tracking_root)` to apply changed cards, including assignment changes. It compares each changed card with its committed version and writes it with the cards its changes update. When `CONFIG/repository.md` raises `configVersion` above `HEAD`'s, it first migrates the cards that use old task statuses through `fusitask.migration`.

### Git hooks

Each tracker repository commits a copy of this directory without `starter/`, at `git-store/`, as [`ship_product.py`](../ship_product.py) writes it. Install the `pre-commit` and `prepare-commit-msg` hooks from that copy, at the Git root, with the tracker's path relative to that root. Use `py -3` instead of `python3` on Windows.

```sh
python3 git-store/install-hooks.py --tracking-root tracking
```

The installer checks that the path is inside this worktree, belongs to this repository rather than a submodule, and has a supported `CONFIG/repository.md`. It writes the hooks to `hooks/fusitask` in the Git directory, records the Python that ran it and this package's path, and sets `core.hooksPath` and `fusitask.trackingRoot` in the repository's local config. Hooks you already had keep running first: the installer records their directory in `fusitask.previousHooksPath`. When the option is omitted, it reuses `fusitask.trackingRoot`, or `.` on a fresh install. Running it again is safe. With `--publish`, it also sets the local alias `git publish`, which runs this package's `fusitask.py --publish`: it runs `git fetch origin` and, when `origin` has new commits, renumbers your new cards whose number is taken and runs `git rebase --autostash`. For each rebased commit, the rebase runs `fusitask.py --recommit`, which commits it again through the hooks. Then it runs `git add -A`, commits with the message `update from <user.name> at <UTC time>` when anything changed, and runs `git push origin HEAD`. Without the `origin` remote, it only commits. When it stops, run it again after fixing the files it names: it continues its own rebase. It refuses unmerged files and a detached `HEAD` from a merge or rebase you started. The `pre-commit` hook replaces the `git publish` command of an earlier version with this one. Leave `--publish` out where the repository holds files that should keep their ordinary staging, such as an embedded tracker. To enable the hooks without installing, point `core.hooksPath` at the [`hooks/`](hooks) directory and set `fusitask.trackingRoot`. Those hooks run with the `python3` on `PATH`.

On each commit, `pre-commit` rejects unmerged paths, symlinks, and submodules in the tracker data directories (`CONFIG`, `all_tasks`, `all_epics`, `all_sprints`, `all_users`, `projects`, and `archive`). When `HEAD` holds the tracker at an older `CONFIG/code-version` than `fusitask.code_migration.CODE_VERSION`, it only runs `migrate_code_version`, which refuses other tracker changes, and stages the result. Otherwise it places drafts with `place_all_drafts`: each file in `all_epics/`, `all_tasks/`, or `all_sprints/` that `HEAD` lacks, staged or untracked, gets the next free number and its canonical filename. A new profile in `all_users/` gets a capitalized filename, so `ana_silva.md` becomes `Ana_Silva.md`, and the commit stops if another profile already has that name in any case. Where the file system ignores case, as on Windows and macOS, `git commit -- <path>` refuses a staged draft whose name changes only in case, because Git would keep the old name staged; `git commit` and `git commit -a` place it. It then applies the changed cards with `sync_card_changes`, printing `fusitask: applied <ID>` for each and `fusitask: updated <ID>` for each other card it rewrote, checks the cards that differ from `HEAD` with `validate_cards`, or every card when there is no `HEAD` or a file in `CONFIG/` or a project's `config.md` changed, and stages those directories. Other paths keep their staging. An error stops the commit and reports the file and line, and the cards already written stay in the working tree. Git decides whether a commit is empty before the hook runs, so stage your edits or use `git commit -a`. The hook stages the cards it rewrote. `prepare-commit-msg` writes `<user>-<date>` when you give no message.

### Change the file format

A change that makes committed cards unreadable needs a migration step in the same release. Add `fusitask/code_migration/migration<from>_<to>.py` with a `migrate(tracking_root)` function that edits the files as text, without `fusitask.model`, and append it to `MIGRATIONS`. Raise the starter's `CONFIG/code-version` to match. Never edit a released step.

### Create a project

Run `python3 git-store/create-project.py FOO` inside the checkout that owns the tracker. It writes `projects/FOO/readme.md`, the three sprint lists, and an empty backlog sprint `SPRINT-FOO-0001`, and prints the project directory. It finds the tracker through `fusitask.trackingRoot`, or takes `--tracking-root` relative to the Git root. It refuses an existing project and leaves nothing behind when a write fails.

### Preview changes and place drafts

Run `python3 git-store/fusitask.py --compare` inside the checkout that owns the tracker to apply changed cards to the working tree without committing, as the `pre-commit` hook would. Review the diff afterward. Run `python3 git-store/fusitask.py --place-files` to place drafts the same way without committing. Run `python3 git-store/fusitask.py --check` to check every card, such as after pulling commits made without the hooks; it prints each problem and the totals and exits with status 1 on a problem. Like `create-project.py`, it finds the tracker through `fusitask.trackingRoot`, or takes `--tracking-root` relative to the Git root. Both refuse a path outside the worktree or inside a submodule, as the installer does.

## Optional tracker skill

Copy the [`task-tracker` folder](skills/task-tracker/) into `.agents/skills/` for Codex or `.claude/skills/` for Claude Code at the Git root that owns the tracker. Try “Create a task in FOO and add it to the active checkout sprint” or “Mark TASK-FOO-0002 done and show the diff.”
