# src

covers: src/
fingerprint: src/=f264eb88c65e89de897a66f49f52d76078355ebb
last-confirmed: codex-codex-setup-defaults

The kit itself, one package `src/kit`, shipped as one file `kit.pyz` (Python 3.8+, standard library only: the Runner's full check runs the tests on its hosts' 3.8; releases test and build on 3.9).

- `kit/appcmd.py`: `kit app create` by GitHub's App manifest flow, then it waits for the install, finds the installation id as the App itself and fills the host's `github` row; `kit host set-app` (release 2).

- `kit/audit.py`: the permission audit.

- `kit/autocmd.py`: `kit runner nightly/release-run/maintenance/sweep` and `kit stats`; one per-repo loop; each repo's nightly, release run and maintenance run with the kit its main pins on the newest commit the gate let through, the sweep always with the installed launcher.

- `kit/automation.py`: stats, the opt-in auto-merge and its five conditions, door slips from trusted authors only (release 4).

- `kit/certs.py`: stores pass certificates.

- `kit/changelog_cmd.py`: `kit changelog add`.

- `kit/checkcache.py`: `kit check` on an agent's machine reuses a project check's pass on the exact same working tree, kit, tools, tool variables and settings (git-ignored files are not part of the key); never for the Runner, CI, failures or the host's configured Runner users.

- `kit/checks.py`: check levels instant / quick check / full check and the built-in checks; a quick check on the agent's machine hands a `pick=trace` row to `picktests`; the overview check also runs `overview.layout_problems` on the area files a PR changes.

- `kit/cli.py`: entry: command registry, help from each command's own definition (and `argv_of`, a command line rebuilt from parsed args for a hand-over); no command ever shows a traceback.

- `kit/commands.py`: every `kit` command; `kit answer` takes several id and answer pairs, checks them all first, and posts one comment ending with a link to the sign-off box.

- `kit/dashboard.py`: the dark dashboard page, which polls `/status.json`. It shows its kit version; the service starts in the pinned kit and stops when the pin changes, so its service manager restarts it. A strip of queue and host cards sits over side-by-side Open PRs and Logs panes with a draggable splitter. The host card says which Runner host last polled and how long ago: red past five poll intervals, with what to check, and warnings for a poll from a host that is not the active one or a poll time ahead of this clock. Each repo row shows its own poll age and the last poll's checked and merged PRs as counts; a PR that does not merge onto main is counted and shown as needing an update from main, not as failed. On a standby host each repo says the host is not the active Runner: when the status came from the active host's poll (fetched by the standby poll) it names that host and shows its poll age; when it is this host's own old status it says how old it is and which host is active. Both read `updated` and `last_poll.host` from refs/kit/status. Host health (`xcrun simctl`, swap) is looked up in a background thread when `--serve` starts and every 15 s after (a failed lookup shows its error on the card), so `/status.json` answers at once and the card says checking until the first lookup finishes. Log tails read only the last 32 KB of each file and never show the partial line that cut leaves. `kit dashboard` opens it in the browser, serving it first when needed, and always prints the address (reading the service's bookmark with sudo when needed); `--no-open` only prints it, `--print-url` prints only the address, `--remote` opens another machine's dashboard over an ssh tunnel or the tailnet, and the service runs `--serve`. The release 4 repo view lives here too.

- `kit/doors.py`: door rows, one-way or two-way (old word ask-first), with their locked command; the Owner's yes read from the "kit: door requests" issue; which release-tag requests the Gatekeeper may honour (release 3).

- `kit/features.py`: the optional features in one table (what each does, whether it fits this repo, the kit-settings line that turns it on) and the tour `kit install` ends with and `kit setup features` repeats.

- `kit/fixproof.py`: habit 2's fix proof: the PR's changed test files run on main's code and on the PR.

- `kit/friendly.py`: plain-English messages with the exact `sudo ...` command to run.

- `kit/generate.py`: generated files: changelog, backlog index, overview pointers, status line, AGENTS.md block; `fold_overview_notes` turns the docs/overview.d/ notes into each area's `fingerprint:` and `last-confirmed:` lines and deletes them, only when the Runner builds the merge (`fold_notes=True`); local runs keep a branch's notes.

