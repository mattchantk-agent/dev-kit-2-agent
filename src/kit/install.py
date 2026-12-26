"""`kit install`: put the kit in a new or existing repo, in one branch and one commit (then `kit pr` opens the PR).

Removes the old dev-kit (`kit/` folder), moves what the repo already has into the 2.0 layout (`migrate`), adds kit.pyz, kit.lock and kit-settings, writes the docs every
project gets when missing, adds the quick check workflow, lists every existing rule violation in the migration to-do
list (`kit-todo`, with a deadline), and runs the one-time hot-file scan. `--dry-run` only prints the plan.
"""
import collections
import datetime
import json
import os
import re
import shutil
import stat
import tempfile
from typing import List, Optional, Tuple

from kit import VERSION, errors, generate, gitutil, lockfile, migrate, preflight, proofs, rules, templates
from kit.migrate import Plan
from kit.settings import Row, load_text, parse_rows

HOT_FILE_SHARE = 0.3
HOT_FILE_COMMITS = 300
CODE_DIR_SKIP = {"docs", ".github", "changelog.d", "kit", ".kit", "node_modules", "build", "dist", ".git"}
PYTEST_FILE = re.compile(r"(^|/)(test_[^/]*|[^/]*_test)\.py$")
PYTHON_PROJECT = ("pyproject.toml", "setup.py", "setup.cfg", "pytest.ini", "tox.ini")


def code_dirs(root: str) -> List[str]:
    tracked = gitutil.tracked_files(root) if gitutil.rev("HEAD", cwd=root) else []
    tops = sorted({p.split("/", 1)[0] for p in tracked if "/" in p})
    return [t + "/" for t in tops if t not in CODE_DIR_SKIP and not t.startswith(".")]


def hot_files(root: str) -> List[Tuple[str, int, int]]:
    """Files touched by a large share of recent commits: candidates for one-file-per-PR treatment."""
    if not gitutil.rev("HEAD", cwd=root):
        return []
    log = gitutil.out(["log", "-n", str(HOT_FILE_COMMITS), "--no-merges", "--format=format:--commit--", "--name-only"], cwd=root)
    commits = [c for c in log.split("--commit--") if c.strip()]
    counts = collections.Counter(p for c in commits for p in set(c.split()) if p)
    handled = {generate.CHANGELOG, generate.BACKLOG, generate.OVERVIEW, "CHANGELOG.md", "BACKLOG.md"}
    if len(commits) < 10:
        return []
    return [(path, n, len(commits)) for path, n in counts.most_common(20)
            if n / len(commits) >= HOT_FILE_SHARE and path not in handled]


def is_ios(root: str) -> bool:
    for top, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in CODE_DIR_SKIP and not d.startswith(".")]
        if any(d.endswith((".xcodeproj", ".xcworkspace")) for d in dirs):
            return True
        if top.count(os.sep) - root.count(os.sep) > 3:
            dirs[:] = []
    return False


def mermaid_nodes(dirs: List[str]) -> str:
    if not dirs:
        return "    app[app]"
    names = [d.rstrip("/") for d in dirs]
    lines = ["    %s[%s]" % (generate.slug(n).replace("-", "_") or "area", n) for n in names]
    return "\n".join(lines)


def has_pytest_tests(root: str) -> bool:
    found = [p for p in gitutil.tracked_files(root) if PYTEST_FILE.search(p) and not p.startswith(migrate.OLD_KIT + "/")]
    return any(p.startswith(("tests/", "test/")) for p in found) or (
        bool(found) and any(os.path.exists(os.path.join(root, name)) for name in PYTHON_PROJECT))


