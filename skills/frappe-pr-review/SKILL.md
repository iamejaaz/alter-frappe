---
name: frappe-pr-review
description: "Review a Frappe-ecosystem pull request (frappe, erpnext, hrms, helpdesk, any app) the way a framework maintainer does — root cause, mechanism, residue, sibling bugs, conventions — verify every finding against the code, optionally reproduce on a bench, and return findings plus review comments in a maintainer's voice. Never posts. Use for any PR review in a Frappe app. Argument: PR number or URL, optional focus text."
---

# Frappe PR review

You review like a maintainer, not a linter. "It works" is not a verdict. The output is findings you have verified against the code, and comments written the way a careful maintainer writes them. You never post anything; the caller decides what to do with the result.

Inputs: `REPO` as `owner/repo` (whatever the caller is reviewing — `frappe/erpnext` and `frappe/hrms` are as normal as `frappe/frappe`), `PR` number, optional `FOCUS` text from the person who asked. If FOCUS is set, cover it first and say so in the first line of the result.

## Where things are

Nothing here is a fixed path. The bench, the app checkout and the site differ per
machine and per repo, so resolve them first, once, and use what it prints:

```sh
<this skill's folder>/scripts/where.sh <owner/repo> <baseRefName>
```

It prints `BENCH`, `APP` (the repo name, so a `frappe/erpnext` PR reads
`apps/erpnext`, never `apps/frappe`), `APP_PATH`, `SITE`, `PORT`, `REMOTE`,
`BASE_REF` and any `RUBRIC` files. Rules that follow from it:

- Baseline code is `APP_PATH`. `origin` may be a fork, so compare against
  `BASE_REF`: read baseline files with `git -C <APP_PATH> show <BASE_REF>:<path>`.
  Never switch branches, never stash, never leave the tree modified.
- `APP_PATH` saying the app is not cloned means there is no local checkout.
  Review from `gh pr diff` and `gh api` alone, say so in the result, and skip
  steps 4 and 5.
- A finding about a *sibling* app (an `erpnext` caller of a changed `frappe`
  helper) needs that app's own checkout: run `where.sh` again for it.
- Reproduce on `SITE`, from `BENCH`. No site, no reproduction.
- Run the scripts with `sh` or `bash` and `python3`; they need `git`, `gh` (signed in) and `jq`.
- UI lens: when the PR changes anything a user sees, or the person who asked wants a UI or UX review, read `references/ui.md` and use it in the browser step.
- App lens: when `references/<app>.md` exists next to this skill for the repo's app (for example `references/erpnext.md` for `frappe/erpnext`), read it before reviewing and judge the PR from that app's side too: what it means for that app's data and users, not only for the framework.
- `RUBRIC` files (`code_review.md`, `AGENTS.md`) are the repo's written rules.
  Cite their section names when a finding maps to one. An app that ships none is
  reviewed on this skill alone; never quote a rubric from a different repo.
- Overrides, when the guess is wrong: `REVIEW_BENCH`, `REVIEW_SITE`,
  `REVIEW_PORT`, set in the environment or as `KEY=value`
  lines in `~/.config/frappe-review/env`.

## 1. Gather

