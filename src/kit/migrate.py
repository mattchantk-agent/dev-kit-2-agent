"""What `kit install` does with content a repo already has: move it into the 2.0 layout, never overwrite it.

Tickets in docs/backlog/<KIND>/ become docs/backlog/<CODE>-<slug>.md with their table row's owner, impact, effort and
order as fields; the hand-kept table, a hand-written code overview, a changelog with no dated entries and the 1.x
settings files are kept under a new name. Links to anything that moved follow it, in every Markdown file. What cannot be
moved reliably stays where it is and is named in the install notes. `Plan` is shared by the dry run and the real run.
"""
import os
import posixpath
import re
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import unquote

from kit import checks, errors, generate, gitutil, roller, rules
from kit.settings import Settings, parse_rows

OLD_KIT = "kit"
OLD_SETTINGS = ("kit.env", "kit.ios.env", "kit.env.example")
OLD_SETTINGS_ARCHIVE = "docs/archive/dev-kit-1"
OLD_KIT_CALL = r"(^|[^A-Za-z0-9_-])(kit/(tools|ios|ops|roles)/|kit(\.ios)?\.env)"
LEGACY_BACKLOG = generate.BACKLOG_ARCHIVE + "/legacy-backlog.md"
LEGACY_CHANGELOG = generate.CHANGELOG_ARCHIVE + "/before-kit-2.md"
INPUT_FOLDERS = (generate.BACKLOG_DIR, generate.BACKLOG_ARCHIVE, generate.CHANGELOG_ARCHIVE, generate.CHANGELOG_DIR, generate.OVERVIEW_DIR,
                 generate.OVERVIEW_NOTES_DIR)
JUNK = re.compile(r"(^|/)(\.DS_Store|__pycache__/[^/]+\.py[co])$")
CODE = re.compile(r"\b([A-Z][A-Z0-9]*-\d+)\b")
TICKET_FILE = re.compile(r"^([A-Z][A-Z0-9]*-\d+)(?:-.+)?\.md$")
FINISHED = re.compile(r"[#\s]*(recently )?(done|closed|completed?|finished|shipped)( (items|tickets|work))?( \(.*\))?[:#\s]*", re.I)
LINK = re.compile(r"(\]\(\s*|^\[[^\]]+\]:\s+|\b(?:src|href)=\")(?:<([^>\n]+)>|"
                  r"((?:[^()\s<>\"]|\((?:[^()\s<>\"]|\([^()\s<>\"]*\))*\))+))", re.M)
ELSEWHERE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:|/|#")
GENERATED_BACKLOG = re.compile(r"^Generated from `docs/backlog/` \(one file per ticket;", re.M)
CODE_TEXT = re.compile(r"^[ \t]*(?P<fence>`{3,}|~{3,})[^\n]*\n(?:.*?^[ \t]*(?P=fence)[`~]*[ \t]*\r?$|.*\Z)"
                       r"|(?<!`)(?P<ticks>`+)(?!`)(?:(?!\n\s*\n).)+?(?<!`)(?P=ticks)(?!`)", re.M | re.S)
KIT_CHECKS = re.compile(r"^[ \t]*(?:export[ \t]+)?KIT_CHECKS=(?:\"((?:[^\"\\]|\\.)*)\"|'([^']*)'|(\S*))", re.M)
SHOWN = 12


class Plan:
    def __init__(self) -> None:
        self.actions: List[Tuple[str, str]] = []
        self.writes: Dict[str, str] = {}
        self.removals: List[str] = []
        self.moves: Dict[str, str] = {}
        self.link_moves: Dict[str, str] = {}
        self.created: List[str] = []
        self.old_codes: List[str] = []
        self.anchors: Dict[Tuple[str, str], str] = {}
        self.notes: List[str] = []
        self.blockers: List[str] = []

    def write(self, path: str, text: str, why: str) -> None:
        self.writes[path] = text
        self.actions.append(("write", "%s (%s)" % (path, why)))

    def remove(self, path: str, why: str) -> None:
        self.removals.append(path)
        self.actions.append(("remove", "%s (%s)" % (path, why)))

    def move(self, old: str, new: str, text: str, why: str, links: bool = True, replaced: bool = False) -> None:
        """Keep old's content as new. `links`: links to old follow it. `replaced`: the kit writes a new file at old."""
        self.writes[new] = text
        self.created.append(new)
        self.moves[old] = new
        if links:
            self.link_moves[old] = new
        if not replaced:
            self.removals.append(old)
        self.actions.append(("move", "%s -> %s (%s)" % (old, new, why)))

    def goes(self, path: str) -> bool:
        return any(path == gone or path.startswith(gone + "/") for gone in self.removals)


