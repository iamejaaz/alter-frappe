---
name: frappe-contribute
description: "Write a Frappe pull request (frappe, erpnext, hrms or any app) at the code quality maintainers merge. Runs fixed checks at each moment: before coding, while coding, before each commit, before pushing, after pushing. Change only what is needed, fix the cause, reuse what exists, leave no residue, fix every copy, break no caller, follow the conventions, prove it, short PR. Use for any bug fix, feature or refactor that becomes a PR: 'fix this issue', 'build this', 'raise a PR', 'is my change ready'."
---

# Write a PR maintainers merge on the first pass

Maintainers review every PR with the same questions. This skill asks them of you at the moment they are cheapest to answer. Run each phase's checks in order and do not move to the next phase until every check passes. When the repo has `AGENTS.md` and `code_review.md`, read both first; they win where they differ.

`upstream` below means the git remote of the main repo (for example `frappe/frappe`), and `develop` is its development branch. Check with `git remote -v` in `<bench>/apps/<app>`; if the main repo is your `origin`, read `upstream/develop` as `origin/develop`. Your branch is pushed to your fork and the PR is opened against the main repo's `develop`. Stable branches get the change later as a backport to `version-NN-hotfix`, through a `backport version-NN-hotfix` label that Mergify acts on.

## Phase 1: Before coding

Do not write code until all of these are done.

1. **It still happens.** Reproduce on latest `upstream/develop`, as a normal user (not Administrator), with the steps from the report. Write the steps down: you will run them again in phase 4. If it does not happen, stop and say so. `git log -S '<expression>'` finds the commit that fixed, moved or caused it.
2. **No code is needed.** Check whether the product already does this another way: an existing setting, field, button, Customize Form, a Jinja or CSS hook. If it does, say how and stop.
3. **Agreement.** A new feature, setting, DocType, hook or API needs agreement on an issue first.
4. **The cause.** Read the whole flow: the JS caller, the whitelisted method, the controller and its hooks, and every place the output appears (form, list, report, print, email, API). Find the line where the bad value is produced. That is where the fix goes, not the line that errors.
5. **Every copy.** Grep the buggy expression across the repo and the apps that use it (JS and Python, DocField and Custom Field, form, list, report and print, formatter and control, desk and portal). List every site that can receive the same input. They all get fixed in this PR.
6. **The mechanism.** If you plan to add a field, flag, parameter, setting, option, endpoint or status value, list what the neighbouring thing already has. If an existing value already means the same, use it. Decide whether it belongs in the framework or in the app that needs it.

## Phase 2: While coding

Hold every line you write to these.

**Fix the cause**
- No `try/except`, `if x:` guard, `isinstance` check or CSS `!important` at the symptom.
- Between two sides (client and server, caller and callee), fix the side that breaks the contract the other callers rely on.
- Before deleting a guard, condition or fallback, read the commit that added it (`git blame`, `git log -L`) and prove every case it handled is gone.
- Validation goes in `validate`, `on_update` or `on_trash`, not in one endpoint: bulk edit, data import and the REST API skip endpoint code.
- Rows already broken on existing sites get a patch in `patches.txt`.

**Change only what is needed**
- Smallest correct diff. No reformatting, renames, moves or cleanups in code the fix does not need.
- Reuse before you write: `frappe.utils`, `frappe.ui`, `frappe.model`, the query builder, desk components, existing CSS classes and tokens. Grep every function, class, token and icon name before using it. Never guess a name.
- The same logic in two places becomes one shared helper.
- Plain functions, early returns, named arguments. No dict or kwargs bags, no inheritance towers, no monkey patching, no global state. State on `doc.flags`, not `frappe.flags`. One return shape per function.
- No hardcoded doctype names, `Administrator` checks, hosts or paths. No guards for states that cannot happen.

**Mechanism shape**
- Two ways to say one thing will disagree. `depends_on` only hides a field; the code reading a hidden stale value must be gated too.
- A new status value must be reset on every abnormal exit (exception, worker death, cancel).
- Prefer a button or dialog on the existing doctype over a new doctype, a permission over a setting, the sane default over a new option.

**Compatibility**
- New arguments last, with a default. Never flip a default. Never repurpose or retype a field. Public names that must go get a deprecation warning first. A breaking change is `fix!:` or `feat!:`.
- If you replace a call with inline code or another helper, read the old function and keep everything it did: UI state it reset, events and hooks it fired, permission checks, cleanup.

**Security and speed**
- Logic and validation on the server. Every `@frappe.whitelist()` checks permission on the target, takes the user from `frappe.session.user`, limits `methods` and `allow_guest`.
- Never `ignore_permissions=True` or a blanket role grant to make a flow work. No f-string SQL: ORM first, then the query builder. Escape at render time, never strip at storage.
- Nothing new on every request, save or desk boot for a rare case. No `get_doc` in a loop. Think in 100k rows. Slow work goes to a background job. No `commit()` in document events. Catch the specific exception, never a blanket `except`.

