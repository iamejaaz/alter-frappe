# Frappe skills for Alter

> [!IMPORTANT]
> **Give this repo link to your coding agent and say: install this plugin.**

This is a plugin of skills for people who build with the Frappe Framework. It works in the Alter desktop app, in Claude Code and in Codex. A skill is a folder with a `SKILL.md` file that tells the agent how to do one kind of work.

## Install (steps for the agent)

Do these steps yourself. The user should not have to do anything by hand.

### With Alter

1. Open Alter, then Settings, then Plugins.
2. Paste the link of this repo.
3. Click Install.

Alter copies every folder under `skills/` that has a `SKILL.md` to `~/.claude/skills/<skill-name>`. There is no install script. A skill is skipped when the user already has their own skill with the same name, and Alter says which ones.

### Without Alter

1. Clone the repo to a temporary folder:

   ```sh
   rm -rf /tmp/alter-frappe
   git clone --depth 1 https://github.com/iamejaaz/alter-frappe /tmp/alter-frappe
   ```

2. Copy each skill folder to the skills folder of the agent in use. For Claude Code:

   ```sh
   mkdir -p ~/.claude/skills
   for d in /tmp/alter-frappe/skills/*/; do
     [ -f "$d/SKILL.md" ] && rm -rf ~/.claude/skills/"$(basename "$d")" && cp -R "${d%/}" ~/.claude/skills/
   done
   ```

   For Codex, do the same with `~/.codex/skills`. If both agents are installed, copy to both.

3. Check that it worked: `ls ~/.claude/skills` shows the folders named in the table below, and each has a `SKILL.md`.
4. Tell the user to start a new chat so the agent loads the new skills.

The copy replaces a folder with the same name. If the user has their own skill with one of these names, ask before replacing it.

### What the skills need

- `git`, and the GitHub CLI `gh`, signed in (`gh auth status`), for the pull request skills.
- `jq` and `python3` for the review scripts.
- `poppler` (the `pdftoppm` command) for the page images of `frappe-print-format`: `brew install poppler` or `apt install poppler-utils`.
- A local bench for anything that runs code. The `frappe-bench-setup` skill makes one.
- The `frappectl` CLI for the `frappectl` skill. The skill itself tells the agent how to install it.

Nothing else is installed by this plugin. When a skill needs a tool, the agent installs it by following that skill.

### Set up frappectl

`frappectl` (short name `fr`) lets the agent read and write data on a Frappe site without a bench. The agent does the install by following the `frappectl` skill. You only sign in once per site.

1. Install it: `uv tool install frappectl` (or `pipx install frappectl`).
2. Sign in to a site from your own terminal. A browser opens and no key is stored:

   ```bash
   fr auth login https://erp.example.com --oauth --name mysite
   ```

3. Check it: `fr auth whoami -s mysite`.

A new site profile is read-only. Add `--writable` to the login when you want the agent to change data, or run `fr auth configure mysite --writable` later. Never paste an API key or password into a chat.

## Skills

| Skill | What it does |
|---|---|
| `frappe-bench-setup` | Sets up a local bench from nothing: prerequisites, bench CLI, site, apps, developer mode, and a check that it answers. |
| `frappe-debugging` | Finds the cause of a problem on a local site: the right bench and site, logs, a signed-in browser session, and when to build, migrate or restart. |
| `frappe-contribute` | Checks to run before coding, before each commit, before pushing and after pushing, so a pull request is ready for maintainers. |
| `frappe-feature-dev` | Builds a new feature end to end: research, small design, build, test on real data, short pull request. |
| `frappe-pr-review` | Reviews a pull request the way a framework maintainer does and returns verified findings and draft comments. It never posts. |
| `frappe-pr-deep-review` | Runs the review, then proves the findings on a bench and in the browser. Posts only when asked. |
| `frappe-backport-feature` | Ports a merged develop change to a stable hotfix branch and tests it there. |
| `resolve-backport-conflicts` | Resolves the conflict markers that Mergify commits in a backport pull request. |
| `frappectl` | Reads and writes data on a Frappe site from the command line with `frappectl` (`fr`). |
| `frappe-site-lookup` | Looks things up on a local site: the right DocType, its real fields, records and reports as a given user, and why a user can or cannot do something. |
| `frappe-find-code` | Finds the method, hook or docs page that applies on a bench, and follows overrides to the code that really runs. |
| `frappe-print-format` | Makes or fixes a print format for the version the site runs, and checks it by rendering a real record to PDF. |

Skills that write to GitHub show the draft first and wait for a yes before they post.

## Update

- With Alter: Settings, Plugins, then click Update next to the plugin.
- Without Alter: run the clone and copy steps again. They replace the old folders.

## Remove

- With Alter: Settings, Plugins, then click Remove next to the plugin.
- Without Alter: delete the folders named in the table from `~/.claude/skills` and `~/.codex/skills`. Delete only those names.

## License

MIT. See `LICENSE`.

The record count and the report filter checks in `skills/frappe-site-lookup/scripts` are adapted from Flow, the assistant in [frappe/frappe](https://github.com/frappe/frappe/blob/develop/frappe/flow/tools/builtins.py). That code is under the [MIT License](https://github.com/frappe/frappe/blob/develop/LICENSE), Copyright (c) 2016-2021 Frappe Technologies Pvt. Ltd.
