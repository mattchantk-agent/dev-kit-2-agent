"""The kit's commands. Each is registered once with its summary, a runnable example and its options."""
import argparse
import getpass
import json
import os
import shlex
import subprocess
import sys
from typing import List, Optional, Tuple

from kit import (VERSION, audit as auditmod, changelog_cmd, checkcache, checks, errors, generate, github, gitutil, guard, host as hostmod,
                 friendly, hosts, hostsetup, install as installmod, lockfile, marks, osusers, overview, picktests, prcmd, preflight, queues,
                 runner, secretguard, signer, tofix, upgrade as upgrademod, watch)
from kit import cli, launcher
from kit.cli import command, opt
from kit.settings import load


def repo_root() -> str:
    return gitutil.toplevel()


def settings_here(root: str):
    return load(os.path.join(root, "kit-settings"))


def self_command() -> List[str]:
    pyz = runner.running_pyz()
    return [sys.executable, pyz] if pyz else [sys.executable, "-m", "kit"]


def own_pyz_bytes(explicit: Optional[str] = None) -> bytes:
    path = explicit or runner.running_pyz()
    if not path:
        raise errors.KitError("run this from kit.pyz (or pass --pyz <path>) so the kit can copy itself")
    with open(path, "rb") as handle:
        return handle.read()


def default_base(root: str, target: str) -> Optional[str]:
    for ref in ("upstream/" + target, "origin/" + target, target):
        sha = gitutil.rev(ref, cwd=root)
        if sha and sha != gitutil.rev("HEAD", cwd=root):
            return ref
    return None


def role_now() -> str:
    if os.environ.get("KIT_ROLE") in ("runner", "supervisor"):
        return "runner"
    if os.environ.get("KIT_ROLE") == "scheduler":
        return "scheduler"
    return "agent"


@command("check", "Run every check of a level and report one verdict (merges nothing; only the Runner's full check earns a certificate)",
         "kit check --level instant",
         [opt("--level", default="quick-check", help="instant, quick-check, full-check or a level row from kit-settings"),
          opt("--base", help="compare with this ref (default: upstream/main, then origin/main)"),
          opt("--pr-body", help="file with the PR description, for the preflight check"),
          opt("--all", action="store_true", help="rules and secrets over every file, not only changed ones"),
          opt("--json", help="also write the results as JSON to this file"),
          opt("--no-cache", action="store_true", help="run every check fresh, even one that passed on this exact tree"),
          opt("--all-tests", action="store_true", help="run every test of a check row with pick=trace, not only the ones tied to the edits"),
          opt("--in-queue", action="store_true", help=argparse.SUPPRESS)])
def cmd_check(args) -> int:
    root = repo_root()
    guard.refuse_in_main_clone(root, "kit check")
    settings = settings_here(root)
    table = checks.levels(settings)
    if args.level not in table:
        raise errors.KitError("unknown level %s; levels: %s" % (args.level, ", ".join(sorted(table))))
    level_row = table[args.level]
    role = role_now()
    if not checks.may_trigger(level_row, role) and role != "runner":
        raise errors.KitError("the %s level is started by %s only; run `kit check --level quick-check` instead"
                              % (args.level, ", ".join(level_row.list_opt("trigger"))))
    queue = level_row.opts.get("queue", "standard")
    if queue == "express" and not args.in_queue and queues.held_rank() < 1:
        argv = self_command() + ["check", "--in-queue"] + sys.argv[sys.argv.index("check") + 1:] if "check" in sys.argv else \
            self_command() + ["check", "--in-queue", "--level", args.level]
        result = queues.run("express", argv, check="kit check --level %s" % args.level, rerun_safe=True, cwd=root)
        sys.stdout.write(result.output)
        return result.code
    base = args.base or default_base(root, settings.targets()[0])
    body = open(args.pr_body, encoding="utf-8").read() if args.pr_body else None
    ctx = checks.Context(root, settings, base=base, pr_body=body, role=role, working=True, all_files=args.all,
                         preflight_text=open(os.path.join(root, "PREFLIGHT.md")).read() if os.path.isfile(os.path.join(root, "PREFLIGHT.md")) else None)
    cache_off = checkcache.disabled_reason(role, args.no_cache)
    use_cache = not cache_off and args.level not in ("full-check", "nightly")
    if cache_off and args.level not in ("full-check", "nightly"):
        print("check cache off: %s" % cache_off)
    pick_off = picktests.disabled_reason(role, args.all_tests)
    use_pick = not pick_off and args.level not in ("full-check", "nightly")
    if pick_off and args.level not in ("full-check", "nightly") and any(picktests.pickable(r) for r in settings.of("check")):
        print("test picking off: %s" % pick_off)
    with queues.slot(queue, "kit check --level %s" % args.level, args.level):
        results = checks.run_level(args.level, ctx, use_cache=use_cache, pick=use_pick)
    print(checks.render(args.level, results))
    if args.json:
        with open(args.json, "w") as handle:
            json.dump({"level": args.level, "ok": checks.verdict(results), "results": [r.to_dict() for r in results]}, handle, indent=1)
    return 0 if checks.verdict(results) else 1