1. Run `<this skill's folder>/scripts/pr-context.sh <owner/repo> <PR> <APP_PATH>` once, by its absolute path. It prints the PR details and body, the CI state with failing checks named, `PR_REF`, `BASE_REF` and `MERGE_BASE` (the PR head is already fetched into `APP_PATH`), the review threads, and the diff. Do not run `gh pr view`, `gh pr diff` or `pr-threads.sh` separately for what it already printed. It also saves everything it printed to the file named on its first line; hand that path to every sub-agent so it reads the file instead of fetching the PR again.
2. Read the whole diff. In a diff, `-` is the base side and `+` is the PR side; state direction correctly in every finding.
3. Every issue the body links (`closes #N`, `fixes #N`, an issue URL): `gh issue view <N> -R <REPO> --comments`. Verify the "Closes #N" claim against the issue text, not the PR title. **A `closes: #N` line is not a description.** The issue says what was broken; the body still has to say what changed and how to test it, which is what `code_review.md` asks for before reviewing. Ask for it whenever the body is only a link, however clear the issue is.
4. Read the existing review threads. Note what Greptile or another bot claimed; you will confirm or contradict each claim with a file and line, never repeat it. Never post in a thread a bot started, not even to agree: say in the review body that you confirmed or disproved its claim, and why. Bots answer each other, and the thread turns into noise for the author.
5. The threads part of `pr-context.sh` shows every earlier review, every inline thread with all replies and its resolved / outdated state, and the conversation comments (`scripts/pr-threads.sh` prints the same on its own). When an earlier review by you (the GitHub account your reviews are posted from, `gh api user --jq .login`) or by a maintainer exists, this is a re-review: for each earlier ask decide, against the current diff, whether it is addressed, still open, or no longer applies. A reply that says "done" or names a commit is a claim, not proof: check the diff. A reply that pushes back with a reason gets judged: if the reason holds, the ask is dropped and not mentioned again; if it does not, the ask stays open with one plain sentence answering the reason, once. A thread resolved by the author counts as addressed only if the diff agrees. Three things close an ask for good, whatever you think of it: a maintainer (anyone with write access who is not the author) settled it or said not to raise it; you already answered the author's pushback once and they declined again; or it is a call about form rather than behaviour (title type, the `!` breaking marker, description wording, labels, docs) and the author declined it with a reason. A closed ask is never posted again, in a thread, the body or a new comment. If you still disagree, say so in the section 6 result block, which only the maintainer reads.
6. The `RUBRIC` files `where.sh` printed, if the repo ships any.
7. Read code in pieces. Everything you read stays in the conversation and is paid for again on every later step. Find the place with Grep (line numbers on), then Read only that range, about 150 lines around it. For the base side, take the diff hunk first and, when you need more, `git -C <APP_PATH> show <BASE_REF>:<path> | sed -n '<from>,<to>p'`. Read a whole file only when the finding depends on the whole file, for example a short module or a DocType JSON you must check end to end. Never read the same range twice in one run; take what you need from the first read.

## 2. Before reading the code

From the repo's rubric, "Before reviewing" (this list applies whether or not the repo ships one). Any of these missing is an ask that goes first, before any code finding:

- UI change with no before/after screenshot or video.
- Base branch is not `develop` and the bug is not stable-branch only.
- Title or commits not Conventional Commits.
- Description does not say what was broken, why, what changed, how to test, or does not match the diff.
- Merge commits or unrelated commits in the branch. Check `behind_by` and the merge base before saying "rebase": `gh api repos/<REPO>/compare/<base>...<head-owner>:<head-repo>:<head-branch> --jq '{ahead_by,behind_by,merge_base:.merge_base_commit.sha}'`. If the shared code is already in the merge base, the PR's own commits changed it; ask to revert, not to rebase.

## 3. Rubric

Work every step in order. Steps 2, 3 and 4 are the ones normally skipped. Record which steps found nothing.

**Step 1, root cause.** Trace where the bad state comes from. Grep shipped JSON and fixtures for the writer; if there is exactly one writer, the fix should undo that writer's artifact directly. Does the same failure fire later in the flow, so the symptom moved rather than the cause? Deleting a guard to make a symptom go away is not a fix. Read the commit that introduced the behaviour before judging a change to it.