def shown(names: List[str]) -> str:
    return ", ".join(names[:SHOWN]) + (" and %d more" % (len(names) - SHOWN) if len(names) > SHOWN else "")


def linked(root: str, path: str) -> str:
    """The first part of path that is a symlink, or ""."""
    parts = path.split("/")
    return next((part for part in ("/".join(parts[:n]) for n in range(1, len(parts) + 1)) if os.path.islink(os.path.join(root, part))), "")


def read(root: str, path: str) -> Optional[str]:
    full = os.path.join(root, path)
    if linked(root, path):
        raise errors.KitError("%s is a symlink or is in a symlinked folder, and what it points at may be private or outside the "
                              "repo; put a real file there and run this again" % path)
    if not os.path.isfile(full):
        return None
    try:
        with open(full, encoding="utf-8", newline="") as handle:
            return handle.read()
    except UnicodeDecodeError:
        raise errors.KitError("%s is not UTF-8 text, so kit cannot move or update it; save it as UTF-8 and run this again" % path)


def free_path(root: str, plan: Plan, path: str) -> str:
    stem, ext = posixpath.splitext(path)
    number, candidate = 2, path
    while candidate in plan.writes or os.path.lexists(os.path.join(root, candidate)):
        candidate, number = "%s-%d%s" % (stem, number, ext), number + 1
    return candidate


def is_old_kit(root: str) -> bool:
    """True only with a 1.x version, the tools folder and a 1.x settings file: install deletes this folder, and a product may
    have a `kit/` of its own."""
    return looks_like_old_kit(root) and bool(re.match(r"v?1\.\d+", read(root, OLD_KIT + "/VERSION") or "")) and any(
        os.path.lexists(os.path.join(root, name)) for name in OLD_SETTINGS)


def looks_like_old_kit(root: str) -> bool:
    folder = os.path.join(root, OLD_KIT)
    return os.path.isfile(os.path.join(folder, "VERSION")) and os.path.isdir(os.path.join(folder, "tools"))


def differs_from_head(root: str, path: str) -> List[str]:
    """Files at or under path whose content is not the committed one, found by hash: `git status` says nothing about a file
    marked assume-unchanged or skip-worktree."""
    if gitutil.rev("HEAD", cwd=root) is None:
        return []
    committed = {}
    for entry in gitutil.run(["ls-tree", "-r", "-z", "HEAD", "--", path], cwd=root).stdout.split("\0"):
        about, _, name = entry.partition("\t")
        if about.startswith("100") and os.path.isfile(os.path.join(root, name)) and not linked(root, name):
            committed[name] = about.split()[2]
    return [name for name, digest in committed.items() if gitutil.run(["hash-object", "--", name], cwd=root).stdout.strip() != digest]


def remove_old_kit(root: str, plan: Plan) -> None:
    head = gitutil.rev("HEAD", cwd=root)
    plan.remove(OLD_KIT, "the old dev-kit 1.x folder" + ("; still in git at %s" % head[:10] if head else ""))
    status = gitutil.run(["status", "--porcelain", "-z", "--no-renames", "--ignored", "--untracked-files=all", "--", OLD_KIT], cwd=root).stdout
    unsaved = [entry[3:] for entry in status.split("\0") if entry and not JUNK.search(entry[3:])]
    unsaved += [name for name in differs_from_head(root, OLD_KIT) if name not in unsaved]
    if unsaved:
        plan.blockers.append("%s/ has files or edits that are not in git, and install deletes that folder: %s. "
                             "Commit them or move them out first." % (OLD_KIT, shown(unsaved)))