@command("merge", "Gatekeeper: put exactly the certified tree of a PR on main (needs a pass certificate and the Owner's yes)",
         "kit merge --repo my-org/my-app --pr 12",
         [opt("--repo", required=True), opt("--pr", type=int, required=True), opt("--into", default="main", help="target branch")],
         runnable_example=False)
def cmd_merge(args) -> int:
    host = hostmod.load()
    gh = github.for_role("gatekeeper", host.github())
    ws = runner.Workspace(args.repo, gh, host, target=args.into)
    ws.fetch()
    commit = runner.merge(ws, args.pr, ws.settings_at(ws.tip()))
    print("merged PR #%d as %s (the certified tree)" % (args.pr, commit[:12]))
    return 0


def host_repos(args) -> List[str]:
    if getattr(args, "repo", None):
        return [args.repo]
    repos = [row.name for row in hostmod.load().repos()]
    if not repos:
        raise errors.KitError("no repos in the host config (%s). Pass --repo <org>/<name>, or add a `repo <org>/<name> target=main` row to that file" % hostmod.config_path())
    return repos


@command("runner poll", "Runner: check open PRs (full check, sign, comment), merge approved ones, revert uncertified commits",
         "kit runner poll --repo my-org/my-app",
         [opt("--repo"), opt("--all", action="store_true", help="every repo in the host config"),
          opt("--judged", action="store_true", help=argparse.SUPPRESS), opt("--pr", type=int, help=argparse.SUPPRESS),
          opt("--no-merge", action="store_true")],
         runnable_example=False)
def cmd_runner_poll(args) -> int:
    if args.pr is not None and args.all:
        raise errors.KitError("--pr names one PR of one repo; pass --repo with it, not --all")
    host = hostmod.load()
    failed = False
    for repo in host_repos(args):
        summary = runner.poll(repo, host, judged=args.judged, merge_ready=not args.no_merge, only_pr=args.pr)
        print(json.dumps(summary, sort_keys=True))
        failed = failed or bool(summary.get("error") or summary.get("errors"))
    return 1 if failed else 0


@command("install", "Put the kit in a new or existing repo on a branch (old kit removed, docs, rules to-do list, hot-file scan)",
         "kit install --dry-run",
         [opt("--dry-run", action="store_true", help="print what it would do; write nothing"),
          opt("--owner", default="<owner>", help="the Owner's GitHub login"), opt("--agent", default="<agent>", help="the Agent account's login"),
          opt("--public-key", default="", help="the Gatekeeper's public key for kit.lock"),
          opt("--deadline", help="deadline for the migration to-do list (YYYY-MM-DD)"),
          opt("--pyz", help="kit.pyz to install (default: this one)"),
          opt("--no-commit", action="store_true"), opt("--no-tour", action="store_true", help="skip the optional-feature questions"),
          opt("--yes", action="store_true", help="answer the optional-feature questions with the kit's guess"), opt("--hooks-only", action="store_true", help="only install the git hooks in this clone")])
def cmd_install(args) -> int:
    root = repo_root()
    if args.hooks_only:
        for path in installmod.install_hooks(root) or ["the kit's hooks are installed already"]:
            print("hook: %s" % path)
        return 0
    pyz = own_pyz_bytes(args.pyz) if (args.pyz or runner.running_pyz()) else b""
    if not pyz and not args.dry_run:
        own_pyz_bytes(None)
    plan = installmod.make_plan(root, pyz, args.owner, args.agent, args.public_key, args.deadline)
    print(installmod.render(plan, args.dry_run))
    if args.dry_run:
        return 0
    if plan.blockers:
        raise errors.KitError("kit install changed nothing: %s" % " ".join(plan.blockers))
    has_head = gitutil.rev("HEAD", cwd=root) is not None
    if has_head and not args.no_commit:
        gitutil.run(["checkout", "-q", "-b", "kit/install"], cwd=root)
    installmod.apply(root, plan, pyz)
    if (args.yes or sys.stdin.isatty()) and not args.no_tour:
        print("\nOptional features: each one in a sentence, and whether it fits this repo.")
        features.tour(root, lambda q, d: setupcmd.yes_no(q, d, d if args.yes else None))
    else:
        print("\nOptional features this repo may want: `kit setup features` walks them.")
    if not args.no_commit:
        gitutil.run(["add", "-A"], cwd=root)
        gitutil.run(["commit", "-q", "-m", "Install dev-kit %s" % VERSION], cwd=root)
        print("\nCommitted on branch %s. Next: `kit pr --summary \"Install dev-kit %s\"`; the Owner merges this first PR by hand."
              % (gitutil.current_branch(root), VERSION))
    return 0


