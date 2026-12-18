About page

session: proof:pr-evidence

## Evidence (author's `kit test-drive`; the Runner's evidence comment is the one that counts)

- feature "greets the user": works [advisory]


## Preflight

- ⬜ Plan and design first: (applied / skipped: reason / waived: reason)
- ⬜ Every correction becomes a check: (applied / skipped: reason / waived: reason)
- ✅ Feature proof with evidence: applied: kit: feature "greets the user" passed on this commit; the evidence is on the PR: evidence [5f7bd50](https://github.com/agent/app/tree/5f7bd503477600acf1e02ca8d6492a25e62fd88f)
- ⬜ Peer review (fresh session): skipped: kit: main's kit-settings has no reviewer rows
- ➖ One-way doors: not used: kit: main has no one-way door rows
- ⬜ No comments: (applied / skipped: reason / waived: reason)
- ⬜ Clean up old patterns: (applied / skipped: reason / waived: reason)
- ➖ Property tests where useful: not used: kit: no property row ran
- ➖ Formal model for hard state machines: not used: kit: no model-check rows (the kit has no such row type yet)
- ✅ Reusable verify driver: applied: kit: the feature rows ran on this commit (1)
- ⬜ Ban what is easy to misuse: (applied / skipped: reason / waived: reason)
- ✅ Keep written rules thin: applied: kit: no prose rules added to AGENTS.md, CLAUDE.md or PREFLIGHT.md
- ⬜ Script the chore: (applied / skipped: reason / waived: reason)

Kit hints for the judgment lines:
- _Clean up old patterns_ — this PR removes no lines
- _Ban what is easy to misuse_ — no new forbid, restrict, no-skip or also-update rows