- `kit/github.py`: real GitHub and a fake one for tests that sees everyone's comments like GitHub does; a kit box is the newest comment by the kit's own login whose body starts with its tag, so a comment quoting the tag is never taken for it. It also signs the Gatekeeper App's short-lived JWT (`app_jwt`, with openssl) and finds the Agent's token: `KIT_AGENT_GITHUB_TOKEN`, else the saved token file (`~/.config/kit/agent-token`), which counts only when this user owns it and nobody else can read it; a file that fails that stops the command instead of falling back to the `gh` login.

- `kit/gitutil.py`: thin git wrappers; `as_user` runs every git command in a block as another user (`sudo -n -u`); `working_tree_hash` hashes the working tree through a private temporary index (the overview check and the check cache share it); `path_hashes_now` hashes paths as the folder is now, also outside git (a scratch copy).

- `kit/guard.py`: agent worktrees only.

- `kit/host.py`: reads `/etc/kit/host`.

- `kit/hosts.py`: Runner host registry, one active host.

- `kit/hostsetup.py`: `kit host setup` for macOS, Linux and WSL2; `--with-agent` adds the agent OS user; on WSL2 it writes the Windows side as one PowerShell script.

- `kit/install.py`: `kit install` (with `templates.py` for starting files and `migrate.py` for what the repo already has); kit-todo lists violations as they stand after the install, and a pytest row is added only for real Python tests.

- `kit/installer.py`: install.sh, made per release with its version and sha256 inside: checks the tools and Python 3.8+ (Ubuntu 20.04's, which the Runner hosts run), installs the checked kit.pyz when there is no launcher, adds a `kit` command and starts `kit setup` (an existing launcher too old for `kit setup` gets the update line instead).

- `kit/launcher.py`: the installed launcher: the line `kit host check` always prints (which kit it is, what the repos pin, how old that is), its warning when it is not the kit the repos pin, `kit host update-launcher`'s source (the pinned kit.pyz from the poll's own clone, under the same rules as the install line; an admin reads the state clones as the gatekeeper that owns them, through `gitutil.as_user`) and its install (fresh file, checksum, then a move), and the by-hand curl line (none when the repos disagree).

- `kit/layout.py`: iOS layout rules, ported from 1.x (release 2).

- `kit/lockfile.py`: `kit.lock`: kit checksum and each host's public key.

- `kit/marks.py`: `kit marks`: every mark the kit proves from evidence (an applied Feature proof mark names each feature it proves, so the Runner keeps running the ones the author named); `kit pr` previews it, the Runner writes it into the PR body; it also hints "consider a ... row" when the diff shows a habit's trigger and no row covers it, asks for the design line when the PR adds no plan, and asks why each new prose rule cannot be a check. A feature row new in the PR counts from the author's proof once the Runner has checked it (`author_judged`); otherwise the line says why.

- `kit/migrate.py`: what `kit install` does with content that is already there: tickets, the backlog table, a hand-written overview, an undated changelog and 1.x settings files move, relative links follow, and the rest is named in the notes; it holds the `Plan` that the dry run and the real run share.

- `kit/nocomments.py`: the comment check (tool pragmas are not comments).

- `kit/osusers.py`: the only place that looks up OS users, their homes and admin rights; `KIT_FAKE_OS_USERS` replaces the machine's answers in kit's own tests, and kit refuses that file unless the user running kit owns it and nobody else can write it; every fake user record is checked when the file is read and needs a whole-number uid and gid and a home.

- `kit/overview.py`: code-overview freshness: `kit overview confirm` writes a per-branch note in docs/overview.d/; an area is fresh when a note or (older PRs) its own fingerprint line matches the PR head; the bullet layout check; `kit overview migrate` moves a branch made before notes onto them.

- `kit/picktests.py`: picked tests for a `pick=trace` check row on the agent's machine. `kit check` runs the test command with the trace hook first on PYTHONPATH and keeps a per-test map in the check cache folder of what each test ran, loaded, read and listed; the next run diffs the working tree against the map's last pass and runs only the tests tied to the edits, plus failed and not fully traced tests. Anything unsure runs every test; a picked pass is never cached; the Runner, CI and the scheduler never pick. The limits are in the module docstring and `docs/plans/picked-tests.md`.