@command("host setup", "Set up this Runner host (macOS, Linux or WSL2): OS users, queue folder, sudo rule, signing key, jobs",
         "kit host setup --os linux",
         [opt("--os", default="auto", choices=["auto", "macos", "linux"]), opt("--apply", action="store_true", help="do it (as an admin)"),
          opt("--repo", action="append", default=[], help="repo this host serves (repeatable)"),
          opt("--name", default="", help="this host's name (default: its hostname)"),
          opt("--pyz", help="kit.pyz to install on the host (default: this one)"),
          opt("--python", default="", help="python3 the services run (default: /usr/bin/python3; on a Mac with Homebrew "
                                           "/opt/homebrew/bin/python3 also works)"),
          opt("--with-agent", action="store_true", help="also make the agent OS user (kit-agent), for an agent on this machine")])
def cmd_host_setup(args) -> int:
    users = hostmod.load().users()
    pyz = args.pyz or runner.running_pyz() or "kit.pyz"
    steps = hostsetup.plan(args.os, pyz, users, args.repo, host_name=args.name, python=args.python,
                           agent_user="kit-agent" if args.with_agent else "")
    host_os = hostsetup.host_os(args.os, users)
    host = hostmod.load()
    done = hostsetup.app_configured(host_os, host.github())
    print(hostsetup.render(steps, host_os.name, args.apply, host_os.owner_hints(), users["gatekeeper"] if done else ""))
    if args.apply:
        hostsetup.execute(steps)
    return 0


@command("host keygen", "Gatekeeper user: make this host's signing key pair (kept if it exists) and print its kit.lock line",
         "kit host keygen", runnable_example=False)
def cmd_host_keygen(args) -> int:
    host = hostmod.load()
    path = host.signing_key()
    key = signer.public_key(path) if os.path.exists(path) else signer.make_key(path)
    print("host-key.%s=%s" % (host.name(), key))
    return 0


@command("host check", "Check this host's separation both ways: the runner user cannot read the signing key, the App "
         "key or the reviewer's logins; the reviewer user cannot read the gatekeeper's keys or state", "kit host check",
         runnable_example=False)
def cmd_host_check(args) -> int:
    host = hostmod.load()
    secrets = [host.signing_key(), host.state_dir()] + ([host.github()["app-key"]] if host.github().get("app-key") else [])
    problems = hostsetup.separation_problems(host.users(), secrets)
    if any("sudo rule missing" in line for line in problems) and getpass.getuser() != host.users()["gatekeeper"] and not osusers.is_admin():
        raise errors.NeedsUser("host check tests the other users through the gatekeeper's sudo rule", host.users()["gatekeeper"])
    mine = launcher.own_checksum(friendly.INSTALLED_PYZ)
    pins = launcher.compare(host, mine) if mine else None
    print("INFO " + launcher.status_line(host, friendly.INSTALLED_PYZ, found=pins))
    for line in launcher.warnings(host, friendly.INSTALLED_PYZ, found=pins):
        print("WARN " + line)
    for line in problems:
        print("FAIL " + line)
    print("PASS: the runner user can read none of the keys or the reviewer's logins, and the reviewer user none of the "
          "gatekeeper's keys or state" if not problems else "FAIL: fix the above")
    return 1 if problems else 0


@command("host update-launcher", "Admin: put the kit every repo pins at the launcher's path, copied from the poll's own "
         "clone and checksum-checked (no download, no gh)", "kit host update-launcher --dry-run",
         [opt("--dry-run", action="store_true", help="only say what would be installed"),
          opt("--path", default=friendly.INSTALLED_PYZ, help="the launcher's path")], runnable_example=False)
def cmd_host_update_launcher(args) -> int:
    if not args.dry_run and not osusers.is_admin():
        raise errors.NeedsUser("the launcher is root-owned, so updating it needs an admin: sudo python3 %s host update-launcher" % args.path)
    update = launcher.update_source(hostmod.load(), args.path)
    if update.source is None:
        print(update.why)
        return 0 if update.current else 1
    lock, data = update.source
    if args.dry_run:
        print("would install %s (%s) at %s" % (lock.get("version", "?"), lock["checksum"], args.path))
        return 0
    launcher.install_bytes(args.path, data, lock["checksum"])
    print("installed %s at %s (checksum %s); nothing to restart: every job and the dashboard pick it up on their next run"
          % (lock.get("version", "?"), args.path, lock["checksum"]))
    return 0