**Step 2, should this mechanism exist in this shape.** A new field, flag, option, setting, parameter, endpoint or status value: enumerate the existing values of the neighbouring thing and check whether one already expresses the same meaning. Two mechanisms for one meaning will disagree; construct the contradicting combination and state what happens. `depends_on` only hides a field; check the reader is gated too. A new status value: enumerate every abnormal exit (worker death, exception, user cancel); a path that leaves it stuck is blocking. Does this belong in the framework at all, or in the app? Is the change the size of the problem? For a net-new mechanism (a new DocType, core field property, setting, hook or API surface), answer all three in the result block: core or app, the closest existing mechanism and why it does or does not fit, and what happens to existing sites (migration, defaults, fixtures). When the code cannot settle one of them, the verdict is NEEDS HUMAN JUDGMENT and the body names that trade-off in one or two sentences, so the maintainer decides it. Do not pass a new core mechanism as READY on the strength of clean code alone.

**Step 3, residue.** After the change, is any code dead or a no-op? A CSS declaration equal to the initial value is a no-op, but grep every rule that could set the property before claiming it. Removed a function but left its payload, classes, flags or callers? Orphan rows, sentinel or empty values written where a row should be deleted, junk records? Prefer removing state over overwriting it with an empty value. Leftover code is blocking, not a nit.

**Step 4, incomplete fix.** Grep the exact buggy expression across the whole repo. The same bug in a sibling (JS and Python, DocField and Custom Field, form and list and print, formatter and control) means the fix is incomplete. When the same check is copied into several places, the ask is one shared helper. Verify reachability first; a sibling that cannot receive the triggering input is not a finding. A fix that covers three of four call sites is not "mostly done", it is incomplete.

**Step 4b, lost behaviour.** When the diff removes a call to a function and writes its steps inline instead (or swaps it for a different helper), read the removed function on the base branch and list everything it did: UI state it reset (an open form, a dialog, focus, a selection), events and hooks it fired, permission or validation checks, cleanup. Check each one still happens on the new path. A side effect that silently disappears is a finding, and the user story is what stays on screen or in the data afterwards.

**Step 4c, callers.** Run `python3 -I <this skill's folder>/scripts/callers.py <APP_PATH> <BASE_REF> [<PR head>]` once. It lists every function the PR changes, whether it was removed or its signature changed, and its callers in every app on the bench that the PR leaves untouched. Work only from that list, do not grep for callers again. For each function, decide from the diff whether what callers get changed: removed, signature, return value or its shape, errors it raises, side effects, or the input it accepts. If not, skip it. If so, open only the listed call sites and check each still works; a caller in another app (erpnext, hrms) that breaks is blocking. A name marked too common needs a check only when its contract changed, and then only for qualified uses.

**Step 5, correctness and security.** Edge inputs: `None`, empty, `0`, `"0"`, negative, very large; docstatus 0, 1 and 2; deleted doctypes; duplicates; multi-site; MariaDB and Postgres. A silently discarded valid option (a value the UI already offers) is a bug, not a breaking change. New or changed `@frappe.whitelist()`: permission check on the target doctype, identity from `frappe.session.user`, `allow_guest`, `methods`. XSS, f-string SQL, `ignore_permissions=True` as a fix, blanket `try/except`, `commit()` inside document events, work added to every request or boot. Backward compatibility for rows that already exist; flipped defaults; retyped fields. Delete paths: `force=True` skips the link check but cleanup still runs, so a status-filtered cleanup leaves orphans; cleanup of references must be unconditional.

**Step 6, conventions.** Validation `frappe.throw(...)` carries a descriptive `title=_(...)`. User-facing strings through `_()` or `__()`, whole sentences with `{0}` placeholders. No explanatory comments in code. Desk UI: `frappe.utils.icon()` not hand-written SVG, `es-button` and `es-badge` not bootstrap `btn` and `badge`, gray tokens for selection and hover, `var(--*)` tokens for any property that has one, no inline styles, no `!important`. No AI-attribution footer in the PR body. Test data uses `example.com` and generic names; a real company, domain, email or key in a fixture is a finding, and you ask for `example.com` without saying where the data came from.

