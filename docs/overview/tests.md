# tests

covers: tests/
fingerprint: tests/=69aa50f8a88a75581e990fca32973ef216cef7e7
last-confirmed: codex-codex-setup-defaults

Run them with `cd tests && python3 run_tests.py`: every test in parallel (`KIT_CPUS` workers, else one per core), longest first by the last run's times in the git-ignored `tests/.test-times.json`. Most tests drive the real kit.pyz in a sandbox; small unit cases (such as `LayoutTest`, `FoldTest` and `NotesPropertyTest` in `test_overview_notes.py`) import `kit` directly.

- `harness.py`: builds a sandbox per test: a fake GitHub (bare repos with a pre-receive hook that plays the ruleset and write access), the Owner's and the Agent's clones, and one or two Runner host configs with their own signing keys. The sandbox host config names users no real account has and the sandbox's kit gets none of the outer run's `KIT_*` variables and one heavy slot (a test that needs more passes `KIT_QUEUE_HEAVY_SLOTS`), so the suite gives the same result when the Runner's own user runs it (only `KIT_TRACE_DIR` and `KIT_TRACE_TEST` pass through, so picked tests learn what the sandbox's kit runs; `harness.outer_env` does the same for tests that start a kit outside a sandbox, and `harness.python_path` keeps the hook on a PYTHONPATH such a test sets; both come from `trace_env.py`); a test that needs OS users or admin rights takes them from `harness.fake_os_users` (only those users exist, admin only when asked), so it passes the same on the Mac, the ThinkPad, CI and cloud sessions; `harness.other_owner_bin` gives a git that refuses every repo as one another user owns and a sudo that runs git as the owner; tests that need `sudo -n -u nobody` fail on GitHub Actions and are reported as skipped where that user has no sudo (`require_sudo_nobody`).

- `layout_cases.py`: the ported iOS layout cases used by `test_layout.py`.

- `models/pr_lifecycle.py`: the `runner pr lifecycle` model row: an explicit-state check of the Runner's PR lifecycle over every order of poll, push, approve, tick, answer, merge and main moving on, with the kit's own merge gate and To fix list; prints the shortest trace that breaks an invariant (`--old-carry` shows the Dec 18 bug).

- `old_repo.py`: a made-up iOS repo on dev-kit 1.x, for the install tests and proof.

- `proofs/agent_wakes.py`: the `agent wakes on To fix` feature proof: on a sandbox, an Owner comment on a checked head makes `kit watch` start a stand-in agent in a worktree of the PR's branch with the PR and its To fix list; a rerun starts nothing, a second comment starts a new session, another host's fresh claim holds it back.

- `proofs/check_cache.py`: the `check cache` feature proof: on a sandbox with a 4-second project check, times a cold `kit check`, a re-run on the same code (reuses the pass), a 1-line edit (runs fresh), the edit undone (reuses the pass) and `--no-cache`. It gives kit a fake OS users file, so the Runner's own users, which never use the cache, get the same result.

- `proofs/codex_peer_review.py`: the `Codex peer review` feature proof checks the CLI arguments and JSON parsing with a stand-in executable. The connection test on the Runner verifies the real login separately.

- `proofs/dashboard_open_anywhere.py`: the `dashboard open anywhere` feature proof, using the fakes in `proofs/remote_fakes.py`.

- `proofs/dashboard_split.py`: the `dashboard split layout` feature proof: it serves the dashboard with `--no-open` and drives it in headless Chrome (over `--remote-debugging-pipe`, standard library only) at 1440 and 800 px, saving screenshots to `KIT_EVIDENCE_DIR`; it needs Chrome on the machine that runs it and adds `--no-sandbox` as root.

- `proofs/easy_setup.py`: the `one-command setup` feature proof: install.sh with a fake curl (and a bad sha256), `kit setup status`, `kit setup --role project --yes` twice, then after a new pin `kit host check`'s launcher line, a dry re-run of host setup, and `kit host update-launcher` as an admin reading a clone another user owns as the gatekeeper.

