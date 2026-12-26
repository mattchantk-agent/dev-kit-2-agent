# kit install moves what a repo already has, and never overwrites it

Asked by the Owner on Dec 26, 2026: "installer should migrate rather than overwrite". A test install of release-11 on a dev-kit 1.x app lost its system design doc and its backlog table.

## What went wrong (each reproduced on release-11)

- A hand-written `docs/CODE_OVERVIEW.md` was overwritten, with no copy.
- `docs/BACKLOG.md` was emptied when `docs/backlog/` existed, and tickets in `docs/backlog/<KIND>/` never reached the index.
- `kit-todo` listed files in `kit/` that the same install deletes.
- The iOS rule against `xcodebuild ` also flagged `kit ios xcodebuild --`, the call it recommends. The simctl rule does not have this problem.
- Any `tests/` folder got a pytest row.
- `kit.ios.env` was left behind, and `kit.env` was deleted with no copy.
- Found on the way: the first changelog fold after an install kept only the last of several entries with the same date.

## Change

- `kit/migrate.py` plans every move; the dry run prints the same plan the real run applies.
- Overview: kept as `docs/CODE_OVERVIEW_DETAILS.md`, linked from the generated index and free to edit.
- Backlog: `docs/backlog/<KIND>/<CODE>.md` becomes `docs/backlog/<CODE>-<slug>.md` with the table row's owner, impact, effort and order as fields. A row with no file becomes a ticket. The old table is kept in `docs/backlog/archive/legacy-backlog.md`. Files that share a code, and files with no code, stay put and are named; install never picks one.
- Changelog: dated entries stay, and the fold keeps every entry. A changelog with no dated entries is kept in `docs/changelog/before-kit-2.md` and linked.
- Relative links in every tracked Markdown file follow what moved.
- 1.x settings: `KIT_CHECKS` lines become `check` rows (heavy queue in an Xcode repo, so they run on the Runner). The files are kept in `docs/archive/dev-kit-1/`. An untracked one stays where it is.
- `kit-todo` lists only violations that are left after the install, at their new path. A second install keeps the rows and deadline already there.
- `forbid` rows take `allow="text,text"`. The iOS xcodebuild row uses it for the two ways to call `kit ios xcodebuild`.
- A pytest row needs real Python test files.
- Install stops, changing nothing, when the old `kit/` folder has work that is not in git, when a new path is git-ignored or blocked by another file, or when text from a git-ignored file would get into git. Nothing in an untracked settings file is copied.
- New files are written and read back before old ones are removed, so a write that fails loses nothing.
- A settings file with edits that are not in git stops the install. Every file is replaced in one step.
- Links in code blocks and code spans are examples and stay as written.
- An old generated index is kept, but its rows never become tickets: a missing ticket there was deleted.
- `docs/backlog/new-*.md` files get their numbers in the plan, so links follow them. The generator then only rebuilds the indexes; `changelog.d/` files and long docs stay as they are until the next merge.
- The old `kit/` folder is deleted only when it has a 1.x version, a `tools` folder and a 1.x settings file beside it; otherwise it stays and is named.
- Hooks are replaced only in the repo's own hooks folder; a shared one stops the install.
- Nothing is read or written through a symlink; install stops and names it.
- An index is replaced only when it is exactly what the kit generates from the repo; otherwise it is kept like a hand-written one.
- A link to a section follows its heading. When `kit-settings` is there already, `KIT_CHECKS` lines it does not run are named in the notes.
- The notes name every file that still mentions the old kit.

A repo already on 2.0 with the old iOS row adds `allow="kit ios xcodebuild ,kit.pyz ios xcodebuild "` to it by hand, once its pinned kit has this change.

## Not in this change

New commands for TestFlight, phone installs or a release gate; running the quick check on a Mac; skipping iOS builds on docs-only PRs; an approval a cloud agent cannot give.

## Feature proof (owner-only row, needs the Owner's yes)

`feature "install migrates" proof="python3 tests/proofs/install_migrates.py" suite=src`.

## Done when

`tests/test_install_migrates.py` passes.
