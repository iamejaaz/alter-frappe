---
name: frappectl
description: "Query and operate Frappe sites from the command line with frappectl (alias `fr`), a REST API v2 client. Use whenever the task means reading or writing data on a remote Frappe site without a bench: documents of any DocType, reports, files, whitelisted methods. Also covers installing the CLI when it is missing and setting up a site profile without exposing secrets."
---

# frappectl (`fr`)

A command-line client for the Frappe REST API v2 (Frappe v16 and later). It does CRUD and RPC over REST, nothing else. The built-in primer is `fr guide` (no login needed): read it when anything below is unclear or the CLI has changed.

## Install it when it is missing

Check first: `command -v fr frappectl`. If neither is found:

```bash
uv tool install frappectl      # preferred
pipx install frappectl         # when uv is not there
pip install frappectl          # last choice, inside a virtualenv
```

No `uv`: `curl -LsSf https://astral.sh/uv/install.sh | sh`, then open a new shell. The package installs two commands, `frappectl` and the short alias `fr`. Check with `fr --version`. Update later with `fr update` or `uv tool upgrade frappectl`.

## Set up a site profile

A profile is a named site plus its login. `fr auth list` shows what exists. `fr auth whoami -s <profile>` shows the site and user a profile resolves to.

To add one, the login runs in a terminal with a browser, so ask the user to run this themselves (or start it in their terminal and let them finish it):

```bash
fr auth login https://erp.example.com --oauth --name <profile> --description "what this site is for"
```

- `--oauth` opens the site in the browser and stores no secret. Tokens refresh on their own.
- A new profile is read-only: every write is refused before it leaves the machine. Add `--writable` only when the user wants writes, or change it later with `fr auth configure <profile> --writable` or `--read-only`.
- `--default` makes it the profile used when `-s` is not passed. `fr auth default <profile>` changes that later.
- Without a terminal or a browser (CI, a remote box), the user sets `FRAPPE_SITE`, `FRAPPE_API_KEY` and `FRAPPE_API_SECRET` in the environment themselves. `FRAPPE_READ_ONLY=1` makes that read-only.

Secrets: never ask the user to paste an API key, secret or password into the chat. Never put one in a command argument, a file or a log. Never print or echo the `FRAPPE_*` variables. The CLI takes API credentials only at its own prompt and keeps them in the OS keyring. The site URL and profile names live in `~/.config/frappe/config.json`.

## Ground rules
- Output: add `--json` (or pipe) for clean JSON. Errors and `--debug` traces go to **stderr**.
- If access fails, say so and ask the user to log in again. Do not guess credentials or sites.
- **Several profiles may exist, so pass `-s <profile>` and never guess the site.** Run `fr auth list` to see the profiles and which one is the default.
- A profile can allow writes. Before any `doc create/update/delete/submit/cancel`, `file upload` or `method call` that changes data, say what you will change and on which site, unless the user already asked for exactly that.
- **Orient before guessing** field or DocType names: `fr doctype show <DT>` first.

## Cheatsheet
```bash
# Orient
fr -s <profile> doctype list                          # all DocTypes
fr -s <profile> doctype list --module HR --custom      # narrow
fr -s <profile> doctype show "Sales Invoice"           # fields, types, links, required, child tables
fr -s <profile> doctype show "Sales Invoice" --raw     # full unprocessed meta

# Documents (CRUD + lifecycle)
fr -s <p> doc list "Sales Invoice" -f status=Overdue -f 'grand_total>1000' \
   --fields name,customer,grand_total --order-by 'creation desc' --limit 50
fr -s <p> doc list "Sales Invoice" --all --json        # auto-paginate everything
fr -s <p> doc get "Sales Invoice" SINV-0001
fr -s <p> doc create ToDo --set description="Follow up" --set priority=High
cat doc.json | fr -s <p> doc create "Sales Invoice"    # JSON for child tables / nesting
fr -s <p> doc update ToDo abc123 --set status=Closed   # optimistic; --force to overwrite
fr -s <p> doc delete ToDo abc123
fr -s <p> doc submit|cancel|amend "Sales Invoice" SINV-0001

# Filters: repeat -f field=value (also >, <, >=, <=, like), OR
#   --filters-json '[["status","in",["Paid","Overdue"]]]'
#   (object form --filters-json '{"status":"Open"}' also works)

# Reports & read-only SQL
fr -s <p> report run "Accounts Receivable" -f company="Example Company" --json
fr -s <p> query 'select count(*) as users from tabUser'   # needs System Manager/Administrator

# Files
fr -s <p> file upload ./contract.pdf --doctype "Sales Invoice" --name SINV-0001 --private
fr -s <p> file download <File name|/files/url> -o out.pdf  # -o - streams to stdout
#   file upload returns a file_url — use THAT (Frappe dedupes by content hash), not the name you passed.

# Discover & call methods (rpc = dotted path; doctype = controller method on a doc)
fr -s <p> method search --query="unread"
fr -s <p> method list                                  # global rpc + doctype index
fr -s <p> method list --doctype "User"
fr -s <p> method show frappe.tests.test_api.test       # rpc detail
fr -s <p> method show --doctype "User" add_comment
fr -s <p> method call frappe.client.get_count -F doctype=ToDo
fr -s <p> method call add_comment --doctype "User" --name Administrator -F comment_type=Comment

# Raw API (escape hatch)
fr -s <p> api method/frappe.client.get_count -F doctype=User          # -F typed, -f raw string
fr -s <p> api method/frappe.client.get_list -F doctype=User -F 'filters:={"enabled":1}'  # := raw JSON
fr -s <p> api document/ToDo --method GET
```

## Field-format gotcha
`--fields` takes a **comma-separated string** (`--fields name,owner,creation`) OR a JSON array. The bracketed-quoted form `'["name","owner"]'` is what the guide shows for JSON, but a half-quoted list like `["name",owner]` throws `Invalid field format for SELECT`. When unsure, use the plain comma form.

## Debugging a failing call
Add `--debug`. It prints each HTTP request to stderr, and the server-side SQL and traceback where the site returns them. Credentials are redacted. Use `fr method show <path>` to see a method's parameters before calling it.