@command("host switch", "Make another Runner host the active one: this host drains its job in flight, then hands over",
         "kit host switch mac-standby",
         [opt("name", help="the host to make active"), opt("--repo"), opt("--force", action="store_true",
                                                                          help="hand over at once (the old host is gone)")],
         runnable_example=False)
def cmd_host_switch(args) -> int:
    host = hostmod.load()
    gh = github.for_role("gatekeeper", host.github())
    for repo in host_repos(args):
        ws = runner.Workspace(repo, gh, host)
        data = hosts.request_switch(ws.git_dir, args.name, args.force, env=gh.git_env())
        print("%s: active=%s state=%s%s" % (repo, data["active"], data["state"],
                                            " (hands over when its job in flight finishes)" if data["state"] == "draining" else ""))
    return 0


@command("pr", "Open or update the PR for this branch and do the per-PR chores (changelog entry, session line, preflight list)",
         "kit pr --summary \"Add sign-in with email\"",
         [opt("--summary", default="", help="one line for users; becomes the changelog entry"), opt("--title", default=""),
          opt("--session", default="", help="tool:id of the session that wrote this (detected for Claude and Codex)"),
          opt("--mark", action="append", default=[], help='a preflight mark, e.g. "Design first: applied" (repeatable)'),
          opt("--watch", action="store_true", help="then wait for the Runner's results on this commit and print the To fix list (exit 0 nothing open, 3 items open, 4 the round limit stopped the loop)"),
          opt("--watch-timeout", type=float, default=3600.0, help="seconds to wait with --watch (exit 2 when it runs out)"),
          opt("--watch-interval", type=float, default=30.0, help=argparse.SUPPRESS),
          opt("--feature", action="append", default=[], help="a feature this PR fixes or adds (repeatable): kit pr test-drives it, "
              "names it in the Feature proof mark, and the Runner runs its proof"),
          opt("--no-push", action="store_true", help=argparse.SUPPRESS)], runnable_example=False)
def cmd_pr(args) -> int:
    root = repo_root()
    result = prcmd.run(root, settings_here(root), args.summary, args.title, args.session, push=not args.no_push, marks=args.mark,
                         features=args.feature)
    print("%s PR #%d in %s" % ("updated" if result["updated"] else "opened", result["number"], result["repo"]))
    if result["evidence"]:
        print(result["evidence"])
    for line in result["unmarked"]:
        print("  to do: " + line)
    if not args.watch:
        return 0
    head = gitutil.rev("HEAD", cwd=root)
    print("waiting for the Runner's results on %s (up to %ds)..." % (head[:10], args.watch_timeout), flush=True)
    gh = github.for_role("agent")
    me = watch.host_name()
    watch.post_claim(gh, result["repo"], result["number"], watch.claim_text("working", me, head, [], "Waiting for the Runner's results."))
    try:
        found = watch.wait(gh, result["repo"], result["number"], head, watch.state_dir(root),
                           args.watch_timeout, args.watch_interval, gatekeeper=watch.gatekeeper_login(settings_here(root)))
    finally:
        watch.post_claim(gh, result["repo"], result["number"], watch.claim_text("done", me, head, [], "`kit pr --watch` finished."))
    print(found["body"] if found["ready"] else "no results for %s yet; run `kit pr --watch` again later" % head[:10])
    return watch.exit_code(found)


@command("answer", "Answer items of your PR's To fix list in one comment (\"fixed in <sha>\", \"defer: reason\" with a backlog item, or \"won't fix: reason\")",
         "kit answer 1a2b3c4d \"won't fix: the old name is part of the public API\" 5e6f7a8b \"fixed in 1234abc\"",
         [opt("id", help="the item's id from the To fix list"), opt("text", help="your answer"),
          opt("more", nargs="*", help="more items: id answer id answer ... (answer every item of a push in one call)"),
          opt("--pr", type=int, help="the PR number (default: this branch's PR)")], runnable_example=False)