def move_old_settings(root: str, plan: Plan) -> str:
    """Archive the 1.x settings files. Returns their KIT_CHECKS value ("" when none), the last file winning as in 1.x."""
    tracked, value = set(gitutil.tracked_files(root)), ""
    for name in OLD_SETTINGS:
        if not os.path.lexists(os.path.join(root, name)):
            continue
        if name not in tracked:
            plan.notes.append("%s is not in git, so it stays and nothing in it is copied; 2.0 does not read it. Copy what you need "
                              "(such as KIT_CHECKS lines, as check rows), then delete it." % name)
            continue
        if gitutil.run(["status", "--porcelain", "--", name], cwd=root).stdout.strip() or differs_from_head(root, name):
            plan.blockers.append("%s has edits that are not in git, and install would commit them in its archive; commit or undo them first." % name)
            continue
        text = read(root, name)
        if text is None:
            continue
        if name != "kit.env.example":
            for match in KIT_CHECKS.finditer(text):
                value = next((g for g in match.groups() if g is not None), "")
        plan.move(name, free_path(root, plan, "%s/%s.txt" % (OLD_SETTINGS_ARCHIVE, name)), text,
                  "2.0 reads kit-settings instead")
    return value


def check_rows(value: str, queue: str, plan: Plan) -> List[str]:
    """One `check` row per KIT_CHECKS line. Lines that call the old kit or use a shell variable are named, not guessed."""
    rows, left, names = [], [], set(checks.BUILTIN)
    for line in (l.strip() for l in value.splitlines()):
        if not line or line.startswith("#"):
            continue
        if re.search(OLD_KIT_CALL, line) or "$" in line:
            left.append(line)
            continue
        script = re.sub(r"^(?:\S*/)?(?:python3?|sh|bash|swift|node)\s+(?:-\S+\s+)*", "", line)
        base = generate.slug(script.split()[0] if script else line, 32)
        name, number = base, 2
        while name in names:
            name, number = "%s-%d" % (base, number), number + 1
        names.add(name)
        rows.append('check    %-6s run="%s"   queue=%s' % (name, line.replace("\\", "\\\\").replace('"', '\\"'), queue))
    if rows:
        plan.notes.append("KIT_CHECKS became %d check row(s) in kit-settings with queue=%s%s" % (
            len(rows), queue, ": the Runner runs them; set queue=standard on those that also work on Linux, so the quick "
            "check runs them too." if queue == "heavy" else "."))
    if left:
        plan.notes.append("KIT_CHECKS lines that need the old kit or a shell variable were left out: %s" % "; ".join(left))
    return rows


def note_unused_checks(value: str, settings_text: str, plan: Plan) -> None:
    """Name the KIT_CHECKS lines that a kit-settings the repo already has does not run."""
    runs = {row.opts.get("run", "").strip() for row in parse_rows(settings_text, "kit-settings") if row.kind == "check"}
    missing = [line for line in (l.strip() for l in value.splitlines()) if line and not line.startswith("#") and line not in runs]
    if missing:
        plan.notes.append("kit-settings was there already, so install did not change it. These KIT_CHECKS lines have no check row in "
                          "it; add the ones you still need: %s" % "; ".join(missing))


def plain_cell(text: str) -> str:
    return re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text).replace("\\|", "|").strip()