- `proofs/fix_proof.py`: the `fix proof` feature proof: a PR fixes a bug and changes the test that catches it; the Runner runs that test on main and on the PR and writes the habit 2 mark. Runs on the verify driver.

- `proofs/hotspots.py`: the `hotspots report` feature proof, on the verify driver: `kit report hotspots` lists an order parser, a render/read pair and an order status as uncovered, then names the property row that covers them.

- `proofs/install_migrates.py`: the `install migrates` feature proof: `kit install --dry-run`, then `kit install`, on `old_repo.py`; every hand-written line, ticket and link survives and the installed quick check passes.

- `proofs/merge_gate.py`: the `merge gate` feature proof: a trusted reviewer raises a blocker, the Owner approves and the Runner still holds the merge until the Owner ticks it. Runs on the verify driver.

- `proofs/model_row.py`: the `model rows` feature proof, on the verify driver: a project with an order status and a `model` row; the hotspots report names the row and the Runner writes Formal model applied.

- `proofs/overview_merges_cleanly.py`: the `overview merges cleanly` feature proof: runs the two-PR scenario of `test_overview_notes.py` on a sandbox and saves the Runner's poll log, status comments and the resulting fingerprint lines to `KIT_EVIDENCE_DIR`.

- `proofs/parallel_checks.py`: the `parallel full checks` feature proof: two PRs with 3-second checks overlap on a 2-slot host and run one after the other on a 1-slot host (helpers in `test_parallel_runner.py`).

- `proofs/picked_tests.py`: the `picked tests` feature proof: a toy repo with a `pick=trace` tests row and a copy of `run_tests.py`; after the first run each `kit check` logs which tests really ran: an edit inside a function runs only its callers (also through a subprocess), an edit outside functions runs the file's tests, a docs edit runs its suite's `tests=`, a new test runs alone, a failing test reruns until it passes, a runner change and `--all-tests` run all.

- `proofs/pr_evidence.py`: the `kit pr posts evidence` feature proof: runs `kit test-drive` and `kit pr` against the fake GitHub and keeps the output, the comment, the PR body and the evidence ref as text.

- `proofs/release_door.py`: the `release-door` feature proof: in a scratch repo with a fake GitHub, release-N is tagged only after the Owner's yes, and only once per yes.

- `proofs/remote_fakes.py`: fake ssh, sudo, tailscale and browser for `test_dashboard_remote.py` and the `dashboard open anywhere` proof.

- `proofs/review_guide.py`: the `review guide` feature proof: the stand-in reviewer gets main's guide as guide.md even when the PR rewrites it, and `kit check` names a missing guide file.

- `proofs/review_items_survive.py`: the `review items survive a failed check` feature proof, on the verify driver: a reviewer raises two items, the next push breaks the tests, and the To fix list keeps both beside the failed check.

