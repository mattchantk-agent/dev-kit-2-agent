Add an About page

## ELI10

Visitors used to have to ask us what the app does. Now they can read the About page.

## Technical details

The page reads `app/about.txt`.

session: proof:pr-evidence

## Testing and evidence

Runner results pending. <!-- kit:runner-results -->

[View the author's test output and files](https://github.com/org/app/pull/1#issuecomment-2) <!-- kit:author-result -->

- feature "greets the user": works [advisory] <!-- kit:author-result -->


## Preflight

- ✅ Feature proof with evidence: applied: kit: feature "greets the user" passed on this commit; the evidence is on the PR: evidence [7d25bce](https://github.com/agent/app/tree/7d25bce2f4f924d837ec3e2c389211cdef2cf55f)
- ⬜ Peer review (fresh session): skipped: kit: main's kit-settings has no reviewer rows
- ➖ One-way doors: not used: kit: main has no one-way door rows
- ✅ No comments: applied: kit: the comment check found no new comments
- ➖ Property tests where useful: not used: kit: no property row ran
- ➖ Formal model for hard state machines: not used: kit: no model row ran
- ✅ Reusable verify driver: applied: kit: the feature rows ran on this commit (1)
- ✅ Keep written rules thin: applied: kit: no prose rules added to AGENTS.md, CLAUDE.md or PREFLIGHT.md