def table_rows(text: str, repeated: Optional[List[str]] = None) -> Dict[str, Dict[str, str]]:
    """{code: fields} for the first table row that starts with each ticket code, in the order they are listed. The codes of
    later rows that use one again are added to `repeated`."""
    found: Dict[str, Dict[str, str]] = {}
    header: List[str] = []
    finished = False
    for line in CODE_TEXT.sub(lambda code: "" if code.group("fence") else code.group(0), text).splitlines():
        if line.startswith("#"):
            finished = bool(FINISHED.fullmatch(line))
        if not line.lstrip().startswith("|"):
            header = []
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip())[1:]]
        if not header:
            header = [c.lower() for c in cells]
            continue
        code = CODE.search(cells[0])
        if not code:
            continue
        if code.group(1) in found:
            if repeated is not None and code.group(1) not in repeated:
                repeated.append(code.group(1))
            continue
        named = dict(zip(header, (plain_cell(c) for c in cells)))
        title = named.get("item") or named.get("title") or (plain_cell(cells[1]) if len(cells) > 1 else "")
        row = {"title": title, "status": "done" if finished else "open", "priority": str(len(found) + 1)}
        row.update({key: named[key] for key in ("owner", "impact", "effort") if named.get(key, "") not in ("", "-", "\u2014")})
        found[code.group(1)] = row
    return found


def heading_match(text: str) -> Optional["re.Match"]:
    """The first `# ` heading that is not a line of a code block."""
    code = [match.span() for match in CODE_TEXT.finditer(text)]
    return next((m for m in re.finditer(r"^# +(.*?)[ \t\r]*$", text, re.M) if not any(a <= m.start() < b for a, b in code)), None)


def ticket_text(text: str, code: str, row: Dict[str, str]) -> str:
    """The ticket with its code out of the title (the index adds it) and the row's fields it does not have yet."""
    text = text.replace("\r\n", "\n")
    found = heading_match(text)
    title = re.sub(r"^%s(?![A-Za-z0-9])(?:[:\u2013\u2014]+|\s*[:.\u2013\u2014-]+(?=\s|$))?\s*" % re.escape(code), "", found.group(1)) if found else ""
    rest = [text[:found.start()].rstrip("\n"), text[found.end():].lstrip("\n") if text[:found.start()].strip() else text[found.end() + 1:]] if found else [text]
    have = generate.ticket_fields(text)[1]
    fields = ["%s: %s" % (key, row[key]) for key in ("status", "owner", "impact", "effort", "priority") if key in row and key not in have]
    body = "\n\n".join(part for part in rest if part.strip()).strip("\n")
    return "# %s\n\n%s\n%s" % (title or row.get("title") or code, "\n".join(fields), "\n" + body + "\n" if body else "")


def anchor(heading: str) -> str:
    """The fragment GitHub gives a heading."""
    return re.sub(r"[^\w\- ]", "", plain_cell(heading).lower()).replace(" ", "-")


def generator_inputs(root: str) -> List[str]:
    return [posixpath.join(folder, name) for folder in INPUT_FOLDERS for name in generate._list(root, folder)]


def refuse_linked_inputs(root: str) -> None:
    """Stop before any index is rendered when a file it is made from is a symlink: its target may be private."""
    found = sorted({linked(root, path) for path in generator_inputs(root)} - {""})
    if found:
        raise errors.KitError("kit install reads these for its indexes, and they are symlinks; put real files there: %s" % shown(found))


def number_new_tickets(root: str, plan: Plan, settings: Settings) -> None:
    """Give docs/backlog/new-*.md their numbers here, as the generator would, so the plan shows them and links follow."""
    planned = [posixpath.split(path) for path in plan.writes]
    names = generate._list(root, generate.BACKLOG_DIR) + [name for folder, name in planned if folder == generate.BACKLOG_DIR]
    archived = [read(root, "%s/%s" % (generate.BACKLOG_ARCHIVE, name)) or "" for name in generate._list(root, generate.BACKLOG_ARCHIVE)]
    archived += [plan.writes["%s/%s" % (folder, name)] for folder, name in planned if folder == generate.BACKLOG_ARCHIVE]
    archived.append("\n".join("## " + code for code in plan.old_codes))
    for name, numbered in generate.new_ticket_names(names, archived, settings).items():
        old = "%s/%s" % (generate.BACKLOG_DIR, name)
        plan.move(old, "%s/%s" % (generate.BACKLOG_DIR, numbered), read(root, old) or "", "its ticket number")


