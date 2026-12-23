---
name: frappe-bench-setup
description: "Set up a local Frappe development bench end to end on macOS or Ubuntu: check and install the prerequisites, install the bench CLI, create the bench, create a site, get and install apps such as erpnext, turn on developer mode, start it and prove it answers. Use when asked to 'set up a bench', 'install Frappe', 'install ERPNext locally', 'create a new site', or when a fresh bench fails to start."
---

# Set up a Frappe bench

The user says "set up a bench for me". Do all of it, then show that the site answers. This is a development setup. For production, point the user to the Docker images in `frappe/frappe_docker` instead.

Supported systems: macOS, and Debian or Ubuntu (Ubuntu 24.04 or newer is the safe choice). On Windows, work inside Ubuntu on WSL.

## 1. Ask once

Send one message with every question, each with its default, then do not ask again:

- **Folder** for the bench. Default `~/frappe-bench`. It must not exist yet.
- **Branch** of Frappe. Default `develop`. Stable lines are `version-16` and `version-15`.
- **Site name**. Default `dev.localhost`. A name ending in `.localhost` resolves to this machine with no hosts file change.
- **Apps** to install besides frappe, for example `erpnext` or `hrms`. Default none.
- **Database**: MariaDB (default) or Postgres.
- **Passwords**: the database root password, and the Administrator password for the new site.

Passwords are the one thing you never guess. Never invent a database root password and never try common ones. The cleanest way is that the user types them at the prompt of `bench new-site` in their own terminal (step 5). If the user gives you a password in the chat and tells you to use it, use that one, and do not repeat it in your replies or write it to a file.

## 2. What the branch needs

| | `version-15` | `version-16` and `develop` |
|---|---|---|
| Python | 3.11 to 3.14 | 3.14 only |
| Node | 18 or newer | 24 or newer |
| MariaDB | 10.6.6 or newer | 10.6 to 11.8, use 11.8 |
| Redis | 6 or newer | 6 or newer |
| yarn | 1.x (classic) | 1.22 or newer (classic) |
| PDF engine | wkhtmltopdf, optional | Chromium, bench downloads it; wkhtmltopdf optional |

These move. Before installing, confirm against the branch itself:

```sh
curl -fsSL https://raw.githubusercontent.com/frappe/frappe/<branch>/pyproject.toml | grep requires-python
curl -fsSL https://raw.githubusercontent.com/frappe/frappe/<branch>/package.json | grep -A2 '"engines"'
```

Every app must be on the same line as frappe: `develop` with `develop`, `version-16` with `version-16`.

## 3. Check, then install only what is missing

Check first. Do not reinstall or upgrade something that is already there and new enough, and do not touch a database server that already holds data.

```sh
git --version; python3 --version; node -v; yarn -v
mariadb --version || mysql --version
redis-server --version
command -v uv pipx bench
```

Installing system packages changes the user's machine. Say what you are about to install in one line, then do it. `sudo` asks for the user's password: start the command so the user can type it, never ask for it in chat.

### macOS

```sh
xcode-select --install            # skip if already installed
brew install git redis mariadb@11.8 pkg-config mariadb-connector-c
brew services start mariadb@11.8
```

- No Homebrew: install it from brew.sh first.
- Use the `mariadb@11.8` formula, not plain `mariadb`: plain `mariadb` is a newer release than Frappe is tested with.
- `mariadb@11.8` is keg-only, so its commands are not on `PATH` by default. Add `$(brew --prefix mariadb@11.8)/bin` to `PATH` (in the shell rc file too), or `mariadb` and `mariadb-secure-installation` will not be found.
- Postgres instead: `brew install postgresql@17` and `brew services start postgresql@17`.
- Redis does not need to run as a service. `bench start` starts its own Redis processes.

### Ubuntu or Debian

```sh
sudo apt update
sudo apt install git redis-server libmariadb-dev mariadb-server mariadb-client pkg-config
```

- If a Python package fails to build later with a missing compiler, add `sudo apt install build-essential`.
- Scheduled backups use `cron`. Install it if it is missing.
- Postgres instead: `sudo apt install postgresql postgresql-client`.

### Database root password

If the package install did not ask for a root password, the user sets one by running this themselves and answering the prompts:

```sh
sudo mariadb-secure-installation
```

Test it: `mariadb -u root -p -e "select version()"` (the user types the password).

### Node, yarn, Python

```sh
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh | bash
# open a new shell, or source ~/.nvm/nvm.sh
nvm install 24          # 18 or newer for version-15
npm install -g yarn

curl -LsSf https://astral.sh/uv/install.sh | sh
# open a new shell
uv python install 3.14  # any of 3.11 to 3.14 for version-15
```

Skip any part that is already installed at a version that fits. If the user already manages Node or Python another way (asdf, mise, pyenv, system packages), use that instead of adding a second manager.

### wkhtmltopdf (optional)

Only needed to make PDFs with the wkhtmltopdf engine, which is the default on `version-15` and older. The bench works without it. If the user wants it, install the patched Qt build from the wkhtmltopdf downloads page for their system.

## 4. Install the bench CLI and create the bench

```sh
uv tool install frappe-bench      # or: pipx install frappe-bench
bench --version
```

Plain `pip install frappe-bench` also works inside a virtualenv, but `uv tool` or `pipx` keeps it out of the system Python.

```sh
bench init --frappe-branch <branch> --python "$(uv python find 3.14)" <folder>
cd <folder>
```

