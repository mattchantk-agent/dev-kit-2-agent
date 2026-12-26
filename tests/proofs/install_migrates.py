"""Proof for "install migrates": a made-up iOS repo on dev-kit 1.x with a hand-written overview, a backlog in per-kind folders
and a changelog runs `kit install --dry-run` and then `kit install`; every hand-written line is still in the repo, the links
work, and the installed kit's own quick check passes.
Writes $KIT_EVIDENCE_DIR/install-migrates.log."""
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import old_repo
from harness import git, pyz

LINK = re.compile(r"\]\(([^)#\s]+)")
MOVES = ("kit.env -> docs/archive/dev-kit-1/kit.env.txt", "kit.ios.env -> docs/archive/dev-kit-1/kit.ios.env.txt",
         "docs/backlog/APP/APP-036.md -> docs/backlog/APP-036-keep-missed-photos-3-days.md",
         "docs/backlog/SEC/SEC-001.md -> docs/backlog/SEC-001-check-the-request-signature.md",
         "docs/BACKLOG.md -> docs/backlog/archive/legacy-backlog.md", "docs/CODE_OVERVIEW.md -> docs/CODE_OVERVIEW_DETAILS.md")
HAND_WRITTEN = ("The server never sees a photo.", "After these: the \"Later\" list", "- Second entry.", "- First entry.",
                "refuse unsigned calls.", "Read [the design]", "KIT_LAYOUT_JOBS=3")


def main() -> int:
    out_dir = os.environ.get("KIT_EVIDENCE_DIR") or os.getcwd()
    os.makedirs(out_dir, exist_ok=True)
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@example.invalid")
    kit = pyz()
    with tempfile.TemporaryDirectory(prefix="kit-proof-migrate-") as folder:
        root = old_repo.make(folder)

        def run(*args: str) -> subprocess.CompletedProcess:
            return subprocess.run([sys.executable] + list(args), cwd=root, env=env, capture_output=True, text=True)

        def text(path: str) -> str:
            with open(os.path.join(root, path), encoding="utf-8") as handle:
                return handle.read()

        dry = run(kit, "install", "--dry-run", "--owner", "o", "--agent", "a", "--pyz", kit)
        untouched = git(["status", "--porcelain"], root) == ""
        done = run(kit, "install", "--owner", "o", "--agent", "a", "--pyz", kit)
        check = run("kit.pyz", "check", "--level", "quick-check", "--base", "main")
        tracked = git(["ls-files"], root).splitlines()
        everything = "\n".join(text(p) for p in tracked if p != "kit.pyz" and not os.path.islink(os.path.join(root, p)))
        lost = [line for line in HAND_WRITTEN if line not in everything]
        broken = [(p, target) for p in tracked if p.endswith(".md") for target in LINK.findall(text(p))
                  if "://" not in target and not os.path.exists(os.path.join(root, os.path.dirname(p), target))]
        moves = [[l.split(None, 1)[1].split(" (")[0] for l in run_.stdout.splitlines() if l.startswith("  move")] for run_ in (dry, done)]
        index, todo, settings = text("docs/BACKLOG.md"), text("kit-todo"), text("kit-settings")
        checks = [("the dry run and the install both succeed", dry.returncode == 0 and done.returncode == 0, dry.stderr + done.stderr),
                  ("the dry run changed nothing", untouched, ""),
                  ("the dry run lists the six expected moves and the install makes the same ones",
                   all(sorted(found) == sorted(MOVES) for found in moves), moves),
                  ("every hand-written line is still in the repo", not lost, lost),
                  ("all three tickets are in the backlog index", all(c in index for c in ("APP-036", "SEC-001", "OPS-009")), index.count("| [")),
                  ("every relative link still points at a file", not broken, broken),
                  ("kit-todo lists only the script that calls xcodebuild directly",
                   todo.count("\ntodo ") == 1 and "tools/raw_build.sh" in todo, todo.count("\ntodo ")),
                  ("the old checks became check rows, with no pytest row", "tools/test.sh" in settings and "pytest" not in settings, ""),
                  ("the installed kit's quick check passes", check.returncode == 0, check.returncode)]
        log = ["== kit install --dry-run", dry.stdout, "== docs/BACKLOG.md after the install", index, "== docs/CODE_OVERVIEW.md after the install",
               text("docs/CODE_OVERVIEW.md"), "== kit-todo", todo, "== kit check --level quick-check", check.stdout + check.stderr, "== checks"]
    log += ["%s  %s%s" % ("PASS" if ok else "FAIL", what, "" if ok else ": %s" % (got,)) for what, ok, got in checks]
    with open(os.path.join(out_dir, "install-migrates.log"), "w", encoding="utf-8") as handle:
        handle.write("\n".join(log) + "\n")
    print("\n".join(log[-len(checks):]))
    return 0 if all(ok for _, ok, _ in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
