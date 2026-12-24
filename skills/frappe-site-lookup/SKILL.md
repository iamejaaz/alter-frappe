---
name: frappe-site-lookup
description: "Look things up on a local Frappe bench site instead of answering from memory: find the right DocType, list its real fields with Custom Fields and Property Setters, read records as a given user, run a report, and say why a user can or cannot see, edit, submit or move a record through a workflow. Works on v15, v16 and develop. Use for questions such as: which DocType holds this, what fields does it have, which fields are required, find the record, how many are there, run a report, who can see this, why can this user not open or submit it, why is this button missing, what is set up on this site. Also use before any write to site data. For a remote site use frappectl, for errors and logs use frappe-debugging."
---

# Frappe site lookup

This site first. The DocType JSON, the docs and your memory describe a standard install. This site can have custom fields, changed rules, other permissions and its own workflows, so look before you answer.

Keep this order: resolve the DocType, describe it, read the records as the user in question, check what that user can do, then say what you found and what you would change. Change nothing until the user agrees.

Run the scripts in this skill's `scripts/` folder with `python3` from inside the bench, or pass `--bench <folder>`. Pass `--site <site>` when the bench has more than one. They run in a read only transaction and never commit. `--help` shows examples.

## 1. The DocType

```sh
python3 scripts/doctype.py find sales invoice
python3 scripts/doctype.py show "Sales Invoice"
python3 scripts/doctype.py show "Sales Invoice" --only required
python3 scripts/doctype.py show "Sales Invoice" --only changed
```

Do not take fields from `<doctype>.json` in the app: it misses Custom Fields and Property Setters. The `depends_on`, `mandatory_depends_on` and `read_only_depends_on` rules run in the browser only, so check them yourself before a write.

## 2. The records

```sh
python3 scripts/records.py ToDo --user someone@example.com --fields name,status --filters '{"status": "Open"}'
python3 scripts/records.py ToDo --user someone@example.com --name <record name>
python3 scripts/records.py "Has Role" --user Administrator --parent User --fields parent,role
python3 scripts/report.py filters "General Ledger" --user someone@example.com
python3 scripts/report.py run "General Ledger" --user someone@example.com --filters '{"company": "Example Ltd", "from_date": "2026-01-01", "to_date": "2026-01-31"}'
```

- Pick `--user` on purpose, and say whose view a number is. `frappe.get_all`, and a console, which starts as Administrator, also return rows the real user cannot see.
- A report without its required filters stops and names them. Ask for the value. Do not invent one, not even 0 or today, because the total depends on it.
- In your own code: `frappe.get_list` can drop a mistyped field with no error, so check names against `frappe.get_meta(doctype)`. Filter child tables on `parenttype` too.

## 3. What a user can do

```sh
python3 scripts/access.py "Sales Invoice" <record name> --user someone@example.com
python3 scripts/access.py "Sales Invoice" <record name> --who submit
```

It gives yes or no for each right with the check that decides (role, `permlevel`, User Permission, share, controller hook), whether the list view shows the record, and what blocks each workflow action from the current state. Quote that cause, never guess one. If several checks block, name them all.

## 4. Before you change anything

List the skills the bench's apps ship: `find apps -path '*/skills/*/SKILL.md' -not -path '*/node_modules/*'`. If one matches the task, read it and follow it.

Creating or updating the exact records the user asked for is fine once they agree. Ask first, naming the records and the count, before you:

- delete, cancel or submit
- change many records at once
- send an email or a message, or anything that reaches people outside the site
- touch settings, users, roles, permissions or workflows
- run a script that writes

Never widen a user's access, use `ignore_permissions` or switch to Administrator to get past a permission error. Report the cause and who can change it.

Writes are all or nothing: act as the real user and commit once, at the end.

```python
frappe.set_user(user)
try:
    for name in names:
        doc = frappe.get_doc("ToDo", name)
        doc.status = "Closed"
        doc.save()
except Exception:
    frappe.db.rollback()
    raise
frappe.db.commit()
```

- `user` is the name of the User record. The newest develop sites use an id there, not the email. The scripts accept both.
- To add a field, insert a Custom Field (`dt`, `fieldname`, `label`, `fieldtype`, `insert_after`). Never save a new `fields` list on an app's DocType: it replaces every field.
- Creating a Custom Field or a DocType commits, together with everything written before it, so a rollback does not undo it. Do it as its own step, and undo it by deleting the record. For a Custom Field the column itself stays in the table.
- Read the records again afterwards and report what they now hold.
