Greet users and correct the trajectory

## ELI10

Returning users see a greeting. The app also shows how a ball falls over time.

## Technical details

The greeting comes from `app/main.py`.

session: proof:pr-evidence

## Testing and evidence

Runner results pending. <!-- kit:runner-results -->

[View the author's test output and files](https://github.com/org/app/pull/1#issuecomment-2) <!-- kit:author-result -->

- feature "greets the user": works [advisory] <!-- kit:author-result -->
- feature "predicts flight": works <!-- kit:author-result -->


## Preflight

- ✅ Feature proof with evidence: applied: kit: feature "greets the user", feature "predicts flight" passed on this commit; the evidence is on the PR: evidence [dac8f62](https://github.com/agent/app/tree/dac8f622ac28cda9f02679814ca99e07571e082e)
- ⬜ Peer review (fresh session): pending: the Runner reviews this commit in a fresh session after its full check passes
- ➖ One-way doors: not used: kit: main has no one-way door rows
- ✅ No comments: applied: kit: the comment check found no new comments
- ➖ Property tests where useful: not used: kit: no property row ran
- ➖ Formal model for hard state machines: not used: kit: no model row ran
- ✅ Reusable verify driver: applied: kit: the feature rows ran on this commit (2)
- ✅ Keep written rules thin: applied: kit: no prose rules added to AGENTS.md, CLAUDE.md or PREFLIGHT.md