def cmd_answer(args) -> int:
    root = repo_root()
    settings = settings_here(root)
    repo = prcmd.detect_repo(root, settings)
    gh = github.for_role("agent")
    number = args.pr
    if not number:
        found = gh.find_pr(repo, "%s:%s" % (gh.login, gitutil.current_branch(root)))
        if not found:
            raise errors.KitError("no open PR for this branch; pass --pr <number>")
        number = found["number"]
    pairs = answer_pairs([args.id, args.text] + list(args.more or []))
    lines = []
    for item, text in pairs:
        if text.lower().startswith("defer:"):
            reason = text.split(":", 1)[1].strip()
            path = changelog_cmd.backlog_add(root, reason[:80], "Deferred from PR #%d, To fix item %s: %s" % (number, item, reason))
            prcmd.commit_paths(root, [path], "Backlog: %s" % reason[:60], prcmd.agent_identity(gh))
            text = "defer: %s (backlog item %s)" % (reason, path)
            print("added %s and committed it; push it with `kit pr`" % path)
        lines.append("kit answer %s: %s" % (item, text))
    gatekeeper = watch.gatekeeper_login(settings)
    box = gh.find_comment(repo, number, preflight.SIGN_OFF_MARKER, gatekeeper) if gatekeeper else None
    link = ["", "[Sign-off box](%s)" % preflight.sign_off_url(repo, number, box["id"])] if box else []
    gh.add_comment(repo, number, "\n".join(lines + link))
    print("answered %s on PR #%d in one comment; the Runner shows it in the To fix list on its next poll"
          % (", ".join(item for item, _ in pairs), number))
    return 0


def answer_pairs(words: List[str]) -> List[Tuple[str, str]]:
    """(item id, answer) pairs from `id answer id answer ...`, each checked before anything is posted or committed."""
    if len(words) % 2:
        raise errors.KitError("give an answer after every item id: kit answer <id> \"<answer>\" [<id> \"<answer>\" ...]")
    pairs = []
    for item, raw in zip(words[0::2], words[1::2]):
        text = " ".join(raw.split())
        if not tofix.ANSWER.match("kit answer %s: %s" % (item, text)):
            raise errors.KitError("%r is not an item id; copy the 8-character id from the To fix list" % item)
        if text.lower().startswith("defer:") and not text.split(":", 1)[1].strip():
            raise errors.KitError("say why it can wait: kit answer <id> \"defer: <reason>\"")
        pairs.append((item, text))
    return pairs


WATCH_AGENT_OPTIONS = [
    opt("--agent", choices=["codex", "claude"], help="start Codex or Claude Code with the kit's follow-up prompt"),
    opt("--agent-command", help="or any shell command that starts an agent session; it reads the PR line and the To fix list on stdin"),
    opt("--allow", action="append", default=[], help="with --agent claude: one more allowed tool, e.g. \"Bash(make:*)\" (repeatable)"),
    opt("--limit-minutes", type=float, default=watch.DEFAULT_LIMIT_S / 60, help="stop a session after this many minutes"),
    opt("--max-sessions", type=int, default=watch.DEFAULT_MAX_SESSIONS, help="sessions running at once, at most"),
]


def agent_command(args) -> str:
    if args.allow and args.agent != "claude":
        raise errors.KitError("--allow is only available with --agent claude")
    if args.agent == "codex":
        return shlex.join(watch.kit_words() + ["watch", "codex"])
    if args.agent == "claude":
        return watch.claude_command(args.allow)
    if args.agent_command:
        return args.agent_command
    raise errors.KitError("say which agent to start: --agent codex, --agent claude or --agent-command \"<cmd>\"")


@command("watch", "Start an agent session for each of your PRs whose To fix list has new items for you (for a schedule)",
         "kit watch --agent codex", list(WATCH_AGENT_OPTIONS), runnable_example=False)
def cmd_watch(args) -> int:
    root = repo_root()
    settings = settings_here(root)
    repo = prcmd.detect_repo(root, settings)
    problems: List[str] = []
    started = watch.sweep(github.for_role("agent"), repo, watch.state_dir(root), agent_command(args), root,
                          gatekeeper=watch.gatekeeper_login(settings), limit_s=args.limit_minutes * 60, max_sessions=args.max_sessions,
                          problems=problems)
    print("started a session for PR %s" % ", ".join("#%d" % n for n in started) if started else "nothing new waits on the agent")
    for line in problems:
        print("could not start a session for " + line, file=sys.stderr)
    return 1 if problems else 0


@command("watch session", "Run one agent session for a PR (kit watch starts this; it claims the PR and keeps a log)",
         "kit watch session --pr 7 --head abc --branch fix --repo org/app --worktree ../app-pr-fix --input list.md --log run.log --command \"claude -p\"",
         [opt("--pr", type=int, required=True), opt("--head", required=True), opt("--branch", required=True), opt("--repo", required=True),
          opt("--worktree", required=True), opt("--input", required=True), opt("--log", required=True), opt("--command", required=True),
          opt("--limit-minutes", type=float, default=watch.DEFAULT_LIMIT_S / 60), opt("--host", default=""), opt("--items", default="")],
         runnable_example=False)