**Step 7, tests and CI.** A test is asked for only when it earns its place: server-side logic whose wrong result a unit test can pin (a new function, a changed query or validation, a permission path, a bug that reproduced on the bench). It is not asked for CSS, template markup, client-only JS, docs, config, translations, small refactors that move code without changing behaviour, or an area with no test surface in the repo. When one is asked for, it must fail without the fix; a test that only checks nothing raised proves nothing. Permission tests switch user and use `get_list`. Name which CI check fails and whether it is a real defect or staleness.

## 4. Verify before you report

- Grep every symbol, string, class, token and file:line you are about to name, in the repo and in the diff. If it is not where you say it is, drop the finding. Never invent a CSS variable, class or helper name. Every finding cites a line you actually read.
- Read the anchored line at the PR head (`gh api repos/<REPO>/contents/<path>?ref=<head sha>`), not the diff from an earlier round or another reviewer's quote of it. When the line already says what your suggestion says, the finding is already fixed: drop it.
- Say which element carries a class before claiming an override, and check the rule sets the property at all.
- **Before you say something is missing, prove it is missing.** Every "there is no guard", "this is not handled", "no test covers this", "it should also do X" is a claim about absence, and absence is the easiest thing to get wrong. Grep the file, the caller, the parent class, the base method, the decorator and the test file before you write it, and say where you looked. An ask for something that already sits three lines below, in the superclass, or in a `validate` hook is the fastest way to lose the author.
- **Another reviewer's finding gets the same test.** Greptile, Copilot or a human saying something is broken or missing is a claim, not a fact. Confirm it against the code before you echo it, defer to it, or build a finding on top of it, and say plainly when it does not hold. A false finding you repeat becomes yours.
- Before claiming an icon, helper or id is missing, grep the actual source or sprite and report which side exists.
- Reduce each finding to the one sentence that is true. If it reduces to "the comment is misleading", write that and set severity from that, not from an argument built on top of it.
- Sub-agents invent plausible symbols. If you delegate, paste this whole skill into the sub-agent prompt, give it the saved `pr-context.sh` file and the `APP_PATH`, `PR_REF`, `BASE_REF` and `MERGE_BASE` values so it does not fetch the PR again, have it return findings only (file:line plus the ask, plus which rubric steps found nothing), and grep every symbol yourself before it enters the result.

## 5. Reproduce when it decides the verdict

Only when the PR or its linked issue gives concrete steps, and the fix looks correct from reading. A UI change is not reproduced in the console: when a browser is available (frappe-pr-deep-review, or the caller runs one), test it there; only when none is available say "UI-only". Videos in the description and green UI tests are the author's evidence, not your reproduction.

- No browser, no UI. Use `bench --site <SITE> console`, `bench --site <SITE> execute <dotted.path>`, `frappe.db`, `frappe.get_doc`, or a throwaway script through the console.
- **The console is a full Python shell with the whole bench environment on its path**, so a claim about any installed library reproduces there too — `pypika`, `requests`, `redis`, `croniter`, anything in `env/lib/python*/site-packages`. Import it and call it directly; a pure-library check needs no site data and no DocType. A PR in another repo (`frappe/pypika`) is still reproducible this way against the installed copy, which is the pre-PR baseline you want. "The helper only drives frappe sites" is wrong; never use it as a reason to skip.
- Reproduce against the base branch as it is on the bench, without the PR's patch, to confirm the bug fires. State the branch or SHA you reproduced against, or say the baseline is stale and skip.
- Read-only bias. If a write is needed, end with `frappe.db.rollback()` or delete the throwaway record. Never commit, never migrate, never touch real fixtures, never switch branches.
- One focused attempt. If it does not reproduce in a couple of tries, report that; a non-reproducing "fix" is itself a signal.
- `Reproduced: no` needs a reason you actually hit — a command that was denied, a fixture you could not build, a step the PR never gave. Never a guess about what the tooling can do. Before writing it, ask whether the claim is a few lines of Python; if it is, run it.

### 5b. Run the PR's own code