def move_backlog(root: str, plan: Plan) -> None:
    text = read(root, generate.BACKLOG)
    kept_by_hand = bool(text and text.strip()) and not generate.is_generated(root, generate.BACKLOG, text)
    repeated: List[str] = []
    rows = table_rows(text, repeated) if kept_by_hand and not GENERATED_BACKLOG.search(text) else {}
    files, others = [], []
    for top, dirs, names in os.walk(os.path.join(root, generate.BACKLOG_DIR)):
        folder = os.path.relpath(top, root).replace(os.sep, "/")
        dirs[:] = sorted(d for d in dirs if posixpath.join(folder, d) != generate.BACKLOG_ARCHIVE)
        for name in sorted(names):
            path = posixpath.join(folder, name)
            at_root = folder == generate.BACKLOG_DIR
            if at_root and (generate.TICKET_NAME.match(name) or generate.NEW_TICKET.match(name) or name.startswith(".")):
                continue
            (files if TICKET_FILE.match(name) else others).append(path)
    names_at_root = generate._list(root, generate.BACKLOG_DIR)
    taken: Set[str] = {"%s-%s" % m.groups() for m in (generate.TICKET_NAME.match(n) for n in names_at_root) if m}
    unlisted = []
    listed_flat = [code for code in rows if code in taken]
    code_of = {path: TICKET_FILE.match(posixpath.basename(path)).group(1) for path in files}
    twice = sorted({code for code in code_of.values() if code in taken or list(code_of.values()).count(code) > 1})
    taken.update(code_of.values())
    plan.old_codes = sorted(taken | set(rows))
    for path, code in code_of.items():
        if code in twice:
            others.append(path)
            continue
        row = dict(rows.get(code, {"status": "open"}))
        if any(FINISHED.fullmatch(part) for part in posixpath.dirname(path)[len(generate.BACKLOG_DIR):].split("/") if part):
            row["status"] = "done"
        elif rows and code not in rows:
            unlisted.append(code)
        old = read(root, path) or ""
        ticket = ticket_text(old, code, row)
        if heading_match(old):
            plan.anchors[(path, anchor(heading_match(old).group(1)))] = anchor(heading_match(ticket).group(1))
        new = "%s/%s-%s.md" % (generate.BACKLOG_DIR, code, generate.slug(generate.ticket_fields(ticket)[0]))
        plan.move(path, new, ticket, "ticket, one flat folder in 2.0")
    for path in [p for p in plan.moves if p.startswith(generate.BACKLOG_DIR + "/")]:
        folder = posixpath.dirname(path)
        while folder != generate.BACKLOG_DIR and not any(p.startswith(folder + "/") for p in others):
            plan.link_moves[folder] = generate.BACKLOG_DIR
            folder = posixpath.dirname(folder)
    if kept_by_hand:
        legacy = free_path(root, plan, LEGACY_BACKLOG)
        plan.move(generate.BACKLOG, legacy, text, "the hand-kept backlog; BACKLOG.md becomes a generated index", links=False, replaced=True)
        for code, row in rows.items():
            if code not in taken:
                body = "Only its row in the old table existed: [the old backlog](%s)." % posixpath.relpath(legacy, generate.BACKLOG_DIR)
                new = "%s/%s-%s.md" % (generate.BACKLOG_DIR, code, generate.slug(row["title"]))
                plan.write(new, ticket_text(body, code, row), "ticket from its row in the old table")
                plan.created.append(new)
        plan.notes.append("The old backlog's text and order are in %s. A ticket moved or made from its table has its place there as `priority:`. "
                          "Add any open item that has no ticket code with `kit backlog add`." % legacy)
    if listed_flat:
        plan.notes.append("These tickets were flat files already and are unchanged; copy over what only the old table says about them (owner, "
                          "impact, effort, order, done): %s" % ", ".join(listed_flat))
    if twice:
        plan.notes.append("More than one file has these ticket codes, so none of the files in subfolders moved; give each its own code and "
                          "move it to %s/ yourself: %s" % (generate.BACKLOG_DIR, ", ".join(twice)))
    if repeated:
        plan.notes.append("The old backlog's tables list these codes more than once; the first row was used, so compare the others in the "
                          "kept copy: %s" % ", ".join(repeated))
    if unlisted:
        plan.notes.append("These tickets were not in the old BACKLOG.md table and are now listed as open; set `status: done` on "
                          "finished ones: %s" % shown(unlisted))
    if others:
        plan.notes.append("Left in place, not in the backlog index (no ticket code in the name, or a code already used): %s" % shown(others))