- `kit/pinchain.py`: which commit's `kit.lock` a host follows: the newest on main the gate let through (the merge a pass certificate names, with keys and Owner from the previous followed commit, or an Owner override), cached per repo; a cache that is not a JSON object starts over.

- `kit/prcmd.py`: `kit pr` (`--feature` test-drives a feature the PR fixes or adds and names it in the Feature proof mark); refuses a branch with no commits before making any commit, titles a new PR from the first line of `--summary` or else its first commit (`--title` renames an open PR; an update without `--summary` keeps the PR's summary line, and the sign-off link line above it), and its own changelog and overview commits name the Agent; writes this branch's overview note for each area whose text it edited; `open_or_update` is the one step that opens every PR the kit makes, refusing an incomplete preflight list, and a PR the kit opens for itself (`kit upgrade`) may change only kit.pyz and kit.lock; after a fresh `kit test-drive` it pushes the author's evidence ref to the fork and keeps one `kit:author-evidence` comment.

- `kit/preflight.py`: the PR body's sign-off link line, habit marks (read only from the PR body's preflight section), sign-off box (with a plain "Peer review: N rounds" line, never a tick box; optional `override` and `info` lines never hold the merge).

- `kit/proofcmd.py`: `kit test-drive` (touched features by default, `--all` for every one), `kit verify`, `kit flaky`, `kit report tests`, `kit report hotspots`, `kit ios ...` (release 2).

- `kit/proofs.py`: feature, property and model rows, retry once, required or advisory, evidence collection, the PR comment with text evidence shown as its last lines, and `publish_evidence`: the one step that writes `refs/kit/evidence/pr-<n>` for the Runner and for `kit pr` (release 2); a PR runs and shows only the features it touches (a new or changed row, a changed proof script, or a changed helper beside it) or names in its Feature proof mark, while the nightly and release runs drive every feature and count toward graduation. For a feature row new in the PR, `new_feature_rows` and `judge_author_proofs` judge the author's posted test-drive (the `kit:author-summary` line in the author-evidence comment) without running it.

- `kit/queues.py`: machine-wide express / standard / heavy queues; standard and heavy slots are sized per host (cores, else the host config's `queue <name> slots=N` row, else `KIT_QUEUE_<NAME>_SLOTS`). A run's status record is left out once its pid is gone, or when `ps` says the process holding that pid started after the record was written (the run died and the pid came back).

- `kit/review.py`: reviewer rows, fresh-session check, trust bound to command and version, last-line verdict, skip agreement notes, `ACCEPT:`/`REJECT:` answers to the agent's defer and won't-fix answers, per-row timeout, merge rule with `option owner-only-review-tools` trusted tools for owner-only files (default 1), where a tool's `changes` verdict turns into approval once every blocker that tool raised is cleared (release 3); `option review-guide <path>` checks (a plain repo path; the file exists and no part of its path is a symlink, from the settings check) and the packet's `guide.md` with the prompt lines that name it. The prompt asks the reviewer to check that a new feature row's proof really exercises the feature. `skip-review in=` rows: a PR whose every changed file (kit bookkeeping left out, owner-only files and the review guide never) is in scope gets no review, the review gate does not hold it and the sign-off box says so (`review_skip`, `render_skipped`, `skipped_sign_off_line`).

- `kit/reviewcmd.py`: `kit door`, `kit peer-review` (release 3).

- `kit/roller.py`: rolls the changelog when it grows too big.

- `kit/rules.py`: forbid, restrict, also-update, no-skip over `git grep`; `TOOL_PRAGMA` names the type-checker, linter and build pragmas that the comment check does not count.

- `kit/runas.py`: runs the full check as the runner user, with `KIT_CPUS` set to its share of the cores; `runas.shared_dir` makes folders under /tmp that the runner and reviewer users can read.

- `kit/runner.py`: the gate: hand-over to the kit `kit.lock` pins on the newest commit the gate let through (one hand-over at most, run as a child so `--all` reaches every repo; poll, nightly, release run, maintenance, dashboard; not the sweep or the audit; checksum-checked), poll (each PR checked in its own `runner poll --pr N` process, as many at once as heavy slots; the shared clone's git writes go one at a time under `Workspace.git_lock`; a standby host only fetches the active host's refs/kit/status), release tags after the Owner's yes for the release-tag door, supervise the full check as the runner user via `runas.py`, sign with `signer.py`, store `certs.py`, peer review (with every `kit answer` line the Agent posted; the project's review guide read from the target tip, never the PR head, or a note on the review comment when it is missing there; again on the same head after defer or won't-fix answers; a re-test when a trusted tool's version changed), the Owner's per-head peer review override line, the sign-off box and the link to it atop the PR body, merge, auto-revert.

