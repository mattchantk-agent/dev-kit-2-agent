"""Starting files that `kit install` writes when a project lacks them."""

KIT_SETTINGS = """# kit-settings: owner-only. One row per item: `kind name key=value ...`; `#` starts a comment.

# who is who (GitHub logins; the Gatekeeper is the org's GitHub App)
role     owner       github={owner}
role     agent       github={agent}
role     gatekeeper  app=kit-gatekeeper  can-write=main
target   main        check=full-check  approver=owner  signing-role=gatekeeper

# check levels: checks, queue, who may trigger (instant, quick check and full check are built in; add rows to change them)
# level  instant      checks=settings,secrets,rules,comments     queue=express   trigger=any
# level  quick-check  checks=instant,overview,docs,commits,preflight,@standard  queue=standard  trigger=any
# level  full-check   checks=quick-check,@all,proofs             queue=heavy     trigger=runner

# project checks: wrap the existing tests (`suite=` limits the quick check to changes in that suite's folders)
# `kit check` on an agent's machine reuses a pass on the exact same files; add `cache=no` to a check that reads git-ignored files or packages installed outside the repo
# `pick=trace` on a Python test check runs only the tests tied to the edits (`pick-all=` paths run them all); its test runner must follow docs/setup/picked-tests.md in the kit's repo
{checks}
# suites own folders, so only the right tests run
{suites}
# features, named in the user's words (each one is in docs/GLOSSARY.md), and their proofs; `kit test-drive` runs them.
# A proof is advisory until it has proof-min-runs green runs, or the Owner marks it required=yes.
# feature  "sign in"  proof="sh tests/proofs/sign_in.sh"  suite=app
# property "parser round trip"  run="python3 tests/prop_parse.py"  runs=200
# verify   driver=tests/verify.sh
# option   proof-min-runs  15
# option   proof-max-retries  2%
{ios}
# rules (every rule names its scope; errors say what to do instead)
no-skip  in={code_scope}
# forbid   "console.log"   in=server/  except=server/logger.js  msg="use the logger; logs are scrubbed"
# (allow= lists texts, with commas between, that are fine although they contain the forbidden text)
# restrict "payments.charge("  in=server/billing.js
# also-update docs/API.md  when=server/api/

# doors: actions that need the Owner's yes. Each row locks the one command `kit door <name>` runs (run="...").
# one-way = irreversible (yes every time, preflight list); two-way = reversible (can be batch-approved)
# door     app-store-release   one-way    run="./scripts/release.sh"
# door     paid-api-call       two-way    run="./scripts/paid-call.sh"
# door     testflight-upload   two-way    run="./scripts/upload.sh"
# door     test-deploy         two-way    run="./scripts/deploy.sh --test"

# peer reviewers: run as the reviewer OS user in a fresh session, read-only. A row counts only with trusted=yes AND a
# passing `kit peer-review --test <name>` on the Runner host for its current command and version; otherwise its review
# is advice. timeout= is seconds per review (default 900). Starting rows (confirm with --test):
# reviewer claude  run="claude -p --output-format json --allowedTools Read,Grep,Glob --disallowedTools Bash,Edit,Write,WebFetch,WebSearch"  session=json:session_id  version="claude --version"  trusted=no
# reviewer codex   run="codex exec --json --sandbox read-only --skip-git-repo-check -"  session=json:thread_id  version="codex --version"  trusted=no
# (agy: add its read-only flag to run= before trusted=yes; none is confirmed yet)
# reviewer agy     run="agy -p --output-format json"  session=json:session_id  version="agy --version"  min-version=1.1.8  trusted=no
# changes to owner-only files need approvals from this many different trusted tools (default 1; 2 = a second model):
# option   owner-only-review-tools  2
# the project's review checklist, read from the target branch and given to every reviewer as guide.md:
# option   review-guide  docs/REVIEW.md
# suggest points for that guide from repeated review findings, in one issue (monthly, weekly or off; default monthly):
# option   review-guide-suggest  monthly
# folders whose PRs need no peer review, such as experiments (owner-only files are always reviewed):
# skip-review  in=experiments/

# maintenance bots: routine chores run by the Runner host as the runner user; a change becomes a PR (never merged by the bot)
# maintenance  refresh-data  run="python3 scripts/refresh.py"  every=daily  title="refresh data"

# auto-merge is opt-in: once the Owner turns it on it merges only while its five conditions hold (see `kit stats`),
# including a trusted reviewer row; auto-merge-min-prs is never under 5:
# option   auto-merge  on
# option   auto-merge-min-prs  20

# options
option   backlog-prefix  B
# option   review-rounds  3    (review loop: after this many pushes with open To fix items, the Owner decides)
# fix-proof checks  run="sh {{file}}"  files=tests/check_*.sh   (habit 2: a changed test that fails on main and passes on the PR)
# option   no-comments  on     (the comment check: a new code comment fails it, and it sets the "No comments" mark)
"""