- `--python` makes the bench use the Python that fits the branch. Leave it out when the default `python3` already fits.
- `bench init` clones frappe, makes a virtualenv in `env/`, installs Node packages and builds assets. It takes several minutes: run it with a long timeout, do not interrupt it.
- Every later `bench` command runs from inside the bench folder.

## 5. Create the site

Best: the user runs this in their own terminal and types the two passwords at the prompts.

```sh
bench new-site <site>
```

When the user gave you the passwords and said to use them, run it without prompts:

```sh
bench new-site <site> --db-root-password '<given>' --admin-password '<given>'
```

- Postgres: add `--db-type postgres --db-root-username postgres`.
- A different root user for MariaDB: `--db-root-username <user>`.
- Then make it the default site: `bench use <site>`.
- A site name that does not end in `.localhost` needs a hosts entry: `bench --site <site> add-to-hosts` (needs sudo).

## 6. Get and install apps

```sh
bench get-app erpnext --branch <branch>
bench --site <site> install-app erpnext
```

- `get-app` takes a name for the common Frappe apps, or a full git URL for any app.
- Install in dependency order. `hrms` needs `erpnext` first. `bench get-app --resolve-deps <app>` fetches the apps it depends on.
- Check: `bench --site <site> list-apps`. For every site: `bench --site all list-apps`.

## 7. Developer mode

```sh
bench --site <site> set-config developer_mode 1
bench --site <site> clear-cache
```

For every site on the bench: `bench set-config -g developer_mode 1`. For the optional Python development packages (needed to run tests): `bench setup requirements --dev`.

## 8. Start it and prove it works

`bench start` keeps running, so start it in the background and remember its process id, or ask the user to run it in a terminal tab they keep open.

```sh
bench start
```

It runs the web server on port 8000, socketio on 9000, Redis on 11000 and 13000, the asset watcher, the scheduler and a worker. Wait until the web line appears, then:

```sh
curl -s -H "Host: <site>" http://127.0.0.1:8000/api/method/ping
```

Done means this prints `{"message":"pong"}`. Then tell the user the URL, `http://<site>:8000`, and that the login is `Administrator` with the password they chose. To open the desk signed in with no password typed: `bench --site <site> browse --user Administrator`.

If you started `bench start` yourself only to test, say so and ask whether to leave it running. Do not leave a process behind that the user does not know about.

## 9. Usual failures

| What you see | Cause | Fix |
|---|---|---|
| `Access denied for user 'root'@'localhost'` on `new-site` | Wrong root password, or root logs in only through the system socket (common on a fresh Ubuntu or Homebrew install) | `sudo mariadb` opens a root shell without a password. There the user sets one: `ALTER USER 'root'@'localhost' IDENTIFIED BY '<their password>'; FLUSH PRIVILEGES;`. Or the user runs `sudo mariadb-secure-installation`. Then run `new-site` again with `--force` if a half-made site folder is left. |
| `Can't connect to local server through socket` | MariaDB is not running | macOS: `brew services start mariadb@11.8`. Ubuntu: `sudo systemctl start mariadb`. |
| Warning that MariaDB is older than 10.6 or newer than 11.8 | Version outside the tested range | Install 11.8. A newer one usually works for development, an older one does not. |
| Collation or character set errors, or wrong characters in saved text | An old server config forces a non-utf8mb4 charset | Frappe creates its databases as `utf8mb4` with `utf8mb4_unicode_ci` on its own, so normally no config is needed. If the server config sets another charset, set `character-set-server = utf8mb4` and `collation-server = utf8mb4_unicode_ci` under `[mysqld]` and restart MariaDB. |
| `Address already in use`, or the page shows another bench's site | Port 8000, 9000, 11000 or 13000 is taken, often by another bench | `lsof -nP -iTCP:8000 -sTCP:LISTEN` shows who. Stop it only if it is yours to stop. Else give this bench other ports: `bench set-config -g webserver_port 8001`, change `socketio_port`, `redis_cache` and `redis_queue` in `sites/common_site_config.json` the same way, then `bench setup procfile` and `bench setup redis`, and start again. |
| `The engine "node" is incompatible`, or the asset build fails on syntax | Node is too old for the branch | `nvm install 24 && nvm use 24`, then `bench setup requirements --node` and `bench build`. |
| `requires a different Python` or pip cannot resolve frappe | The bench env was made with the wrong Python | Run `bench init` again with `--python`, or inside the bench `bench migrate-env <path to python>`. |
| `Could not connect to Redis`, desk returns 500 | `bench start` is not running, or `redis-server` is not installed | Start `bench start`. Check with `redis-cli -p 13000 ping` and `redis-cli -p 11000 ping`. |
| `<site> does not exist` or a 404 for every page | No default site and the request host does not match a site folder | `bench use <site>`, or open `http://<site>:8000` with the exact site name. `ls sites` shows the names. |
| `bench: command not found` after install | The tool folder is not on `PATH` | `uv tool update-shell` or `pipx ensurepath`, then open a new shell. |
| `yarn: command not found` during init | yarn is missing for the Node version in use | `npm install -g yarn` with the right Node active. |
| App install fails with a missing module or a version error | App branch does not match the frappe branch | `bench get-app <app> --branch <same line> --overwrite`, then install again. |

When something else fails, read the last lines of the error before retrying: `bench init` and `get-app` print the failing command. Re-run with `--verbose` for more.

## 10. Report

Say in a few lines: the bench folder, the branch, the site name and URL, the apps installed, whether `bench start` is running and who started it, what you installed on the machine, and anything you could not do. Never print a password.