- `kit/scheduled.py`: nightly run (it prints the hotspots report; also the Gatekeeper PR that files kept reviewer notes in the backlog), release run, maintenance bots; each opens a PR or a report and merges nothing (release 4).

- `kit/secretguard.py`: block and scrub secrets.

- `kit/settings.py`: parses `kit-settings`/`kit-todo`.

- `kit/setupcmd.py`: `kit setup status` (each piece on this machine, its repos and GitHub: ok, missing or unknown, with the next command), `kit setup` (first it checks that the org and the Agent's account exist and says how to make them, then the steps for a host, agent or project, each run after a yes), `kit setup features`, `kit agent setup` (token saved 600, fork, one main clone with upstream and a credential helper that reads the token file), `kit lock add-host`, `kit host join` (the host key PR from a worktree beside the Agent's main clone), `kit reviewer setup`, `kit app add-key` and `kit github protect` (rulesets only ever gain: the App on bypass, quick-check required).

- `kit/signer.py`: signs certificates.

- `kit/sweep.py`: the hotspots report over all of the code: parsers, text round trips and state machines (Python by `ast`, other languages by name), and which `property` row (or, for a state machine, `model` row) covers each.

- `kit/templates.py`: starting files for `kit install`.

- `kit/tofix.py`: the To fix list (and `parse_line`, which reads only the parts of a list line the kit writes; `open_ids`, the items still owed, a rejected one with a short hash of its answer and reason so each new rejection wakes the agent again; `settling_pairs`, the defer and won't-fix answers to counting reviews that key a re-review (from the items plus ids the stored reviews already saw answered, never the rendered list); reviewer ACCEPT/REJECT of defer and won't-fix answers, each only for the answer that review saw and from the tool that raised the item, after `option answer-quiet-seconds`, a rejected answer kept on the line; `blockers_cleared`, per tool; the Owner's `owner-override:` reason posted after the Runner first saw the head; notes never owed, unanswered notes kept for the backlog): failed checks, tagged reviewer findings and the Owner's comments, the agent's answers, the Owner's ticks, the round limit, the merge gate; reviewer items stay while a new head has no review (its check failed). The Owner's `request-review` comment (`review_requested`) is not an item; it gives a PR `skip-review` would exempt the usual review (`runner.with_review_request`).

- `kit/trace_hook.py`: the picked-tests trace hook, copied into the hook folder as `kit_trace.py` and loaded by every traced Python: it records the functions a test ran, the files it opened and the folders it listed (not those the import system or traceback code lists), writes them when the process exits, execs, forks or gets SIGTERM, leaves a marker for a process that never does, and flags a Python child (also through `sh` or `env`) whose environment would not load it.

- `kit/trace_site.py`: the `sitecustomize.py` copied beside the hook, which starts it in every traced Python.

- `kit/upgrade.py`: `kit upgrade`.

- `kit/watch.py`: `kit pr --watch` and the scheduled `kit watch`: it reads only the Gatekeeper's To fix comment, uses Codex by default in new setup (Claude and custom commands remain options), starts one agent session per new set of open items (a new head or a new Owner comment), skips a PR with a live session, a live watch or another host's fresh claim, caps sessions at once; `kit watch session` runs one in a worktree of the PR's branch with the PR in its environment, a claim comment (open ids in words, a rejected answer marked), a time limit and a log; `kit watch install` writes the systemd user timer or launchd agent (on Linux it finds the user bus, turns linger on when it may, and otherwise stops with the admin's command; a failed systemctl stops the install); `kit watch status`.