AGENTS_MD = """# Agent rules

The one rules file for every coding agent here (CLAUDE.md links to it; Gemini reads it through .gemini/settings.json).

<!-- kit:kit -->
<!-- /kit:kit -->

## Project rules

Add project-specific rules here. If a rule can be a check, make it a `kit-settings` row instead.
"""

STATUS_MD = """# Status

<!-- kit:compliance -->
<!-- /kit:compliance -->

## Steps done

- Kit installed.

## Next step

- Fix the items in `kit-todo`, then delete their rows.

## Flaky checks

None recorded yet (the nightly run fills this from release 4).
"""

GLOSSARY_MD = """# Glossary

The users' own words for features, alphabetical. Feature proofs are named with these words.
"""

OVERVIEW_AREA = """# {title}

covers: {covers}
fingerprint:

What this area does and how it talks to the other areas. Then one bullet per covered file, sorted by file name, with a
blank line between bullets, each starting with the file name in backticks and a colon.
"""

README_DIAGRAM = """
## How it fits together

```mermaid
flowchart LR
{nodes}
```
"""

README_MD = """# {name}

What this project does and who it is for.

## How it fits together

```mermaid
flowchart LR
{nodes}
```

## Setup

How to install and run it.
"""

QUICK_CHECK_WORKFLOW = """# Owner-only. The kit's quick check: changed paths only, Linux, no write token, no secrets.
# It judges with the kit pinned on the target branch (kit.pyz checked against kit.lock), never the PR's copy.
name: kit quick check
on:
  pull_request:
permissions:
  contents: read
jobs:
  quick-check:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - name: Python 3.9 (uv; setup-python has no 3.9 for this Ubuntu)
        uses: astral-sh/setup-uv@v6
      - run: uv python install 3.9 && echo "$(dirname "$(uv python find 3.9)")" >> "$GITHUB_PATH"
      - run: python3 --version | grep -q "^Python 3\\.9\\."
      - name: kit quick check
        env:
          CI: "true"
          BASE: ${{ github.base_ref }}
        run: |
          git show "origin/$BASE:kit.pyz" > "$RUNNER_TEMP/kit.pyz"
          want=$(git show "origin/$BASE:kit.lock" | sed -n 's/^checksum=sha256://p')
          have=$(sha256sum "$RUNNER_TEMP/kit.pyz" | cut -d' ' -f1)
          [ "$want" = "$have" ] || { echo "kit.pyz on $BASE does not match kit.lock"; exit 1; }
          python3 "$RUNNER_TEMP/kit.pyz" check --level quick-check --base "origin/$BASE"
"""

PRE_COMMIT_HOOK = """#!/bin/sh
# kit: secret guard on the staged diff (an early warning; the Gatekeeper's hard block is the real one)
kit="$(git rev-parse --show-toplevel)/kit.pyz"
[ -f "$kit" ] || { echo "kit: no kit.pyz on this branch; secret guard skipped here (the Gatekeeper still blocks)"; exit 0; }
exec python3 "$kit" secrets scan --staged
"""

PRE_PUSH_HOOK = """#!/bin/sh
# kit: hard block on pushing a secret. If one leaked, rotate the key.
kit="$(git rev-parse --show-toplevel)/kit.pyz"
[ -f "$kit" ] || { echo "kit: no kit.pyz on this branch; secret guard skipped here (the Gatekeeper still blocks)"; exit 0; }
exec python3 "$kit" secrets scan --push
"""

IOS_RULES = """# iOS: simulator and build commands go through the heavy queue
forbid   "xcrun simctl"  in=.  except=kit.pyz,kit-settings,kit-todo,docs/  msg="call `kit ios simctl` so it waits for the heavy queue"
forbid   "xcodebuild "   in=.  allow="kit ios xcodebuild ,kit.pyz ios xcodebuild "  except=kit.pyz,kit-settings,kit-todo,docs/  msg="call `kit ios xcodebuild --` so it waits for the heavy queue"
"""