def move_overview(root: str, plan: Plan) -> None:
    text = read(root, generate.OVERVIEW)
    if text and text.strip() and not generate.is_generated(root, generate.OVERVIEW, text):
        new = free_path(root, plan, generate.OVERVIEW_DETAILS)
        plan.move(generate.OVERVIEW, new, text, "the hand-written overview; CODE_OVERVIEW.md becomes a generated index", replaced=True)
        plan.notes.append("%s keeps your hand-written overview and is yours to edit; copy what fits into the area files in %s/." % (
            new, generate.OVERVIEW_DIR))


def move_changelog(root: str, plan: Plan) -> None:
    text = read(root, generate.CHANGELOG)
    if not text or generate.CHANGELOG_HEAD.split("\n")[2] in text:
        return
    entries = roller.split_entries(text)[1]
    if entries:
        plan.actions.append(("keep", "%s (%d dated entries; new ones go above them)" % (generate.CHANGELOG, len(entries))))
    elif any(line.strip() and not line.startswith("# ") for line in text.splitlines()):
        new = free_path(root, plan, LEGACY_CHANGELOG)
        plan.move(generate.CHANGELOG, new, text, "no `## YYYY-MM-DD` entries to add to; a new changelog links to it", links=False, replaced=True)
        plan.writes[generate.CHANGELOG] = "%s\nBefore dev-kit 2.0: [%s](%s).\n" % (
            generate.CHANGELOG_HEAD, posixpath.basename(new), posixpath.relpath(new, "docs"))


def relink(text: str, old: str, new: str, plan: Plan) -> str:
    """The text of a file that was at old and is now at new, with its relative links still pointing at the same things. A
    link to a section of a hand-kept index follows the old text; one to the index itself stays with the new index."""
    folder, new_folder = posixpath.dirname(old), posixpath.dirname(new)

    def fix(match: "re.Match") -> str:
        link = match.group(2) or match.group(3)
        before, after = (match.group(1) + "<", ">") if match.group(2) else (match.group(1), "")
        address, sep, section = link.partition("#")
        target, mark, query = address.partition("?")
        if not target:
            return before + mark + query + sep + plan.anchors.get((old, section), section) + after
        if ELSEWHERE.match(link):
            return match.group(0)
        was = posixpath.normpath(posixpath.join(folder, target))
        now = plan.link_moves.get(unquote(was)) or (plan.moves.get(unquote(was)) if section else None) or was
        section = plan.anchors.get((unquote(was), section), section)
        if now == was and folder == new_folder:
            return match.group(0)
        slash = "/" if target.endswith("/") else ""
        return before + posixpath.relpath(now, new_folder or ".") + slash + mark + query + sep + section + after
    parts, at = [], 0
    for code in CODE_TEXT.finditer(text):
        parts += [LINK.sub(fix, text[at:code.start()]), code.group(0)]
        at = code.end()
    return "".join(parts) + LINK.sub(fix, text[at:])


def follow_links(root: str, plan: Plan) -> None:
    came_from = {new: old for old, new in plan.moves.items()}
    for path in [p for p in plan.writes if p in came_from and p.endswith(".md")]:
        plan.writes[path] = relink(plan.writes[path], came_from[path], path, plan)
    updated = []
    for path in gitutil.tracked_files(root):
        if not path.endswith(".md") or path in plan.moves or plan.goes(path) or os.path.islink(os.path.join(root, path)):
            continue
        try:
            text = plan.writes[path] if path in plan.writes else read(root, path)
        except errors.KitError:
            continue
        fixed = relink(text or "", path, path, plan)
        if fixed != (text or ""):
            plan.writes[path] = fixed
            updated.append(path)
    if updated:
        plan.actions.append(("update", "links to the moved files in %s" % ", ".join(updated)))