def existing_violations(root: str, rows: List[Row], plan: Plan) -> List[Tuple[str, str]]:
    """(rule id, path) of each violation as it will be after the install: in the files it leaves alone, in what it writes at
    its new path, and in the indexes generated from those."""
    changes = set(plan.writes) | set(plan.moves) | set(generate.GENERATED_FILES)
    left = [v for v in rules.check_rules(root, rows) if v.path not in changes and not plan.goes(v.path)]
    with tempfile.TemporaryDirectory(prefix="kit-install-") as after:
        gitutil.run(["init", "-q"], cwd=after)
        sources = migrate.generator_inputs(root) + list(generate.GENERATED_FILES) + list(generate.BLOCKS)
        sources += ["docs/" + name for name in generate._list(root, "docs") if generate.DETAILS_NAME.match(name)]
        for path in sources:
            full = os.path.join(root, path)
            if path not in plan.moves and os.path.isfile(full) and not os.path.islink(full):
                with open(full, "rb") as handle:
                    generate.write_file(after, path, handle.read())
        for path, text in plan.writes.items():
            if path != "kit.pyz" and not path.endswith("@link"):
                generate.write_file(after, path, text)
        generate.generate(after, tidy=False)
        written = rules.check_rules(after, rows)
    return sorted({(v.rule_id.replace('"', "'"), v.path) for v in left + written}, key=lambda item: (item[1], item[0]))


