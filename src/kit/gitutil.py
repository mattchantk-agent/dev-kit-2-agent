"""Thin wrappers over the git command line."""
import contextlib
import os
import shutil
import subprocess
import tempfile
import threading
from typing import Dict, List, Optional

from kit import errors

RUN_AS = threading.local()


def run_as() -> List[str]:
    """This thread's stack of users that `as_user` runs git as."""
    if not hasattr(RUN_AS, "users"):
        RUN_AS.users = []
    return RUN_AS.users


@contextlib.contextmanager
def as_user(user: str):
    """Run every git command this thread makes in the block as user (sudo -n -u user -H), so an admin reads another
    user's clone as its owner: git never runs as root on a repo whose config that user controls."""
    run_as().append(user)
    try:
        yield
    finally:
        run_as().pop()


def git_argv(args: List[str], env: Optional[Dict[str, str]] = None) -> List[str]:
    users = run_as()
    if not users:
        return ["git"] + args
    if env:
        raise errors.KitError("git %s as %s: an environment would go on the sudo command line, where ps shows it; "
                              "run it as this user instead" % (args[0] if args else "", users[-1]))
    return ["sudo", "-n", "-u", users[-1], "-H", "--", "git"] + args


def run(args: List[str], cwd: Optional[str] = None, check: bool = True, env: Optional[Dict[str, str]] = None,
        input_text: Optional[str] = None) -> subprocess.CompletedProcess:
    full_env = None
    if env:
        full_env = dict(os.environ)
        full_env.update(env)
    proc = subprocess.run(git_argv(args, env), cwd=cwd, capture_output=True, text=True, env=full_env, input=input_text)
    if check and proc.returncode != 0:
        raise errors.KitError("git %s failed: %s" % (" ".join(args[:3]), (proc.stderr or proc.stdout).strip()[:500]))
    return proc


def out(args: List[str], cwd: Optional[str] = None, env: Optional[Dict[str, str]] = None) -> str:
    return run(args, cwd=cwd, env=env).stdout.strip()


def toplevel(cwd: Optional[str] = None) -> str:
    proc = run(["rev-parse", "--show-toplevel"], cwd=cwd, check=False)
    if proc.returncode != 0:
        raise errors.KitError("this folder is not inside a git repository. `cd` into your project folder (the one with kit-settings), then run the same command again")
    return proc.stdout.strip()


def rev(ref: str, cwd: Optional[str] = None) -> Optional[str]:
    proc = run(["rev-parse", "--verify", "--quiet", ref + "^{object}"], cwd=cwd, check=False)
    return proc.stdout.strip() or None


def path_hash(treeish: str, path: str, cwd: Optional[str] = None) -> Optional[str]:
    """git's own hash for a folder (tree) or file (blob) at treeish; None when the path is absent."""
    proc = run(["rev-parse", "--verify", "--quiet", "%s:%s" % (treeish, path.rstrip("/"))], cwd=cwd, check=False)
    return proc.stdout.strip() or None


def show(treeish: str, path: str, cwd: Optional[str] = None) -> Optional[str]:
    proc = run(["show", "%s:%s" % (treeish, path)], cwd=cwd, check=False)
    return proc.stdout if proc.returncode == 0 else None


def show_bytes(treeish: str, path: str, cwd: Optional[str] = None) -> Optional[bytes]:
    proc = subprocess.run(git_argv(["show", "%s:%s" % (treeish, path)]), cwd=cwd, capture_output=True)
    return proc.stdout if proc.returncode == 0 else None


def changed_paths(base: str, head: str = "HEAD", cwd: Optional[str] = None) -> List[str]:
    """Every path added, removed, edited or renamed (both names) between the merge base and head."""
    text = out(["diff", "--name-status", "-M", "%s...%s" % (base, head)], cwd=cwd)
    paths = []
    for line in text.splitlines():
        parts = line.split("\t")
        paths.extend(parts[1:])
    return sorted(set(paths))


def working_changes(cwd: Optional[str] = None) -> List[str]:
    """Paths changed in the working tree and index against HEAD, plus untracked files."""
    tracked = out(["diff", "--name-only", "HEAD"], cwd=cwd).splitlines()
    untracked = out(["ls-files", "--others", "--exclude-standard"], cwd=cwd).splitlines()
    return sorted(set(p for p in tracked + untracked if p))


def tracked_files(cwd: Optional[str] = None) -> List[str]:
    return [p for p in run(["ls-files", "-z"], cwd=cwd).stdout.split("\0") if p]


def is_linked_worktree(cwd: Optional[str] = None) -> bool:
    git_dir = os.path.realpath(os.path.join(cwd or ".", out(["rev-parse", "--git-dir"], cwd=cwd)))
    common = os.path.realpath(os.path.join(cwd or ".", out(["rev-parse", "--git-common-dir"], cwd=cwd)))
    return git_dir != common


def worktree_count(cwd: Optional[str] = None) -> int:
    return sum(1 for line in out(["worktree", "list", "--porcelain"], cwd=cwd).splitlines() if line.startswith("worktree "))


def current_branch(cwd: Optional[str] = None) -> str:
    return out(["rev-parse", "--abbrev-ref", "HEAD"], cwd=cwd)


def working_tree_hash(root: str) -> str:
    """Tree hash of the working tree as it is now (tracked and untracked, minus ignored), via a private temporary index
    so the real index is never touched and parallel runs in one repo cannot collide."""
    folder = tempfile.mkdtemp(prefix="kit-index-", dir=out(["rev-parse", "--absolute-git-dir"], cwd=root))
    env = {"GIT_INDEX_FILE": os.path.join(folder, "index")}
    try:
        if rev("HEAD", cwd=root):
            run(["read-tree", "HEAD"], cwd=root, env=env)
        run(["add", "-A", "."], cwd=root, env=env)
        return out(["write-tree"], cwd=root, env=env)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def path_hashes_now(root: str, paths: List[str]) -> Dict[str, str]:
    """git's hash of each path as the folder is now (tracked and untracked, minus ignored; "absent" when missing),
    without touching the real index. A folder outside any git repository (a scratch copy) is hashed in a throwaway
    object store."""
    inside = run(["rev-parse", "--show-toplevel"], cwd=root, check=False)
    if inside.returncode == 0 and os.path.realpath(inside.stdout.strip()) == os.path.realpath(root):
        tree = working_tree_hash(root)
        return {path: path_hash(tree, path, cwd=root) or "absent" for path in paths}
    scratch = tempfile.mkdtemp(prefix="kit-tree-hash-")
    try:
        env = {"GIT_DIR": scratch, "GIT_WORK_TREE": root}
        run(["init", "-q", "--bare", scratch], cwd=root)
        run(["add", "-A", "."], cwd=root, env=env)
        tree = out(["write-tree"], cwd=root, env=env)
        return {path: (run(["rev-parse", "--verify", "--quiet", "%s:%s" % (tree, path.rstrip("/"))], cwd=root, env=env,
                           check=False).stdout.strip() or "absent") for path in paths}
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
