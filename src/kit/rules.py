"""The rules checker: `forbid`, `restrict`, `also-update` and `no-skip` rows from kit-settings, run over git grep.

Every rule names its scope (`in=`, or `when=` for also-update). Patterns are exact text, or a regex with `regex=yes`.
A `forbid` row's `allow=` lists exact texts, with commas between and each the start of a word, that are fine although they contain the pattern (`kit ios xcodebuild ` for
`xcodebuild `).
A violation listed in the migration to-do list (`kit-todo`) is reported but does not fail; any other one fails.
"""
import fnmatch
import re
import subprocess
from typing import Dict, Iterable, List, Optional, Set

from kit import errors
from kit.settings import Row

RULE_KINDS = ("forbid", "restrict", "also-update", "no-skip")
NO_SKIP_MARKERS = [
    "eslint-disable", "test.skip", "it.skip", "describe.skip", "xit(", "xdescribe(", "@pytest.mark.skip",
    "pytest.skip(", "unittest.skip", "noqa", "@ts-ignore", "@ts-nocheck", "XCTSkip", "t.Skip(",
]
TOOL_PRAGMA = re.compile(r"^(?:#\s*(?:noqa\b|type:\s*ignore\b|pragma:|pylint:\s*disable|mypy:|fmt:\s*(?:off|on|skip)\b|shellcheck\s+disable=|"
                         r"rubocop:(?:disable|enable))|//(?:go:|line\s|nolint\b|\s*(?:eslint-|@ts-(?:expect-error|ignore|nocheck)|"
                         r"swiftlint:|prettier-ignore|istanbul\s+ignore|NOLINT))|/\*\s*(?:eslint|istanbul|prettier-ignore|@ts-))")
NEVER_SCANNED = {"kit-settings", "kit-todo", "kit.lock", "kit.pyz"}
BROAD_SCOPES = {"", ".", "./", "*", "**", "**/*", "/"}


class Violation:
    def __init__(self, rule: Row, path: str, line: int, message: str):
        self.rule = rule
        self.path = path
        self.line = line
        self.message = message

    @property
    def rule_id(self) -> str:
        return rule_id(self.rule)

    def text(self) -> str:
        where = "%s:%d" % (self.path, self.line) if self.line else self.path
        return "%s: %s (rule `%s`, %s)" % (where, self.message, self.rule_id, self.rule.where())


def rule_id(row: Row) -> str:
    if row.kind == "no-skip":
        return "no-skip:" + ",".join(row.list_opt("in"))
    return "%s:%s" % (row.kind, row.name)


def validate_row(row: Row) -> None:
    scope_key = "when" if row.kind == "also-update" else "in"
    if not row.list_opt(scope_key):
        raise errors.KitError("%s: `%s` needs a scope: add %s=<folders or globs>" % (row.where(), row.kind, scope_key))
    if row.kind != "no-skip" and not row.name:
        raise errors.KitError("%s: `%s` needs a pattern or file name right after the kind" % (row.where(), row.kind))
    if "allow" in row.opts and (row.kind != "forbid" or row.opts.get("regex") == "yes" or any(row.name not in text for text in row.list_opt("allow"))):
        raise errors.KitError("%s: allow= works on a `forbid` row without regex=yes, and each text in it must contain the forbidden text" % row.where())
    for key in ("in", "when", "except"):
        for spec in row.list_opt(key):
            if spec.startswith("/") or ".." in spec.split("/"):
                raise errors.KitError("%s: scope `%s` must be a path inside the repo" % (row.where(), spec))


def path_matches(path: str, spec: str) -> bool:
    if spec in BROAD_SCOPES:
        return True
    if any(char in spec for char in "*?["):
        if fnmatch.fnmatchcase(path, spec):
            return True
        return "/" not in spec and fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], spec)
    if spec.endswith("/"):
        return path.startswith(spec)
    return path == spec or path.startswith(spec + "/")


def in_any(path: str, specs: Iterable[str]) -> bool:
    return any(path_matches(path, spec) for spec in specs)