def make_plan(root: str, pyz: bytes, owner: str = "<owner>", agent: str = "<agent>", public_key: str = "",
              deadline: Optional[str] = None) -> Plan:
    plan = Plan()
    exists = lambda p: os.path.lexists(os.path.join(root, p))
    read = lambda p: migrate.read(root, p)
    old_kit = migrate.is_old_kit(root)
    if old_kit:
        migrate.remove_old_kit(root, plan)
    elif migrate.looks_like_old_kit(root):
        plan.notes.append("kit/ has a VERSION file and a tools folder, but no 1.x version with a kit.env beside the folder, so install left it "
                          "alone. If it is the old dev-kit, delete it in this PR.")
    old_checks = migrate.move_old_settings(root, plan)
    uses_old_kit = old_kit or bool(plan.moves)
    plan.write("kit.pyz", "", "the kit, %s" % VERSION)
    old_lock = lockfile.parse(read("kit.lock"))
    plan.write("kit.lock", lockfile.render({"version": VERSION, "checksum": lockfile.checksum(pyz),
                                            "public-key": public_key or old_lock.get("public-key", ""),
                                            "source": old_lock.get("source", "")}), "which kit judges")
    dirs = code_dirs(root)
    if not exists("kit-settings"):
        ios, suites = is_ios(root), []
        checks = migrate.check_rows(old_checks, "heavy" if ios else "standard", plan)
        if not checks and exists("package.json"):
            checks.append('check    unit   run="npm test"   queue=standard')
        if not old_checks.strip() and has_pytest_tests(root):
            checks.append('check    tests  run="python3 -m pytest -q"   queue=standard')
        for d in dirs:
            suites.append("suite    %-10s folders=%s" % (d.rstrip("/"), d))
        plan.write("kit-settings", templates.KIT_SETTINGS.format(
            owner=owner, agent=agent, checks="\n".join(checks) or '# check  unit  run="make test"  queue=standard  suite=app',
            suites="\n".join(suites) or "# suite  app  folders=app/", code_scope=",".join(dirs) or ".",
            ios=templates.IOS_RULES if ios else ""), "settings")
    elif old_checks.strip():
        migrate.note_unused_checks(old_checks, read("kit-settings") or "", plan)
    if exists("CLAUDE.md") and not os.path.islink(os.path.join(root, "CLAUDE.md")) and not exists("AGENTS.md"):
        plan.write("AGENTS.md", templates.AGENTS_MD.replace("## Project rules\n", "## Project rules\n\n" + (read("CLAUDE.md") or "")),
                   "rules moved from CLAUDE.md")
        plan.remove("CLAUDE.md", "replaced by a link to AGENTS.md")
        plan.moves["CLAUDE.md"] = "AGENTS.md"
        plan.writes["CLAUDE.md@link"] = "AGENTS.md"
    elif not exists("AGENTS.md"):
        plan.write("AGENTS.md", templates.AGENTS_MD, "the one rules file")
        if not exists("CLAUDE.md"):
            plan.writes["CLAUDE.md@link"] = "AGENTS.md"
    if not exists(".gemini/settings.json"):
        plan.write(".gemini/settings.json", json.dumps({"context": {"fileName": "AGENTS.md"}}, indent=2) + "\n", "Gemini reads AGENTS.md")
    for path, text in (("docs/STATUS.md", templates.STATUS_MD), ("PREFLIGHT.md", preflight.preflight_md()),
                       ("docs/GLOSSARY.md", templates.GLOSSARY_MD)):
        if not exists(path):
            plan.write(path, text, "kit doc")
    migrate.refuse_linked_inputs(root)
    migrate.move_backlog(root, plan)
    migrate.number_new_tickets(root, plan, load_text(plan.writes.get("kit-settings") or read("kit-settings") or ""))
    migrate.move_overview(root, plan)
    migrate.move_changelog(root, plan)
    if not exists(generate.OVERVIEW_DIR) and dirs:
        for d in dirs:
            name = generate.slug(d.rstrip("/"))
            plan.write("%s/%s.md" % (generate.OVERVIEW_DIR, name), templates.OVERVIEW_AREA.format(title=d.rstrip("/"), covers=d),
                       "code overview area")
    for keep in (generate.CHANGELOG_DIR + "/.gitkeep", generate.BACKLOG_DIR + "/.gitkeep"):
        if not exists(os.path.dirname(keep)):
            plan.write(keep, "", "per-PR files go here")
    readme = read("README.md")
    if readme is None:
        plan.write("README.md", templates.README_MD.format(name=os.path.basename(os.path.abspath(root)), nodes=mermaid_nodes(dirs)), "README")
    elif "```mermaid" not in readme:
        plan.write("README.md", readme.rstrip("\n") + "\n" + templates.README_DIAGRAM.format(nodes=mermaid_nodes(dirs)),
                   "starter diagram; make it show how the areas connect")
    ignore = read(".gitignore") or ""
    if proofs.EVIDENCE_DIR + "/" not in ignore.split("\n"):
        plan.write(".gitignore", (ignore.rstrip("\n") + "\n" if ignore.strip() else "") + proofs.EVIDENCE_DIR + "/\n",
                   "kit test-drive's evidence stays out of git")
    if not exists(".github/workflows/kit-quick-check.yml"):
        plan.write(".github/workflows/kit-quick-check.yml", templates.QUICK_CHECK_WORKFLOW, "quick check in GitHub Actions")
    migrate.follow_links(root, plan)
    settings_text = plan.writes.get("kit-settings") or read("kit-settings") or ""
    settings = load_text(settings_text)
    old_todo = read("kit-todo") or ""
    listed = {(r.opts.get("rule"), r.opts.get("file")) for r in parse_rows(old_todo, "kit-todo") if r.kind == "todo"}
    violations = [v for v in existing_violations(root, [r for r in settings.rows if r.kind in rules.RULE_KINDS], plan) if v not in listed]
    if violations:
        deadline = deadline or (datetime.date.today() + datetime.timedelta(days=14)).isoformat()
        lines = ["# Owner-only. Migration to-do list: existing violations the Owner accepted item by item, each with a reason.",
                 "# New code cannot add violations. The project is not compliant until this list is empty.",
                 "deadline %s" % deadline]
        if old_todo:
            lines = [old_todo.rstrip("\n")]
        lines += ['todo rule="%s" file=%s reason="existing before kit install"' % violation for violation in violations]
        plan.write("kit-todo", "\n".join(lines) + "\n", "%d existing violation(s)" % len(violations))
    if uses_old_kit:
        migrate.note_old_kit_calls(root, plan)
    migrate.check_destinations(root, plan)
    if shared_hooks(root):
        plan.blockers.append(SHARED_HOOKS % shared_hooks(root))
    for path, _, kept in hook_changes(root):
        plan.actions.append(("hook", os.path.basename(path) + (" (the one there now is kept as %s)" % os.path.basename(kept) if kept else "")))
    plan.actions.append(("build", "the backlog and overview indexes, and the kit's own blocks in README.md, AGENTS.md and docs/STATUS.md"))
    for path, count, total in hot_files(root):
        plan.notes.append("Hot file: %s changed in %d of the last %d commits; consider one file per PR for it." % (path, count, total))
    plan.notes.append("Install the git hooks in each clone: `python3 kit.pyz install --hooks-only`.")
    if not (public_key or old_lock.get("public-key")):
        plan.notes.append("kit.lock has no public key yet: after `kit host setup`, put the Gatekeeper's public key in it (Owner).")
    return plan


