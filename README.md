# Task tracker

This repository tracks work in Markdown with Git. Commit both folders:

- `tracking/` holds the tracker: configuration, templates, guides, and the projects, epics, tasks, sprints, and users you add.
- `git-store/` holds the Fusitask tools: the commit hooks, scripts, and AI skill. Every clone runs the hooks from its own copy, so everyone uses the same version.

The hooks need Git and Python 3.10 or newer. On Windows, use `py -3` instead of `python3` and run the commands in Git Bash.

## Set up the repository

From this folder, create the repository, install the commit hooks, and commit the first version.

```sh
git init -b main
python3 git-store/install-hooks.py --tracking-root tracking --publish
git add -A
git commit -m "Initialize tracker"
```

The shared branch is `main`. To use another branch, pass its name to `git init -b` and set `defaultBranch` in `tracking/CONFIG/repository.md` before committing. Publish the repository on your Git server, such as `git remote add origin <url>` and `git push -u origin main`.

Git does not copy hook settings with a clone. After cloning, run the same install command from the clone's root. Running it again is safe.

Each commit applies your edits to the cards they affect, checks the cards that changed, and stages the result. `--publish` also defines `git publish`, which takes in what others published to `origin`, commits every new and changed file in the repository, if any, as `update from <user.name> at <UTC time>`, and pushes the branch. Without that remote, it only commits. Type `git publish` to save and share your work; use `git commit` to choose the files or the message. When `git publish` stops, for example because your changes conflict with published ones, fix the files it names and run it again. It needs a connection to `origin`, while `git commit` also saves your work offline. After a rebase you ran yourself, or commits made without the hooks, `python3 git-store/fusitask.py --check` checks every card. Continue with [tracking/README.md](tracking/README.md) to create the first project.

## Use it as a submodule

Other repositories can mount this tracker as a submodule. From the Git root of a host repository, set `tracker_url` to this repository's URL.

```sh
git submodule add "$tracker_url" task-tracking
git commit -m "Add tracker submodule"
```

In other clones of the host, run `git submodule update --init -- task-tracking`. Then install the hooks inside the submodule, since it owns its own commits:

```sh
cd task-tracking
python3 git-store/install-hooks.py --tracking-root tracking --publish
```

Git checks out the submodule at a fixed commit. Before editing, run `git switch main` and `git pull` inside `task-tracking/`. Commit and push tracking changes there. To record the newer tracker in the host, commit the `task-tracking` revision in the host separately.

## Use the AI skill

To let Claude Code or Codex prepare tracker edits, link the skill from the Git root.

```sh
mkdir -p .claude/skills .agents/skills
ln -s ../../git-store/skills/task-tracker .claude/skills/task-tracker
ln -s ../../git-store/skills/task-tracker .agents/skills/task-tracker
```

In a host repository, link `../../task-tracking/git-store/skills/task-tracker` instead.

To assign tasks to the agent and let it sign its own comments, [give it a profile](tracking/docs/workflows.md#give-your-agent-a-profile).

## Upgrade the tools

Ship the new release to an empty folder with its `product/ship_product.py`. Commit or stash your card edits first. Replace `git-store/` with the new copy and run the install command. Compare the new `tracking/docs/` and `tracking/templates/` with yours and copy the files that changed. Then commit the upgrade without card edits: when the file format changed, this commit also migrates every card. The migration does not rewrite your own templates, so update any you customized. The other clones only pull: their hooks run the new `git-store/`, and their next commit updates an older `git publish`. Migrate an open branch the same way before merging it.

## License

The Fusitask tools, templates, and guides are available under the [MIT License](git-store/LICENSE). It does not cover the projects, cards, and other content you add: those remain yours.
