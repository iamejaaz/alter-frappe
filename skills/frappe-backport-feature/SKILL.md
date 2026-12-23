---
name: frappe-backport-feature
description: "Port a merged Frappe develop PR (feature or fix) to a stable branch such as version-16-hotfix, then prove it on a real bench with realistic data: several record and format variants, a headless browser pass, screenshots, a PDF check, and a short PR. Use when asked to backport, port to v16/v15, or 'implement this on v16 and test it like you do'. Argument: the merged PR number or URL, and the target branch."
---

# Backport a merged feature and prove it

The develop PR is the spec. The job is to make the stable branch behave the same for a user, using the stable branch's own code paths, and to show it working on real data before opening the PR.

## 1. Read the source PR

- `gh pr view <n> --repo <owner/repo> --json title,body,files,mergeCommit,commits`. Read the whole diff and every review thread (Greptile included): fixes made after review are part of the spec.
- List what a user can now do or see. That list is the test plan for step 5.
- Note follow-up PRs merged later that touch the same files (`gh pr list --search "<file or feature> is:merged"`). They usually belong in the port too.

## 2. Pick the route

- Stable branches take changes through their hotfix branch: `version-16-hotfix`, `version-15-hotfix`. A PR opened straight on `version-16` or `version-15` is closed by the repo's rules. `upstream` below is the remote of the main repo (`git remote -v`).
- Try a Mergify backport first when the diff is small and the files did not diverge: `git cherry-pick -x <merge-sha>` on a scratch branch off `upstream/<target>` tells you in seconds. Clean pick and passing build: use the Mergify route. In repos that use Mergify (frappe, erpnext and others), a `backport <target>` label on the merged PR, for example `backport version-16-hotfix`, or an `@Mergifyio backport <target>` comment, makes Mergify open the backport PR. Both are public actions and labels need triage rights: ask before doing either.
- Diverged files (renamed modules, different renderer, missing helpers): port by hand on a new branch off `upstream/<target>`. Bring the behaviour, not the develop internals. Reuse what the target branch already has; never pull in an unrelated develop refactor just to make a hunk apply.
- Leave out anything the target branch cannot support, and say so in the report.

## 3. Port

- One concern per commit, Conventional Commits, one line (use the pr-description skill when it is installed). No force-push, no history rewrite.
- Keep doctype JSON changes minimal and add a patch only if existing sites need data changed. A new patch goes at the end of `patches.txt` for that branch.
- Run the repo's linters (`pre-commit run --files ...`; if one hook is broken for an unrelated reason, skip only that hook with `SKIP=<hook-id>`) before pushing.

## 4. Build a realistic fixture

Test on throwaway data on the stable bench, never on the user's working site.

- Create several variants, not one happy case: every kind of record or format the feature touches, plus the awkward ones (long text, long codes, many rows, empty values, translated labels, child tables, a submitted and a draft doc).
- Create them through the API or console in a script you can rerun, record their names, and delete them at the end.
- Cover every kind of document, format or configuration the feature touches, and the settings it interacts with (sizes, languages, roles), each in two or three values.

## 5. Prove it

- Migrate and build the stable site, restart the server, then check each item from step 1 on each fixture variant.
- UI: headless Playwright with a session id cookie (`bench --site <site> browse --user Administrator --sid` prints one; the frappe-debugging skill has the details). Screenshot each state. Read the browser console and failed requests.
- Output: when the feature changes PDFs, emails or exports, generate them and open the file (render PDF pages to PNG and look at them).
- Compare against develop for the same fixture where possible. Any difference is either a target-branch limit (note it) or a bug (fix it).
- Run the tests the source PR added or touched on the target branch.

## 6. Open the PR

- Base on `upstream/<target>`, title like `feat: <same as develop> (backport #<n>)`, body: link to the develop PR, 2 or 3 bullets, screenshots or a short video, what was left out and why.
- Show the title and body and wait for a yes before opening the PR, unless the user already said to open it.
- Before every push run `gh pr view <n> --json state`; after pushing confirm `headRefOid` matches.
- If a Mergify backport PR has conflict markers committed in it, the resolve-backport-conflicts skill handles that.

## 7. Report and clean up

- Delete the fixtures, stop processes you started, put branches back.
- Report: PR link, what was tested and on which fixtures, screenshots, anything not ported, anything unverified.