def cmd_watch_session(args) -> int:
    return watch.run_session(github.for_role("agent"), number=args.pr, head=args.head, branch=args.branch, repo=args.repo,
                             worktree=args.worktree, input_path=args.input, log=args.log, limit_s=args.limit_minutes * 60,
                             host=args.host or watch.host_name(), ids=[i for i in args.items.split(",") if i], command=args.command,
                             folder=watch.state_dir(args.worktree))


@command("watch codex", "Start Codex in a linked PR worktree with the watcher prompt",
         "kit watch codex", [], runnable_example=False)
def cmd_watch_codex(args) -> int:
    root = repo_root()
    prompt = watch.AGENT_PROMPT + "\n\n" + sys.stdin.read()
    return subprocess.run(watch.codex_argv(root), cwd=root, input=prompt, text=True).returncode


def watch_plan(args) -> dict:
    root = repo_root()
    argv = watch.which_kit() + ["watch"]
    agent_command(args)
    if args.agent:
        argv += ["--agent", args.agent] + ["--allow=%s" % a for a in args.allow]
    else:
        argv += ["--agent-command", args.agent_command]
    argv += ["--limit-minutes", "%g" % args.limit_minutes, "--max-sessions", str(args.max_sessions)]
    return watch.schedule(watch.system_name(), os.path.expanduser("~"), root, argv)


@command("watch install", "Run `kit watch` every 2 minutes from this clone, as this user (systemd user timer or launchd agent)",
         "kit watch install --agent codex", list(WATCH_AGENT_OPTIONS) + [opt("--dry-run", action="store_true", help="only print the plan")],
         runnable_example=False)
def cmd_watch_install(args) -> int:
    plan = watch_plan(args)
    if args.dry_run:
        for path, text in plan["files"].items():
            print("== %s\n%s" % (path, text))
        for argv in plan["install"]:
            print("$ " + " ".join(argv))
    else:
        if args.agent == "codex":
            try:
                login = subprocess.run(["codex", "login", "status"], capture_output=True)
            except FileNotFoundError:
                raise errors.KitError("install Codex on the agent user's PATH before installing its timer")
            if login.returncode:
                raise errors.KitError("run `codex login` as the agent user before installing its timer")
        env = None
        if watch.system_name() == "linux":
            env = watch.user_bus_env(getpass.getuser(), os.getuid())
        for line in watch.apply(plan, "install", env=env):
            print(line)
        print("kit watch now runs every 2 minutes as %s; see it with `kit watch status`" % getpass.getuser())
    for line in plan["hints"]:
        print("note: " + line)
    return 0


@command("watch uninstall", "Stop and remove the `kit watch` schedule for this user", "kit watch uninstall", [], runnable_example=False)
def cmd_watch_uninstall(args) -> int:
    plan = watch.schedule(watch.system_name(), os.path.expanduser("~"), repo_root(), ["kit", "watch"])
    env = None
    if watch.system_name() == "linux":
        try:
            env = watch.user_bus_env(getpass.getuser(), os.getuid())
        except errors.KitError:
            env = None
    for line in watch.apply(plan, "uninstall", env=env):
        print(line)
    return 0


@command("watch status", "Show the last `kit watch` run, live agent sessions and recent session logs for this clone",
         "kit watch status", [opt("--limit-minutes", type=float, default=watch.DEFAULT_LIMIT_S / 60)], runnable_example=False)
def cmd_watch_status(args) -> int:
    for line in watch.status(watch.state_dir(repo_root()), args.limit_minutes * 60):
        print(line)
    return 0


@command("marks", "Show the preflight marks the kit proves from evidence for this branch (kit pr writes them; the Runner rewrites them)",
         "kit marks", [opt("--base", help="compare with this ref (default: upstream/main, then origin/main)")])
def cmd_marks(args) -> int:
    root = repo_root()
    settings = settings_here(root)
    target = settings.targets()[0]
    base = args.base or default_base(root, target) or gitutil.rev("HEAD", cwd=root)
    try:
        gh, repo = github.for_role("agent"), prcmd.detect_repo(root, settings)
    except errors.KitError:
        gh, repo = None, ""
    found = prcmd.preview(root, base, gh, repo)
    habits = preflight.habits_from(gitutil.show(base, "PREFLIGHT.md", cwd=root))
    print(marks.render(habits, marks.compute(found), marks.hints(found)))
    return 0


@command("changelog add", "Write this PR's changelog entry as its own file in changelog.d/ (the runner folds it in)",
         "kit changelog add \"Sign-in remembers your email\"", [opt("summary")])
def cmd_changelog_add(args) -> int:
    try:
        print(changelog_cmd.changelog_add(repo_root(), args.summary))
    except ValueError as exc:
        raise errors.KitError(str(exc))
    return 0


