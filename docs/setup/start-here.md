# Start here: set up the kit

Three roles, often on two machines: the **Owner** (approves on GitHub), the **Runner host** (an always-on Mac or Linux/WSL2 machine that checks and merges), and the **Agent** (its own GitHub account, often on the Runner host as the `kit-agent` user). `kit setup status` shows, at any point, what is done and the next command for what is not.

## What only a person can do

GitHub needs a person for these, so the kit opens the right page and waits. `kit setup` starts by checking that the org and the Agent's account exist, and if not, gives the link and what to pick, then waits for you:

1. Make the GitHub organization (Free plan) and move the repos in ([github-app.md](github-app.md), section 1).
2. Make the Agent's GitHub account (its own email, with 2FA).
3. Click **Create** on the Gatekeeper App, then **Install** (during `kit app create`).
4. Make the Agent's token (during `kit agent setup`, which opens a filled-in token page).
5. Log the reviewer tool in (during `kit reviewer setup`).

## A new Runner host

```sh
curl -fsSL https://github.com/<kit-org>/dev-kit-2/releases/latest/download/install.sh | sh -s -- --role host --repo <org>/<repo> --with-agent --first-host
```

`<kit-org>` is the GitHub org that publishes the kit's releases; `<org>/<repo>` is your own repo, usually in another org. On the org's first Runner host keep `--first-host` (it creates the Gatekeeper App); on another host use `--another-host` instead. Left out, `kit setup` asks.

install.sh downloads from the kit's GitHub releases without signing in, so the kit's release repo must be public (from a private one, download kit.pyz with `gh release download` and run `sudo python3 kit.pyz setup --role host ...` instead). It checks its download against the sha256 it carries, installs the kit at `/usr/local/lib/kit/kit.pyz` with a `kit` command, then runs `kit setup`, which asks before each step:

1. `kit host setup --apply`: OS users, sudo rule, signing key, scheduled jobs (and `kit-agent` with `--with-agent`). On WSL2 it also writes a PowerShell script for the Windows side and prints the one line that runs it.
2. The Gatekeeper App. First host in the org (`--first-host`): `kit app create --org <org>`; after you click Create and Install, the kit finds the installation itself and fills this host's `github` row. Another host: `kit app add-key`; click **Generate a private key** on the page it names, and the kit moves the download to the gatekeeper user (mode 600) and deletes it.
3. `kit host join`: the host's key goes into each repo's `kit.lock` through a PR the Agent opens. Approve it on GitHub. When this host replaces another, `kit host switch <name>` afterwards.
4. `kit host check`.

With your own gh login (as the Owner), once per repo: `kit github protect --repo <org>/<repo> --app-id <id>` shows the ruleset changes (main needs quick-check; only the App and admins bypass), and `--apply` makes them. It never removes a rule. Add `--release-tags` on the kit's own repo.

Peer review: `sudo kit reviewer setup codex --repo <org>/<repo>`.

## The Agent

As the agent OS user (`sudo -iu kit-agent`):

```sh
kit setup --role agent --repo <org>/<repo>
```

It runs `kit agent setup` (the token, saved mode 600 in `~/.config/kit/agent-token`: a token file another user owns or can read stops every kit command that needs it, it no longer falls back to the `gh` login; checked against the `role agent` row; the fork; one main clone per repo in `~/kit-repos/<repo>`, origin = fork, upstream = org repo; PR worktrees go beside it as `<repo>-pr-<branch>`), then `kit watch install --agent codex`. Install Codex and run `codex login` as the agent OS user before enabling the timer. On Linux that turns on linger for the user when it may, or stops and prints the one `sudo loginctl enable-linger` command.

## A new project

In a clone of the project: `kit setup --role project`. It runs `kit install`, which ends with a short tour of the optional features (peer review, the review loop limit, feature proofs, doors, iOS helpers, maintenance bots, auto-merge). Each feature gets one sentence and the kit's guess at whether it fits (agent wake is set up on the agent's machine by `kit setup --role agent`, not in the tour). Each yes becomes a `kit-settings` line in the install PR, which you approve. `kit setup features` repeats the tour any time.

In a repo that already has docs or dev-kit 1.x, run `kit install --dry-run` first: it lists every file it moves, writes, updates or removes, and the git hooks it replaces. Hand-written content is never overwritten: a hand-written `docs/CODE_OVERVIEW.md` becomes `docs/CODE_OVERVIEW_DETAILS.md`, tickets in `docs/backlog/<KIND>/` become one flat folder, the old backlog table is kept in `docs/backlog/archive/`, the 1.x settings files in `docs/archive/dev-kit-1/`, and `KIT_CHECKS` lines become `check` rows. The notes at the end name what still needs a person, such as scripts that call the old kit. New files are written and read back before old ones are removed. Commit first: install stops, changing nothing, when the old `kit/` folder has edits that are not in git, when a symlink or another file is in the way, or when a git-ignored file would be moved into git.

## A new kit release on a Runner host

Jobs follow the kit that `kit.lock` on main pins by themselves. Only the launcher (the sweep, the audit and your own `kit` command) needs a step: `kit host check` always prints where it stands, and

```sh
sudo kit host update-launcher
```

copies the pinned kit from the poll's own clone, checks its sha256 against `kit.lock` and puts it in place. There is no download and no gh. It reads that clone as the gatekeeper user (`sudo -u`), never with git running as root on it. The trust rests on the gatekeeper picking the pin (from main, the gate's certified commits only), as it does for every job and as it did when you pasted the line its `kit host check` printed; the sha256 check against `kit.lock`, which comes from the same clone, catches a damaged copy, not a compromised gatekeeper. A launcher older than this command needs the by-hand line `kit host check` prints, once.