- `proofs/review_loop.py`: the `review loop` feature proof: a reviewer blocker and an Owner comment reach the agent (a stranger's comment is ignored), the agent answers with `kit answer`, `kit pr --watch` wakes, and the round limit stops the loop; the answer comment and the PR body link to the sign-off box.

- `proofs/reviewer_agreement.py`: the `reviewer agreement` feature proof: a declined blocker accepted on a re-review of the same head merges with the Owner's approval; a changes verdict with nothing to answer merges after the Owner's override tick and reason.

- `proofs/scripted_marks.py`: the `scripted marks` feature proof: the kit sets the marks it can prove, the agent types over one, and the Runner writes it back and keeps the sign-off box in step. Runs on the verify driver.

- `proofs/skip_review.py`: the `skip review` feature proof: with `skip-review in=app/experiments/`, a PR inside it merges on the Owner's approval with no review while a trusted reviewer would block, and a PR with a file outside it is held.

- `props/pr_body_marks.py`: the `pr body marks` property row: marks the kit writes read back on the new and old habit lists, and a mark pasted or quoted outside the preflight section never adds a mark or a sign-off line.

- `props/prop.py`: the property rows' shared runner: seed and case count from `KIT_SEED`/`KIT_RUNS`, the reproduce line first, the failing case's number.

- `props/settings_rows.py`: the `settings rows` property row: rows with any words round-trip through `settings.parse_rows`, and any line reads or fails as a plain kit error naming the line.

- `props/sign_off_box.py`: the `sign-off box` property row: one box per PR, listing what the body asks for, ticked only by the Owner's own edits, in any order of edits.

- `props/to_fix_list.py`: the `to fix list` property row: items, ids and Owner ticks survive render and the readers, and a failed check keeps the reviewer items.

- `run_tests.py`: the parallel test runner the `tests` check uses; one combined report and a nonzero exit on any failure. With `KIT_PICK_FILE` from `kit check` it runs only the picked tests and any test the kit does not know yet, and wraps each test in `kit_trace.begin` and `end` when the kit's trace hook is loaded.

- `test_agent_wake.py`: the scheduled watcher: open item ids (never decided by words in an item's own text; generated texts parse back), the re-review key (ids and answers only), per-tool blocker clearing, an override reason only from after the head, claim host names that read back, a new Owner comment on the same head starts a new session and the same items never two, a stopped loop starts nothing, claims from other hosts (fresh, stale, done) and this host, the session cap; a session's input, environment, claims, time limit and broken claim; the branch worktree; the Claude allowlist, the scoped Codex command and login check, and the systemd and launchd schedules; `kit pr --title` lives in `test_kit_made_prs.py`; the evidence comment after a check with no proofs; the Runner's re-test after a tool's version changes; on a sandbox, the reviewer accepting a won't-fix (and its changes verdict no longer blocking, with no further review or round after later polls or an Owner tick), a rejected defer open again with its backlog item filed (no further review until a new answer, which is reviewed and accepted; none at all once the loop stops), another tool's ACCEPT not counting, a re-review waiting for the agent to go quiet, and the Owner's per-head override with a reason; a notes-only review waking nobody, unanswered notes kept at merge and filed by the nightly run's Gatekeeper PR.

- `test_answers_comment.py`: one `kit answer` call with two answers posts one comment that ends with the sign-off box link, both answers reach the To fix list, bad pairs are refused before anything is posted, and the PR body starts with the sign-off link, kept once by `kit pr`, moved back to the top when other text is put above it, and added to the body as it is when the Runner writes it, not as the poll read it.

- `test_app.py`: the App manifest flow against a fake GitHub, and finding the install afterwards with a real RSA key made at run time.

- `test_author_evidence.py`: `kit pr` publishes the author's test-drive evidence (ref on the fork, one comment, text excerpts, stale and failed-push cases, unsafe files kept out).

- `test_automation.py`: release 4's "done when" (scheduled runs merge nothing; auto-merge conditions, opt-in, outsider door lines ignored, the merge gate) and the repo view, plus the state.json lock (no lost updates).

- `test_certified_pin.py`: hosts follow only a kit the gate let through: an uncertified matching kit.pyz/kit.lock pair is not followed (and the log says so), a certified pin change and an Owner override are, a certified merge on an uncertified pin does not adopt it, a swapped host key cannot vouch, the followed commit is cached.

- `test_checkcache.py`: the check cache: the key (the kit's code hashed once per process), who never uses it, a check keyed on the tree left by the check before it, reuse on the same tree, fresh runs after an edit, a new file or a mode change, failures and tree-changing checks never saved, `cache=no`, corrupt entries, the private folder, the real index untouched. The sandbox runs use a fake OS users file, so the result does not depend on which user runs the tests.

- `test_comment_upsert.py`: checks that an Agent comment quoting the sign-off tag gets no new box per poll, the box matching rules against a stubbed real GitHub, and the dedupe script's selection.

- `test_concurrent_builds.py`: twelve builds of one kit.pyz at once all succeed with one checksum and leave no temp file (forked test workers on Linux share `harness.BUILD_DIR`).

- `test_dashboard.py`: the dashboard's pages and its live server. It renders the cards and the split layout. The host card shows the Runner's last-poll line: green, red when stale, none yet, a poll from a host that is not the active one, or a poll time ahead of this clock; each repo shows its poll age. It checks the standby note, both for this host's own old status and for the active host's fetched one, and that checked and merged show as counts with merge conflicts as needing an update from main. Host health is looked up in the background: with a fake `xcrun` that sleeps 20 s, `/status.json` still answers in under a second and the card says checking; a failed lookup shows its error instead of checking. The 150-line log tails read only the last 32 KB of a big log, never show the partial line a cut leaves, keep the whole line when the cut lands on a line start, and show the end of one endless line. `--no-open` never starts a browser (a fake `BROWSER` script leaves a marker). It drives a live dashboard, and a Runner poll rewrites the poll time it reads.

- `test_dashboard_remote.py`: covers the sudo fallback, `--print-url`, `--remote` and `--via-tailscale` with the fakes in `proofs/remote_fakes.py`.

- `test_doors_review.py`: release 3's "done when" (doors, authoring-session review rejected, hung reviewer, skip agreement).

- `test_easy_setup.py`: `kit host update-launcher` from the poll's clone (checksum, no link followed; an admin reads a clone another user owns as that user, with `harness.other_owner_bin`'s stand-in git and sudo; a non-admin is told it needs sudo first) and `kit host check`'s launcher line; `kit watch install`'s user bus and loud failure; `kit setup status`; a missing org or agent account gets the steps to make it, kit-settings that cannot be read (a private repo) asks for nothing; the guided `kit setup` loop (role guess, dry run, done steps skipped, a no, a failed step's exit code, a host re-run under sudo, agent steps need a repo and skip when done, the launcher step skipped with its reason while pins are unknown or the pinned kit has no `kit setup`, `kit install --yes` putting the tour's rows in the install commit; the host key and App steps say why they do not apply or must wait, and whether this is the org's first host is asked once); a missing account only on an HTTP 404; `setup status --offline` asks GitHub nothing; a feature with no on state is not listed as off; `gitutil.as_user` stays in its thread; `find_installation` times out by the clock; host steps already done are skipped; an App key that cannot sign fails at once; the feature tour writes each row once; `kit lock add-host`; rulesets that only gain; install.sh refuses a bad download and a Python older than 3.8, and leaves a launcher alone; `kit lock add-host` stays off a feature branch; the credential helper under a home with spaces; `kit watch install`'s notes; the agent's token file, fork and clone; `--with-agent` and the WSL2 Windows script; the App key download.

- `test_errors.py`: runs every command where it cannot work (no repo, unreadable host config, another user's files, a taken dashboard port) and fails on any Python traceback; it also covers the error layer (scrubbed messages, last-error.log, a kit bug's trace on a non-terminal stderr, the gatekeeper-only retry hint).

- `test_fix_proof.py`: the fix proof (a changed test that fails on main and passes on the PR; helpers go on main with the tests; a proof error never blocks the certificate).

- `test_gate.py`: release 1's "done when" tests, and that `kit pr` titles a new PR from the first line of its summary or else its first commit, keeps that title on a rerun, refuses a branch with no commits with or without `--summary` or `--title` and leaves no commit behind, and makes its changelog and overview commits as the Agent even when the clone's git config and the GIT_AUTHOR/GIT_COMMITTER env name someone else.

- `test_help.py`: the help-text rule.

- `test_hosts.py`: the two-host switch, and a standby host that takes no PR but fetches the active host's status with its PR list.

- `test_hostsetup.py`: host setup.

- `test_install.py`: installing on an existing repo.

- `test_install_migrates.py`: `kit install` on `old_repo.py` and other layouts: the overview, tickets, old table, changelog and settings files moved or kept, links that follow, kit-todo and check rows, what stops an install, a second install, the changelog fold with several entries on one date, and `allow=` on a forbid row.

- `test_kit_made_prs.py`: every PR the kit opens (upgrade, revert, scheduled run) has a complete preflight list and goes through `prcmd.open_or_update`, and `kit upgrade` refuses a branch that changes more than kit.pyz and kit.lock.

- `test_layout.py`: the ported layout cases.

- `test_marks.py`: scripted marks: the 13 habits and old 14-line lists, "not used", each mark rule, the "consider a row" hints, the comment check, the Runner writing its lines back and keeping the sign-off box current, and the review round count in the box and the Peer review mark.

- `test_merge_gate.py`: the To fix merge gate (Owner items, trusted blockers, the Owner's tick override, an Owner comment after approval still holds the merge).

- `test_model_rows.py`: the `model` row kind, the Formal model mark it earns, model rows in the hotspots report, and the lifecycle model holding, with each invariant breaking when the kit helper or model rule it rests on is dropped.

- `test_new_feature_proof.py`: the Runner judges the author's posted proof of a feature row new in the PR without running it: the author-summary line, each way a run does not count, the Feature proof mark and its skip reason, the reviewer prompt, and a sandbox PR adding a row (fresh run applied, stale run skipped).

- `test_osusers.py`: fails if any module asks the machine for OS users directly (`import pwd`, `from pwd import ...`, `os.geteuid`, `from os import geteuid`), and checks that a fake file owned by someone else or writable by others is refused; a broken record (null, a number, a text or negative uid, an empty home) or a file of the wrong shape is a plain error for every lookup; `harness.fake_os_users` writes it mode 600 whatever the umask.

- `test_overview_notes.py`: overview notes: two PRs that both change the code and the overview both merge with no new push, a PR without a note fails, a stale note fails until the author confirms again, a branch holding a fresh note passes the local quick-check and keeps its note, a note for a missing area fails, a legacy fresh fingerprint line still passes, `kit overview migrate` moves a conflicting legacy branch onto notes writes no note for an area the branch never confirmed and saves text edits it cannot fold, the Runner checks the layout of area text the PR changed; the bullet layout check (including this repo's own area files) and the fold step, in and outside git, against the real tree hash; round-trip property cases for fingerprint values, note names and a repeated fold.

- `test_parallel_runner.py`: heavy and standard slots from the cores, the host config row and the env, and from the cores when the host config is missing or unreadable; `KIT_CPUS` in the runner user's environment; the dashboard's "N at a time"; `Workspace.git_lock` keeps another process out and nests in one; two PRs checked at once on a 2-slot host and each once; when both pass at once one merges and the other waits and is checked again; a PR another run holds is left alone; a crashed PR check is reported and the poll exits nonzero; `runner poll --all` reaches every repo after handing over to the pinned kit; `run_tests.py` reports failures, errors and a module's import error and exits nonzero.

- `test_picktests.py`: picked tests: which function owns a line (decorators and signatures belong to the scope around them), edits from a real git diff, the run-everything triggers, traced names mapped to repo paths (zipapp paths too), picking by function, file, suite and earlier failure, the map's base moving only on a known outcome, the real hook in child processes (exit, SIGTERM, exec and a fork-based multiprocessing child write the trace; SIGKILL and os._exit leave a marker that keeps the test picked), the check cache keeping a full traced pass and never a picked one, the hook folder made private under a umask of 002 and refused under another owner or a folder anyone can write, a removed `-- ` line never read as a diff header, module-level code added in a hunk that starts in a function, a test file tied to the modules it imports, a Python child started without the trace variables, with a PYTHONPATH that drops the hook or through `sh`, a listed folder in the trace (but not the folders the import system or traceback code lists) and a file added to it picking its tests, a Python file read as text in the trace and picking its test for any edit, a map kit cannot save being a note, a pick file kit cannot write leaving no trace folder, a check given its own runner never picking, a function run while a module is imported marked as import-time and an edit to it picking every test tied to its file, a deleted test file not running everything, a failure another check saved meanwhile kept, a refused or unwritable hook folder turning picking off, a runner that raises leaving no trace folder, who never picks, a full check never picking, and `run_tests.py` running picked and unknown tests.

- `test_pinned_kit.py`: the scheduled jobs (but the sweep and the audit) and the dashboard service run with the kit main pins, up or down, with no install; a checksum mismatch refuses (the dashboard keeps serving its own kit); the dashboard exits 75 on a new pin and its service restarts on any exit; several repos where some hand over and some fail; the install line run for real (fresh folder, checksum before and after; generated kit.lock values never run as shell); a kit without the certified-pin rule (built from this checkout with the capability taken out, so no git history is needed) is never handed over to; the pin watcher survives an error; every command's line (and every kind of option) rebuilt from its parsed args parses back the same; the sweep and the audit never follow a pin; a changed cached judge is written again, and many writers at once never leave a partial one.

- `test_pr_body_login.py`: the PR body shows plain marks the preflight check still reads, and the Agent's login comes from its own token.

- `test_proof_safety.py`: release 2 review fixes: multi-line secrets scrubbed whole, safe evidence files only, capped proof history, a failed evidence push keeps the verdict.

- `test_proof_scope.py`: which proofs a PR runs: only touched features (path spellings, `-m` modules, helpers beside a proof, property rows, round-trip cases over path spellings); an untouched required feature is skipped on the PR and caught by the nightly run; a named feature runs, an unknown name fails, an applied mark naming nothing fails preflight, `kit pr --feature`, a row main changed after the branch point, scheduled runs counted once per commit; new rows named, not run; `kit test-drive --all`; the release run drives every feature and counts toward graduation.

- `test_proofs.py`: release 2's "done when" (planted bug in a required feature) and the proof rules.

- `test_queue_ghosts.py`: a queue record whose pid came back as a newer process is left out; `ps` etime shapes are read, and an unknown age keeps the record.

- `test_release_door.py`: the release door's "done when" (two-way rename, which tag requests the Gatekeeper honours).

- `test_review_guide.py`: `option review-guide`: guide.md scrubbed and capped, the prompt names it only when present, bad paths and a missing file fail the settings check, a guide path that names a folder or symlink on main counts as missing, a symlinked guide fails the settings check, the reviewer gets main's guide when a PR rewrites it, and a PR that adds a missing guide is reviewed without it with a note.

- `test_review_hardening.py`: release 3's unit cases (yes rules, verdict parser, trust, process-group timeout, both-way host check, Agent token, /tmp drop folders, launchd log path).

- `test_review_loop.py`: the review loop (findings, Owner comments only, answers, ticks, `kit pr --watch` reading only the Gatekeeper's list, the scheduled watcher, the round limit).

- `test_rules.py`: small rule cases.

- `test_skip_review.py`: `skip-review` rows: which changes skip review (bookkeeping left out, owner-only files and refused rows never), how deep a scope reaches, moves and deletions from outside it, the settings check (the review guide too), the merge rule, the not-used mark and sign-off line, and in a sandbox a skipped PR merging while a mixed one and a self-exempting one are reviewed, a mixed PR that drops its outside file losing the earlier blocker and merging, and a row the Owner adds on the target taking effect for an open PR, and the Owner's `request-review` comment bringing the review back.

- `test_skipped_marks.py`: marks read only from the preflight section, a failed check keeping the review items (the Dec 18 case), the hotspots sweep, the verify driver's scenarios, and each property row on a fixed seed.

- `trace_env.py`: how a test builds a child environment picked tests still trace (`outer_env`, `python_path`, `trace_variables`), with no side effects, so the remote fakes, which also run as programs, use it too.

- `verify.py`: the reusable verify driver: `Drive` runs a scenario on the harness Sandbox and writes the user's log; `verify.py list` names the proofs built on it.

- `verify.sh`: runs `verify.py`; the `verify` row names it, so `kit verify -- <scenario>` reaches the driver.