@command("backlog add", "Write a backlog ticket as its own file in docs/backlog/ (its number is given when it merges)",
         "kit backlog add \"Retry uploads on a flaky network\"",
         [opt("title"), opt("--details", default=""), opt("--problem", action="store_true", help="a reported problem (has a Guard column)"),
          opt("--guard", default="", help="the check that now prevents the problem")])
def cmd_backlog_add(args) -> int:
    try:
        print(changelog_cmd.backlog_add(repo_root(), args.title, args.details, args.problem, args.guard))
    except ValueError as exc:
        raise errors.KitError(str(exc))
    return 0


@command("audit", "Permission audit: list every identity that can write to each repo; flag all but the Owner and the Gatekeeper App",
         "kit audit --repo my-org/my-app", [opt("--repo"), opt("--all", action="store_true"), opt("--json", help="write the report here")],
         runnable_example=False)
def cmd_audit(args) -> int:
    host = hostmod.load()
    gh = github.for_role("gatekeeper", host.github())
    repos = host_repos(args)
    ws = runner.Workspace(repos[0], gh, host)
    ws.fetch()
    report = auditmod.run(repos, ws.settings_at(ws.tip()), host, gh)
    auditmod.save(host, report)
    if args.json:
        with open(args.json, "w") as handle:
            json.dump(report, handle, indent=1)
    print(auditmod.render(report))
    return 0 if report["ok"] else 1


@command("upgrade", "Move this project to another kit release in a PR (`--to release-N` rolls back); the old kit judges it",
         "kit upgrade --to release-2",
         [opt("--to", help="release to move to (default: the latest)"), opt("--source", help="release folder or URL"),
          opt("--summary", default=""), opt("--no-pr", action="store_true", help="commit on a branch but open no PR"),
          opt("--mark", action="append", default=[])], runnable_example=False)
def cmd_upgrade(args) -> int:
    root = repo_root()
    version, branch, summary = upgrademod.prepare(root, args.to, args.source)
    print("%s on branch %s" % (summary, branch))
    if not args.no_pr:
        result = prcmd.run(root, settings_here(root), args.summary or summary, summary, marks=args.mark,
                           kit_made=upgrademod.PREFLIGHT_REASON, kit_made_paths=upgrademod.PREFLIGHT_PATHS)
        print("opened PR #%d" % result["number"])
    return 0


@command("overview confirm", "Confirm a code-overview area after you updated it (or with --no-change and a reason): writes this branch's note in docs/overview.d/",
         "kit overview confirm kit-core --no-change \"renamed a helper only\"", [opt("area"), opt("--no-change", default="")],
         runnable_example=False)
def cmd_overview_confirm(args) -> int:
    try:
        print(overview.confirm(repo_root(), args.area, args.no_change))
    except FileNotFoundError as exc:
        raise errors.KitError(str(exc))
    return 0


@command("overview migrate", "Move a branch made before overview notes onto them: merge the target, keep its fingerprint lines, "
         "fold your text edits into its layout where git can, write the notes and commit",
         "kit overview migrate", [], runnable_example=False)
def cmd_overview_migrate(args) -> int:
    root = repo_root()
    settings = settings_here(root)
    upstream = prcmd.upstream_remote(root)
    target = settings.targets()[0]
    if gitutil.current_branch(root) in (target, "HEAD"):
        raise errors.KitError("check out the branch to migrate first; you are on %s" % gitutil.current_branch(root))
    gitutil.run(["fetch", "-q", upstream, target], cwd=root)
    report = overview.migrate(root, "%s/%s" % (upstream, target))
    print("\n".join(report) or "nothing to migrate")
    return 1 if any(line.startswith(("COULD NOT FOLD", "NOT CONFIRMED")) for line in report) else 0


@command("secrets scan", "Secret guard: find secrets in the staged diff, a push, or every file (a push with one is a hard block)",
         "kit secrets scan --all",
         [opt("--staged", action="store_true"), opt("--push", action="store_true"), opt("--all", action="store_true")])
def cmd_secrets_scan(args) -> int:
    root = repo_root()
    values = secretguard.local_values(root)
    if args.all:
        found = secretguard.tree_findings(root, values)
    elif args.push:
        found = secretguard.scan_push(root, values, "" if sys.stdin.isatty() else sys.stdin.read())
    else:
        found = secretguard.scan_staged(root, values)
    if found:
        print(secretguard.report(found), file=sys.stderr)
        return 1
    return 0


@command("secrets scrub", "Secret guard: print files (or stdin) with secrets, emails and device ids replaced",
         "kit secrets scrub README.md", [opt("files", nargs="*")])