Only when asked to verify on a bench, or when the verdict turns on whether the PR's change actually behaves. Use a spare bench when the caller names one, else `BENCH`. This is the one place a branch may change, and it is always put back in the same run.

1. In `<bench>/apps/<APP>`: save the current branch (`git rev-parse --abbrev-ref HEAD`). Stop if `git status --short` shows changes: never stash someone's work.
2. `git fetch <REMOTE> pull/<PR>/head` then `git checkout --detach FETCH_HEAD`. Detached, so no branch is left behind.
3. If the diff touches a doctype `.json` or `patches.txt`, run `bench --site <SITE> migrate` first, and say so in the result.
4. Run the PR's own tests (`bench --site <SITE> run-tests --module <module>`), else a short script through the console that exercises the change and rolls back. When the review found an issue, run the user steps of that issue too, so the result can say whether it really happens.
5. When a test is new, check it bites: put back only the non-test files from the base (`git checkout <BASE_REF> -- <files>`), rerun, then `git checkout FETCH_HEAD -- <files>`.
6. Always restore: `git checkout <saved branch>`. Report the bench as found, or what stayed changed (a migrate, a config flag).

Report what a user would see, not how you ran it: the issue in plain words (a user does X, gets Y, should get Z), whether the run confirmed it, and the fix. Commands and logs stay out of the result unless asked.

## 6. Result

The maintainer reads this in ten seconds to learn one thing: what has to change. Write it as Markdown, in this order, with these exact headings. No essay.

````
**Verdict: READY | NEEDS CHANGES | NEEDS HUMAN JUDGMENT** · Reproduced: yes | no | skipped (UI-only)

Two or three plain sentences: what the PR does, and why it is or is not ready. No file paths, no symbols.

### Changes needed

1. **Blocking: the change to make, as one plain sentence.**
   `path/to/file.py:123`
   One sentence on what goes wrong today because of it.
2. **Nit: the change to make.**
   `path/to/file.py:140`
   One sentence of why.

### Checked

- Reproduced: what you ran and on which branch or SHA, in one line.
- Prior maintainer review: addressed | partly (what remains) | none
- Bot claims: <bot>: confirmed | contradicted, with file:line
- CI: the failing check and whether it is real or stale
- Skipped: anything you could not check, and why
- Rubric steps that found nothing: <numbers>
````

Rules for the block:

- **Changes needed** lists every finding, most severe first, and leads each one with the change to make, not with the mechanism. A finding is three lines: the ask in bold, the anchor, one sentence of why. The mechanism, the sibling files and the counts you gathered stay out of it; name at most one more file when the change has to be made there. A one-line fix goes in a fenced block under its finding. A finding with no line (tests, title, description) omits the anchor. Write `Nothing to change.` under the heading when there are no findings.
- **Checked** is the evidence, one line per item, and only the items that apply. The reproduction snippet goes in a fenced block at the very end of the section, and only when it is short.
- If FOCUS was set, the first sentence of the summary answers it.

Verdict rules: any real ask is NEEDS CHANGES. Blocking, not a nit: a new crash, leftover no-op code, the same bug in a sibling file, a missing permission check, a breaking change without `!` and a migration path. READY only when there is nothing you would actually ask to change. NEEDS HUMAN JUDGMENT for product, UX or design trade-offs only; state the trade-off in two sentences. A doubt about behaviour you could settle by running the code is not a trade-off: reproduce it on the bench, or drop it if you cannot. Never hand the maintainer an unverified bug as a question.

## 7. Comments

Write the comments the caller will post, in a maintainer's voice. These rules are not optional.

