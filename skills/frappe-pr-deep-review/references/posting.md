# Posting a review

Default is report-only: hand back the frappe-pr-review result block plus the reproduction and the screenshot, and stop.

Post only when the user asked for it. Even then, show the exact review first (event, body, every inline comment with its file and line) and wait for a clear yes. A review is public and notifies people, so it is not something to retry blindly: before posting, check that the same review is not already there (`gh api repos/<owner>/<repo>/pulls/<PR>/reviews`).

The review is posted from the account `gh` is signed in as (`gh api user --jq .login`). Say which account that is when you show the draft.

## Text-only review

Take the JSON from frappe-pr-review section 7. Write a file with only `event`, `body` and `comments`. In each comment keep `path`, `line`, `side` and `body`; keep `start_line` only when it is a number. Then:

```sh
gh api repos/<owner>/<repo>/pulls/<PR>/reviews --method POST --input review.json
```

Replies and resolved threads are separate calls:

```sh
gh api repos/<owner>/<repo>/pulls/<PR>/comments/<comment id>/replies --method POST -f body='<reply>'
gh api graphql -f query='mutation($id:ID!){resolveReviewThread(input:{threadId:$id}){thread{isResolved}}}' -f id='<PRRT_... thread id>'
```

Verify it landed: `gh api repos/<owner>/<repo>/pulls/<PR>/reviews` shows the new review with the right state, and `scripts/pr-threads.sh` from frappe-pr-review shows the comments on the right lines.

## Review with a screenshot

GitHub has no public API to upload an image to a comment. An image gets in only through the web editor of a signed-in browser. Two ways:

1. Hand the user the review text and the screenshot path, and ask them to paste both into the review box at `https://github.com/<owner>/<repo>/pull/<PR>/files`. This always works.
2. If you can drive a browser that is already signed in to GitHub as the user, open that page, click `Submit review`, type the body, and paste the image from the clipboard into the comment box. GitHub uploads it and inserts a `user-attachments` URL. On macOS this puts a JPEG on the clipboard: `osascript -e 'set the clipboard to (read (POSIX file "<path>") as JPEG picture)'`. Then choose the review type and submit. Never type a GitHub password or token into a page: if the browser is not signed in, use way 1.

Verify: the latest review in `gh api repos/<owner>/<repo>/pulls/<PR>/reviews` has the expected state and its body contains the `user-attachments/assets/...` URL.