**Conventions**
- Strings users see go through `_()` / `__()` as whole sentences with `{0}` placeholders. `frappe.throw(msg, title=_("..."))`.
- No comments that narrate the code, the bug or the change. Keep one only for a non-obvious workaround. No `print`, `console.log`, `var` or debug code.
- Names say what the thing does. Fieldname mirrors label. Checkbox names are positive.
- DocType JSON changes through the DocType form in developer mode, not by hand. That also bumps the `modified` timestamp in the JSON; if you must edit the file by hand, bump `modified` yourself, or `bench migrate` will not sync the change on other sites.
- Test data uses `example.com` and made-up names.

**Desk UI**
- `es-button` and `es-badge`, not bootstrap `btn` and `badge`. Icons from `frappe.utils.icon("name", "sm")`, no hand-written SVG. Reuse desk components (dialog, dropdown, tooltip, autocomplete, empty state).
- Every colour, size, spacing, radius and shadow uses a `var(--*)` token. Gray for hover and selection, no blue or heavy black. No inline styles, no `!important`. Extend an existing CSS rule before adding one.
- One primary button per view. No ALL CAPS. Short plain labels that match their siblings, no internal words like "DocType". Destructive actions confirm.

## Phase 3: Before each commit

1. `pre-commit run --files <changed files>` passes.
2. The commit does one thing. Message: Conventional Commits, one line, lowercase after the colon (`fix: keep list selection after bulk edit`).
3. Every site from phase 1 step 5 is fixed, or you can say why it cannot receive the input.
4. Nothing is left dead: unused parameters, imports, branches, flags nothing reads, payload fields nothing uses, CSS that no longer matches or only restates a default, commented-out code. If you removed a function, its callers, classes, flags and data are gone too. State is deleted, not overwritten with an empty or sentinel value.
5. No narrating comment: `git diff -U0 --cached | grep -E '^\+\s*(#|//|/\*)'`. Delete each one it prints that explains the change.

## Phase 4: Before pushing

1. **Read the whole diff** against `upstream/develop`, line by line. Every line is needed for this PR's one job, and nothing unrelated is in it.
2. **Callers.** Run `python3 -I scripts/callers.py <app_path> upstream/develop` from this skill's folder. For each function whose signature, return value, errors or side effects changed, open every listed call site, including those in erpnext and hrms, and make sure it still works.
3. **Edge inputs.** For each branch you added or changed, decide what happens with `None`, `""`, `0`, `"0"`, negative and very large values; draft, submitted and cancelled documents; a deleted doctype; duplicates; a Guest and a user with fewer permissions; MariaDB and Postgres. A new exception must reach something that shows the user a useful message.
4. **Tests.** Run the tests of every module you touched: `bench --site <site> run-tests --module <dotted.module>`. Update the tests that pinned old behaviour you changed on purpose. Never delete a test, loosen an assertion, or move a case from rejected to accepted unless the old behaviour was the bug, and say so in the PR. Add a test for new server logic or a subtle wrong result; it must fail without your change. No test for pure styling.
5. **Proof.** Build and reload (`bench build --app <app>`, restart for Python, `migrate` for DocType or patch changes), then run the steps from phase 1 again as a normal user and see the bug gone. For a UI change, check empty, loading, error and long content, a narrow width, dark mode and a user with fewer permissions, and take a before and after screenshot with placeholder data.
6. **Branch state.** If a PR already exists, `gh pr view <n> --json state`: if it is merged, branch again from `upstream/develop` and open a new PR. Never force-push after review starts; add commits.

## Phase 5: Open the PR

Show the title and body to the user and wait for a yes before opening the PR, unless they already told you to open it. Title in Conventional Commits. Body short enough to read in twenty seconds:

```
<one line: what was broken, as a user sees it>

- <what changed, as a user sees it>
- <how you tested it: the steps from phase 4, or the test>

Closes #<issue>
```

- No Problem / Root cause / Why sections, no pasted diff, no list of files, no claim you did not run.
- A UI change shows the before and after screenshot or a short video.

## Phase 6: After pushing

1. **CI.** Read every failed check. Fix each failure your change causes. A failure that also fails on develop is not yours: say so in one line.
2. **Bots.** Reproduce each bot finding (a review bot, Semgrep, a linter) on your branch. Fix the real ones and answer the others in one line with what you checked.
3. **Reviews.** Fix what the maintainer asks and reply briefly. If you disagree, explain once with evidence (a repro, a number, a link), then follow the maintainer's call.
4. **Stay true.** After every push, the PR body still matches the diff. Every new commit goes through phases 3 and 4 again.