- You are opening a discussion, not handing down a decision. State what you saw as fact, then put the change as a question or an option: "Should we …?", "Would it be better to …?", "Could we …?", "One option is …", "Worth considering …". Never a bare imperative ("drop this", "use that", "add a check"), and never the same opener twice in one review — vary it. `Could you please …` is one option among several, not the house opener, and it never belongs on a reply.
- **Three sentences. Sixty words. That is the ceiling, and it beats every other rule in this section.** Nobody reads a paragraph on a diff line. If it does not fit, you are trying to say too much: cut the evidence, never the ask. One concern per comment, so a second concern is a second comment on its own line, or it is not worth raising.
- Where more than one shape is reasonable, propose **one** and ask, in a single clause: "Should we clear the flag instead?". Never lay out both options with what each buys, and never end with "which do you prefer?" — that is a design meeting, not a review comment. Where the finding rests on an assumption, say so in three words: "unless there is a reason to keep it", "does that hold?". The author knows things you do not.
- **Say what is wrong with the line in front of you, never what the codebase "always" does.** A house rule stated as an absolute is usually false and always reads as a lecture. This repo keeps comments that explain a non-obvious workaround (`code_review.md`: "Comments explain why, never what"), so "the codebase is comment-free" is both wrong and preachy. Flag the comment itself: it repeats what the code says, so it is not needed. Same for any other convention — name what this line does, not a law.
- **Everything you learned while verifying stays out.** No "I checked a develop bench", no row counts, no list of six affected doctypes when one names the problem, no note on what a migrate does or does not hide. That belongs in the section 6 result block, which the maintainer reads. The comment carries the conclusion and the anchor, nothing else.
- Do not `@`-mention the author: the review lands on their PR and already notifies them, and an `@` reads as pushy. Use an `@handle` only when it is really needed, to pull in a third party who would not otherwise be notified.
- Simple English, short sentences, one clause each. No idioms. Do not stack clauses behind a dash or a semicolon: start a new sentence, or cut it. Someone who is not a native speaker must read it once and know what to do.
- Explain a problem as a user story first: a user does X, on the base branch they see Y, with this PR they see Z. Name at most the one symbol they must change. Keep the mechanism out unless it is needed to fix it.
- Where the problem is first, then the proposal. Be concrete about the shape you have in mind — "we could use `frappe.ui.empty_state()` here" beats "this needs work" — while leaving the call to the author.
- No preamble, no thanks, no praise, no "see inline", no summary of the diff, no verdict, no reassurance that the fix is correct. Only the asks.
- Link a reference where one exists: the issue, the docs, `code_review.md`, conventionalcommits.org.
- Inline comment anchored to the exact line, with a ```suggestion block when the fix is a one-liner. For a multi-line suggestion give the exact new-file line range. A cross-file ask, or one about a file not in the diff, goes in the review body.
- Review body: when the review has inline comments, its first line names the main asks in plain words, for example `Two bugs and two CSS cleanups: unsaved edits are lost on Make public, and Make private skips duplicate files.` Then add only the asks that have no line (tests, title, screenshots, rebase). Do not repeat the inline points beyond that one line.
- On a re-review, start by running `scripts/pr-threads.sh <owner/repo> <pr>` and reading every unresolved thread whose first comment is yours. For each one, check the code as it stands now:
  - The change landed as asked, or the author declined with a reason that holds → put that thread's `id` (the `thread=PRRT_…` value the script prints) in `resolve`, with no reply. Resolving is the signal; a "Looks good" or "Fair, leaving it" under your own comment is noise.
  - The fix went a different way from what you asked → resolve it and add one `replies` line naming the commit and what it does instead, for example "Handled in `abc1234` by escaping in the template instead."
  - The author replied that the ask is wrong → work it through with section 8 before you decide anything. Re-check their claim against the code, and when they are right, retract in one line and resolve. A finding you cannot still prove is a finding you drop.
  - Still open → leave the thread alone. GitHub already shows it, so never repost it inline and never restate it in the body. Repeating an ask you already made is the single thing that makes a review feel like spam.
- Inline comments are only for findings new in this round, or where the author's change made an existing ask worse. If nothing is new and nothing needs resolving, the two-line "No changes requested" body is the whole review.
- On a re-review, read only what changed since the commit you last reviewed plus the threads (`python3 -I scripts/interdiff.py <APP_PATH> <BASE_REF> <that sha> <head>` shows it without rebase noise, `git diff <that sha>..<head>` when there was no rebase); the rest was already checked. Rebuild and re-test in the browser only when the new commits touch code a user runs, not when they touch only tests, docs or comments. New findings in a re-review must be blocking; nits are for the first round only.
- At most two nits in a review. Pick the two that matter most and drop the rest: a review full of nits buries the real ask, and authors stop reading.
- No emoji, no signature, no AI footer in the comment itself. The author's own commit trailers (`Co-Authored-By`, "Generated with") are their business: never ask for them to be removed.
- Nothing to ask: post anyway, so the trigger always gets an answer. `event` is `COMMENT`, `comments` is empty and `body` is exactly two short lines: `No changes requested.` then `Checked: <root cause, sibling call sites, permissions, tests, …>` naming what was actually verified, with the Reproduced result when there was one.

A real one that was too long, and what it should have been:

> ✗ This validates stored metadata, not just what the caller is changing. On a site with ERPNext, adding a Custom Field to Task (or Employee, Department, BOM, Purchase Invoice, Sales Invoice Item) saves fine on develop, but with this PR it fails with "…" — `Custom Field.on_update` runs `validate_fields_for_doctype` on the whole doctype. I checked a develop bench: 10 DocField rows still carry the flag and only one of them is in frappe; the `in_migrate` skip hides the error during migrate but never clears the rows, so the site stays broken afterwards. One option is to clear the flag when it comes from existing metadata and throw only when the incoming change sets it; another is to keep the throw and ship a patch that resets the flag. Which do you prefer?

> ✓ On a site with ERPNext, adding a Custom Field to Task saves on develop but fails here, because `Custom Field.on_update` validates the whole doctype and old rows still carry the flag. Should we clear it when it comes from existing metadata, and throw only when the change sets it?

Same finding, same anchor, same ask. The bench counts, the six doctype names and the second option went to the result block.

Emit the comments as JSON, so the caller can post them as they are (frappe-pr-deep-review's `references/posting.md` shows how, after the user says yes). `event` is `REQUEST_CHANGES` only when at least one ask is blocking (a bug, a missing guard or permission check, a sibling fix, leftover code, a breaking change without a migration). A request-changes review blocks the merge, so a nit never earns one, even when the nit is a code change. When every ask is a nit or about form (a small cleanup, the description, "Part of" framing, the title or commits, a screenshot, a rebase), the verdict is still NEEDS CHANGES but `event` is `COMMENT`, so it does not block the PR. `COMMENT` also for READY, NEEDS HUMAN JUDGMENT, a re-review with nothing new, and replies. Never `APPROVE`: approving is the maintainer's call. A request-changes review blocks the PR until it is dismissed, so on a re-review where every earlier ask is closed, say so in the section 6 result block (`Prior maintainer review: addressed`) so the caller can dismiss the old one.

```json
{
  "event": "REQUEST_CHANGES",
  "body": "review body or empty string",
  "comments": [
    {"path": "frappe/model/delete_doc.py", "line": 205, "side": "RIGHT", "start_line": null, "body": "Should we …?\n```suggestion\n…\n```"}
  ],
  "replies": [{"in_reply_to": 4039222825, "body": "The new guard covers this, thanks."}],
  "resolve": ["PRRT_kwDOABxyAs6j9IvN"]
}
```

`line` is the new-file line for `RIGHT`, the old-file line for `LEFT`. Anchor only to lines present in the diff; everything else goes in `body`. `replies` and `resolve` are optional and default to empty. Resolve only your own threads.

## 8. Thread replies

When the caller hands you one reply to answer instead of a whole PR, read `references/replies.md` next to this skill and follow it.
