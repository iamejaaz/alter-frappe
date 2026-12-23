---
name: frappe-feature-dev
description: "Build a new feature in a Frappe app end to end: research how users need it, design the smallest change that reuses existing framework code, implement it, test it yourself on a real bench with several realistic fixtures (headless browser, screenshots, generated files), then open a short PR with a demo video or screenshots. Use when asked to 'develop this feature', 'build X and test it like you do', or 'research and implement'. Argument: the feature in plain words, optionally the app and target branch."
---

# Build a feature and prove it

The user describes a need, not a design. The job is to find what users really need, build the smallest correct version on the framework's own pieces, and show it working on real data before the PR goes up.

## 1. Research the need

- Find who asked for it and where it is used today: the product that needs it (another Frappe app, a live site), the closest existing tool, how it is solved now. Read their code or output, do not guess.
- Collect concrete examples (real documents, public outputs, screenshots) and note what they have in common. That decides the scope (for example: per page or per block, which sizes, which options).
- Check whether the product already does this somewhere else (another builder, a setting, an existing field, or CSS or Jinja the user can already write). If it does, the feature is probably not needed: say so and stop, instead of building a second way to do the same thing.
- Look for near neighbours, not only exact duplicates: an existing block, field, setting or button that does the same job minus one ability (for example plain text vs text that can also show field values). When one exists, the default is to add the missing ability to it instead of shipping a second option next to it. Two near-identical options make users guess which one to pick, and they drift apart in code.
- Judge the demand: one issue with no comments is a weak signal. Weigh it against how many code paths the feature must guard forever (for a permission-like feature, every entry point that renders or sends the output).
- Write down the user stories: "a user does X and sees Y". These are the test plan for step 5.
- Delegate wide searches to a background agent, and verify every file, field or symbol it reports before using it.

## 2. Design small

- Read the whole flow the feature touches: UI, whitelisted methods, controllers, every render or output path (preview, print, PDF, email, API, other renderers). The feature must behave the same on every path a user can reach, or say clearly where it does not.
- Reuse existing controls, components, helpers, tokens and storage. Prefer storing new options where similar options already live over adding DocType fields; add a field only when nothing fits, and then add a patch if existing sites need data.
- Find the middle ground that keeps saved data working. Extend the existing thing so records that do not use the new ability take exactly the old path, and only records that use it take the new one (a check at render or read time). This avoids a new type, a migration patch and a second code path. Before calling it done, prove old records produce identical output on real data (a before/after diff over every existing record that uses it).
- When the person questions an overlap or a name, compare the options side by side (what each does, which input or name fits which job) and say which you would keep and why, before defending the one you already built.
- Pick the UI surface from a moment Desk already has. Name when the user needs the prompt (on load, after save, after submit) and find how Desk handles that moment today before drawing anything new. After save, Desk shows the save toast with next action buttons (`frappe.ui.form.SuccessAction`, `frappe.show_alert(message, seconds, actions)`), not a banner on the form or a dialog. A permanent box on a settings form is the last choice.
- When the person names a screen as the model ("like Sales Invoice"), do that exact action on that screen in the browser, or find the framework code that draws it, before proposing anything. Never answer from a guess of what it shows, and never ask them to confirm a guess.
- Put a setting where its effect lives. An option that changes every page of every print belongs with the page-wide or site-wide settings, not on an unrelated record that happens to be printed alongside it.
- Use the field type made for the data's shape. A list of links to one DocType is a Table MultiSelect over a child DocType with a single Link field (for roles, `Has Role`), not a full Table.
- Validate every new input on the server (types, ranges, allowed characters for anything that reaches HTML, CSS, SQL or a file path).
- Pick what is out of scope and say so; do not build half of a second feature.
- Write down when it is done before you build: a check you can run and pass (a count, a size, a screenshot that shows X), with a tolerance when the target is to match another system (a PDF engine, a browser, another app), because two systems never agree exactly. When the same gap is still open after two attempts and you cannot name one clear cause, stop: commit and push what works, report the remaining gap with numbers, and ask whether it is worth more time.

## 3. Build

- Branch off the latest development branch of the main repo: `git fetch upstream develop` then `git checkout -b <branch> upstream/develop`. `upstream` here is the remote that points at the main repo (for example `frappe/frappe`); check with `git remote -v`, on a fresh bench it is often the only remote and has that name already. Push to your fork. If the user's bench is shared, say which branch it now serves.
- One concern per commit, Conventional Commits, one line (use the pr-description skill when it is installed). No explanatory code comments. Never force-push.
- Follow the repo's AGENTS.md / code_review.md, and the code and Desk UI rules in the frappe-contribute skill. Run `pre-commit run --files ...` before each commit.
- Build assets (`bench build --app <app>`) and restart the server the site runs on after Python or template changes.

## 4. Fixtures

- Work on an existing test site with throwaway records, never on the user's working site unless told. Make a new site only when the change is about install or new sites.
- Create the fixtures with a rerunnable script and delete them at the end.
- Cover variants, not one happy case: every kind of document or format the feature applies to, edge values (empty, very long, many rows, large files), options at their min and max, other settings it interacts with (sizes, orientation, languages, permissions as a normal user).
- Build one realistic showcase fixture with dummy data (`example.com`, made-up names) for the PR demo.

## 5. Prove it

- Check every user story from step 1 on every fixture, through every output path from step 2.
- UI: headless Playwright with a session cookie (no passwords): `bench --site <site> browse --user Administrator --sid` prints a session id, set it as the `sid` cookie. The frappe-debugging skill has the details. Screenshot each state, read the console and failed requests.
- Generated files (PDF, images, exports): produce them through the real endpoint and look at them (render PDF pages to PNG). Measure what can be measured (page size, counts).
- Compare with the base branch where behaviour should not change.
- Run the existing tests of the modules touched. Add a test only when the change is non-trivial logic and the user wants it.

## 6. PR

- Before every push run `gh pr view <n> --json state`; if merged, branch off again and open a new PR. After pushing confirm `headRefOid` matches.
- Title with a Conventional Commits prefix. Body: a demo video (the demo-video skill makes one, when it is installed) or before/after screenshots from the showcase fixture, then 2 or 3 bullets of what a user can now do, plus what is out of scope. GitHub has no API to upload media into a PR body: hand the files to the user, or add them in a browser that is already signed in to GitHub.
- Screenshots are the reviewer's first impression and must be good on their own:
  - Take them with only the showcase fixture in view: delete your own leftover test records or filter the list first, so none appear in pickers, lists or sidebars.
  - Use the records and roles from the issue's own example (for example "Sales User" and a Sales Invoice), not whatever role was handy.
  - Show the whole relevant part of the page with enough context to see where it is, at a normal desktop size. Avoid tight crops and avoid a blank error page with nothing else on it.
  - Open and look at every image before attaching it, and retake it if you would not show it in a product demo.
- Every claim in the body (which paths are covered, what was tested) must be true for the final code. Re-check the body after each fix commit.
- Show the title and body and wait for a yes before opening the PR, unless the user already said to open it. Base it on `develop` of the main repo.

## 7. Report and clean up

- Delete fixtures, stop processes you started, leave the bench on a branch the user knows about.
- Report: PR link, what was tested on which fixtures, screenshots, what is out of scope, anything unverified.