def grep(root: str, pattern: str, regex: bool, ignore_case: bool = False) -> List[tuple]:
    args = ["git", "grep", "-n", "-I", "--null", "--untracked", "-E" if regex else "-F"]
    if ignore_case:
        args.append("-i")
    args += ["-e", pattern, "--", "."]
    proc = subprocess.run(args, cwd=root, capture_output=True)
    if proc.returncode not in (0, 1):
        raise errors.KitError("git grep failed for pattern %r: %s" % (pattern, proc.stderr.decode(errors="replace").strip()))
    hits = []
    for raw in proc.stdout.decode("utf-8", "replace").splitlines():
        parts = raw.split("\0", 2)
        if len(parts) == 3 and parts[0] not in NEVER_SCANNED:
            hits.append((parts[0], int(parts[1]), parts[2]))
    return hits


def forbidden(row: Row, text: str) -> bool:
    allowed = row.list_opt("allow")
    for fine in allowed:
        text = re.sub(r"(?<![\w.-])" + re.escape(fine), "\0", text)
    return not allowed or row.name in text


def reaches(row: Row, path: str) -> bool:
    """True when a forbid, restrict or no-skip row can fail a file at this path."""
    inside = in_any(path, row.list_opt("in"))
    return (not inside if row.kind == "restrict" else inside) and not in_any(path, row.list_opt("except"))


def check_rules(root: str, rows: List[Row], changed: Optional[Set[str]] = None) -> List[Violation]:
    """All violations. `changed` limits forbid/restrict/no-skip to those files and enables also-update."""
    found = []
    for row in rows:
        if row.kind not in RULE_KINDS:
            continue
        excepts = row.list_opt("except")
        regex = row.opts.get("regex") == "yes"
        wanted = (lambda path: changed is None or path in changed)
        if row.kind == "forbid":
            scope = row.list_opt("in")
            for path, line, text in grep(root, row.name, regex):
                if wanted(path) and reaches(row, path) and forbidden(row, text):
                    found.append(Violation(row, path, line, row.opts.get("msg") or
                                           "`%s` is not allowed in %s; remove it" % (row.name, ", ".join(scope))))
        elif row.kind == "restrict":
            allowed = row.list_opt("in")
            for path, line, _ in grep(root, row.name, regex):
                if wanted(path) and reaches(row, path):
                    found.append(Violation(row, path, line, row.opts.get("msg") or
                                           "`%s` may only appear in %s; call it through there" % (row.name, ", ".join(allowed))))
        elif row.kind == "no-skip":
            scope = row.list_opt("in")
            markers = row.list_opt("markers") or NO_SKIP_MARKERS
            for marker in markers:
                for path, line, text in grep(root, marker, False):
                    if not starts_a_word(text, marker):
                        continue
                    if wanted(path) and reaches(row, path):
                        found.append(Violation(row, path, line, row.opts.get("msg") or
                                               "`%s` skips a lint or test; fix the cause instead of skipping it" % marker))
        elif row.kind == "also-update" and changed is not None:
            trigger = sorted(p for p in changed if in_any(p, row.list_opt("when")) and not in_any(p, excepts) and p != row.name)
            if trigger and row.name not in changed:
                found.append(Violation(row, trigger[0], 0, row.opts.get("msg") or
                                       "a change under %s must also update %s; update it in this PR" % (", ".join(row.list_opt("when")), row.name)))
    unique: Dict[tuple, Violation] = {}
    for violation in found:
        unique.setdefault((violation.rule_id, violation.path, violation.line), violation)
    return sorted(unique.values(), key=lambda v: (v.path, v.line, v.rule_id))


def starts_a_word(text: str, marker: str) -> bool:
    """True when the marker appears on its own, not as the tail of a longer name (`xit(` inside `sys.exit(`)."""
    start = text.find(marker)
    while start != -1:
        if start == 0 or not (text[start - 1].isalnum() or text[start - 1] in "_.") or not marker[0].isalnum():
            return True
        start = text.find(marker, start + 1)
    return False


def split_by_todo(violations: List[Violation], todo_rows: List[Row]) -> tuple:
    """(new violations, tolerated ones listed in the to-do list)."""
    listed = {(row.opts.get("rule", ""), row.opts.get("file", "")) for row in todo_rows if row.kind == "todo"}
    new, tolerated = [], []
    for violation in violations:
        (tolerated if (violation.rule_id, violation.path) in listed else new).append(violation)
    return new, tolerated