def cmd_secrets_scrub(args) -> int:
    for path in args.files or ["-"]:
        text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8", errors="replace").read()
        sys.stdout.write(secretguard.scrub(text))
    return 0


@command("queue", "Run a command in a machine-wide queue: express (15 slots, 10 s cap), standard or heavy (slots per host)",
         "kit queue standard -- echo hello",
         [opt("name", choices=list(queues.QUEUES)), opt("--rerun-safe", action="store_true", help="express overrun moves to standard"),
          opt("cmd", nargs="+", help="the command, after --")])
def cmd_queue(args) -> int:
    result = queues.run(args.name, args.cmd, rerun_safe=args.rerun_safe)
    sys.stdout.write(result.output)
    return result.code


@command("dashboard", "Open the read-only live dashboard in your browser (token-protected); serves it first when nothing is serving yet", "kit dashboard --port 8765",
         [opt("--port", type=int, default=8765), opt("--bind", default="127.0.0.1", help="address to listen on (default: this machine only; 0.0.0.0 serves the LAN)"),
          opt("--serve", action="store_true", help="serve in this process and never open a browser; fails if the port is already taken, even by a running dashboard (what the background service runs)"),
          opt("--no-open", action="store_true", help="like plain `kit dashboard` (serve, or use the dashboard already running) but print the address instead of opening a browser (for scripts and tests)"),
          opt("--repo-view", metavar="FILE", help="write this repo's view (from refs/kit/status) to FILE as HTML and exit"),
          opt("--print-url", action="store_true", help="print only the address with its token (no browser); uses sudo if the service owns it"),
          opt("--remote", metavar="SSH_TARGET", help="open another machine's dashboard (e.g. you@thinkpad) through an ssh tunnel"),
          opt("--local-port", type=int, default=8766, help="this machine's end of the --remote tunnel (default 8766)"),
          opt("--remote-kit", help="the kit command on the --remote machine (default: kit, then \"python3 /usr/local/lib/kit/kit.pyz\")"),
          opt("--via-tailscale", action="store_true", help="with --remote: use the tailnet https address instead of a tunnel"),
          opt("--tailscale-host", help="with --via-tailscale: the tailnet name (default: read from `tailscale status` there)")],
         runnable_example=False)
def cmd_dashboard(args) -> int:
    import webbrowser
    from kit import dashboard, proofcmd
    if args.repo_view:
        status = proofcmd.published_status(repo_root())
        if not status:
            raise errors.KitError("no published status yet (refs/kit/status); the Runner writes it on every poll")
        with open(args.repo_view, "w", encoding="utf-8") as handle:
            handle.write(dashboard.repo_view_page(status))
        print(args.repo_view)
        return 0
    opener = (lambda url: False) if args.no_open else webbrowser.open
    if args.remote:
        return dashboard.open_remote(args.remote, args.port, args.local_port, args.remote_kit, args.via_tailscale,
                                     args.tailscale_host, args.print_url, opener)
    if args.via_tailscale or args.tailscale_host:
        raise errors.KitError("--via-tailscale and --tailscale-host go with --remote <ssh target>")
    if args.print_url and not dashboard.port_in_use(args.port):
        raise errors.KitError("no dashboard is running on port %d. Start it with `kit dashboard`" % args.port)
    if not args.serve and dashboard.port_in_use(args.port):
        return dashboard.open_running(args.port, opener, print_url=args.print_url)
    pin_at_start = None
    if args.serve:
        pin_at_start = dashboard.hand_over_to_pinned(cli.argv_of("dashboard", args))
    if dashboard.serve(args.port, args.bind, None if args.serve else lambda url: dashboard.show_url(url, opener(url)), watch=args.serve,
                       pin_at_start=pin_at_start):
        return dashboard.PIN_CHANGED_EXIT
    return 0


@command("generate", "Write the generated files (changelog, backlog index, overview pointers, status line) the way the runner does; overview notes stay",
         "kit generate --dry-run", [opt("--dry-run", action="store_true", help="list what would change, in a scratch copy")])
def cmd_generate(args) -> int:
    root = repo_root()
    settings = settings_here(root) if os.path.isfile(os.path.join(root, "kit-settings")) else None
    if args.dry_run:
        import shutil
        import tempfile
        with tempfile.TemporaryDirectory() as scratch:
            copy = os.path.join(scratch, "tree")
            shutil.copytree(root, copy, symlinks=True, ignore=shutil.ignore_patterns(".git"))
            changed = generate.generate(copy, settings)
    else:
        changed = generate.generate(root, settings)
    print("\n".join(changed) or "nothing to generate")
    return 0


from kit import appcmd, autocmd, features, proofcmd, reviewcmd, setupcmd
