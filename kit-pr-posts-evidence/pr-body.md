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

- ⬜ Plan and design first: (applied / skipped: reason / waived: reason)
- ⬜ Every correction becomes a check: (applied / skipped: reason / waived: reason)
- ✅ Feature proof with evidence: applied: kit: feature "greets the user" passed on this commit; the evidence is on the PR: evidence [d5a6c55](https://github.com/agent/app/tree/d5a6c558663129ffc0120e41fb98767415a57291)
- ⬜ Peer review (fresh session): skipped: kit: main's kit-settings has no reviewer rows
- ➖ One-way doors: not used: kit: main has no one-way door rows
- ⬜ No comments: (applied / skipped: reason / waived: reason)
- ⬜ Clean up old patterns: (applied / skipped: reason / waived: reason)
- ➖ Property tests where useful: not used: kit: no property row ran
- ➖ Formal model for hard state machines: not used: kit: no model row ran
- ✅ Reusable verify driver: applied: kit: the feature rows ran on this commit (1)
- ⬜ Ban what is easy to misuse: (applied / skipped: reason / waived: reason)
- ✅ Keep written rules thin: applied: kit: no prose rules added to AGENTS.md, CLAUDE.md or PREFLIGHT.md
- ⬜ Script the chore: (applied / skipped: reason / waived: reason)

Kit hints for the judgment lines:
- _Plan and design first_ — this PR adds no plan in docs/plans/; write one line on the design and why no plan was needed
- _Clean up old patterns_ — this PR removes no lines
- _Ban what is easy to misuse_ — no new forbid, restrict, no-skip or also-update rows