def note_old_kit_calls(root: str, plan: Plan) -> None:
    history = (generate.CHANGELOG, generate.BACKLOG)
    folders = (generate.CHANGELOG_ARCHIVE + "/", generate.BACKLOG_DIR + "/")
    hits = {path for path, _, _ in rules.grep(root, OLD_KIT_CALL, True)}
    hits = {plan.moves.get(p, p) for p in hits if p not in history and not p.startswith(folders)}
    hits = sorted(p for p in hits if not plan.goes(p) and not p.startswith(OLD_SETTINGS_ARCHIVE + "/"))
    code, docs = [p for p in hits if not p.endswith(".md")], [p for p in hits if p.endswith(".md")]
    if code:
        plan.notes.append("These files name dev-kit 1.x files that this install removes; change every call in this PR or it breaks: %s" % ", ".join(code))
    if docs:
        plan.notes.append("These docs still describe dev-kit 1.x commands: %s" % shown(docs))


def git_ignored(root: str, paths: List[str]) -> Set[str]:
    """The paths a commit would leave out: untracked and matched by .gitignore."""
    untracked = sorted(set(paths) - set(gitutil.tracked_files(root)))
    if not untracked:
        return set()
    found = gitutil.run(["check-ignore", "--no-index", "-z", "--stdin"], cwd=root, check=False, input_text="\0".join(untracked))
    if found.returncode not in (0, 1):
        raise errors.KitError("git check-ignore failed: %s" % found.stderr.strip())
    return {path for path in found.stdout.split("\0") if path}


def in_the_way(root: str, path: str, folder: bool = False) -> str:
    """What stops a file (or with `folder`, a folder) from being at path: a symlink, a file where a folder goes or a folder
    where the file goes, or ""."""
    parts = path.split("/")
    parents = ["/".join(parts[:n]) for n in range(1, len(parts) + folder)]
    blocked = [p for p in parents if os.path.lexists(os.path.join(root, p)) and not os.path.isdir(os.path.join(root, p))]
    return linked(root, path) or (blocked + [path] if blocked or not folder and os.path.isdir(os.path.join(root, path)) else [""])[0]


def check_destinations(root: str, plan: Plan) -> None:
    """Stop the install when a new file could not be written or committed, or when a move would commit a private file."""
    targets = sorted({path.replace("@link", "") for path in plan.writes} | set(generate.GENERATED_FILES))
    inputs = generator_inputs(root)
    ignored = git_ignored(root, targets + list(plan.moves) + inputs)
    for path in targets:
        if path in ignored and path not in plan.moves:
            plan.blockers.append("%s is git-ignored, so what install writes there would not be committed; change .gitignore first." % path)
    found = {in_the_way(root, path) for path in targets + inputs} | {in_the_way(root, folder, True) for folder in INPUT_FOLDERS}
    for blocked in sorted(found - {""}):
        plan.blockers.append("%s is in the way: install writes there, or reads it for an index, and needs real files and folders; move it first." % blocked)
    for path in plan.created:
        if os.path.lexists(os.path.join(root, path)):
            plan.blockers.append("%s is there already (perhaps with other upper and lower case), and install would write over it; rename "
                                 "it first." % path)
    for path in sorted(path for path in generate.BLOCKS if generate.outside(root, path)):
        plan.blockers.append("%s leads outside the repo through a symlink, and the kit writes to it; put a real file there." % path)
    for path in sorted(p for p in inputs if p in ignored and p.endswith(".md") and p not in plan.moves):
        plan.blockers.append("%s is git-ignored, and the kit would copy text from it into an index that is in git; move it out of "
                             "that folder or stop ignoring it first." % path)
    for old, new in plan.moves.items():
        if old in ignored:
            plan.blockers.append("%s is git-ignored, and install would commit its content as %s; move it out of the way or stop "
                                 "ignoring it first." % (old, new))