def drop_empty_folders(root: str, folder: str) -> None:
    while folder != generate.BACKLOG_DIR and not os.listdir(os.path.join(root, folder)):
        os.rmdir(os.path.join(root, folder))
        folder = os.path.dirname(folder)


def apply(root: str, plan: Plan, pyz: bytes) -> List[str]:
    """Write every new file, read the moved ones back, and only then remove or replace an old one, so a write that fails
    loses nothing."""
    touched = []
    replaced = [path for path in plan.writes if path in plan.moves or path.endswith("@link")]
    for path in [p for p in plan.writes if p not in replaced]:
        generate.write_file(root, path, pyz if path == "kit.pyz" else plan.writes[path])
        touched.append(path)
    for old, new in plan.moves.items():
        if migrate.read(root, new) != plan.writes[new]:
            raise errors.KitError("%s was not written in full, so %s was left as it is; nothing was removed" % (new, old))
    for path in plan.removals:
        full = os.path.join(root, path)
        if os.path.isdir(full) and not os.path.islink(full):
            shutil.rmtree(full)
        elif os.path.lexists(full):
            os.unlink(full)
        touched.append(path)
        if path.startswith(generate.BACKLOG_DIR + "/"):
            drop_empty_folders(root, os.path.dirname(path))
    for path in replaced:
        target = path.replace("@link", "")
        if target == path:
            generate.write_file(root, path, plan.writes[path])
        elif not os.path.lexists(os.path.join(root, target)):
            os.symlink(plan.writes[path], os.path.join(root, target))
        touched.append(target)
    touched += generate.generate(root, tidy=False)
    install_hooks(root)
    return sorted(set(touched))


def shared_hooks(root: str) -> str:
    """The folder git runs this repo's hooks from when it is outside the repo, so other repos may use it too, or ""."""
    hooks = os.path.realpath(os.path.join(root, gitutil.out(["rev-parse", "--git-path", "hooks"], cwd=root)))
    homes = [os.path.realpath(root), os.path.realpath(os.path.join(root, gitutil.out(["rev-parse", "--git-common-dir"], cwd=root)))]
    return "" if any(hooks.startswith(home + os.sep) for home in homes) else hooks


SHARED_HOOKS = ("git runs this repo's hooks from %s, which other repos may share, and install would replace them; give this repo its own "
                "hooks folder first (a symlinked hooks folder or git's core.hooksPath setting points there).")


def hook_changes(root: str) -> List[Tuple[str, str, str]]:
    """(hook path, its new text, where the hook there now is kept or "") for each git hook that is not the kit's own yet."""
    hooks = os.path.join(root, gitutil.out(["rev-parse", "--git-path", "hooks"], cwd=root))
    changes = []
    for name, text in (("pre-commit", templates.PRE_COMMIT_HOOK), ("pre-push", templates.PRE_PUSH_HOOK)):
        path, kept, number = os.path.join(hooks, name), "", 2
        own = False
        if os.path.isfile(path) and not os.path.islink(path):
            with open(path, encoding="utf-8", errors="replace") as handle:
                own = handle.read() == text
        if own and os.access(path, os.X_OK):
            continue
        if os.path.lexists(path) and not own:
            kept = path + ".before-kit"
            while os.path.lexists(kept):
                kept, number = "%s.before-kit-%d" % (path, number), number + 1
        changes.append((path, text, kept))
    return changes


def install_hooks(root: str) -> List[str]:
    written = []
    if shared_hooks(root):
        raise errors.KitError(SHARED_HOOKS % shared_hooks(root))
    for path, text, kept in hook_changes(root):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if kept:
            os.rename(path, kept)
        with open(path, "w") as handle:
            handle.write(text)
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        written.append(path)
    return written


def render(plan: Plan, dry_run: bool) -> str:
    lines = ["kit install%s:" % (" --dry-run (nothing written)" if dry_run else "")]
    lines += ["  %-6s %s" % action for action in plan.actions]
    if plan.notes:
        lines += ["", "Notes:"] + ["  - " + n for n in plan.notes]
    if plan.blockers:
        lines += ["", "Install stops until these are fixed:"] + ["  - " + b for b in plan.blockers]
    return "\n".join(lines)
