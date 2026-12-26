"""Files the kit generates while the runner builds the candidate tree (base + PR + generated files).

Generation reads only the tree, so the same tree always gives the same result. Agents never hand-edit these:
- docs/CHANGELOG.md, folded from changelog.d/ entry files, then rolled when it grows too big;
- docs/BACKLOG.md, an index over one file per ticket in docs/backlog/ (new tickets get their number here);
- docs/CODE_OVERVIEW.md, pointers to one file per code area in docs/overview/;
- the `fingerprint:` and `last-confirmed:` lines of each area file, folded from the per-branch notes in
  docs/overview.d/ that `kit overview confirm` writes (so open PRs never edit the same line);
- the compliance line at the top of docs/STATUS.md and the badge in README.md (from the to-do list, kit-todo);
- the kit-managed section of AGENTS.md.
"""
import os
import re
import stat
import tempfile
from typing import Dict, List, Optional, Tuple, Union

from kit import VERSION, errors, gitutil, roller
from kit.settings import Settings, parse_rows

CHANGELOG = "docs/CHANGELOG.md"
CHANGELOG_DIR = "changelog.d"
CHANGELOG_ARCHIVE = "docs/changelog"
BACKLOG = "docs/BACKLOG.md"
BACKLOG_DIR = "docs/backlog"
BACKLOG_ARCHIVE = "docs/backlog/archive"
OVERVIEW = "docs/CODE_OVERVIEW.md"
OVERVIEW_DETAILS = "docs/CODE_OVERVIEW_DETAILS.md"
DETAILS_NAME = re.compile(r"CODE_OVERVIEW_DETAILS(-\d+)?\.md$")
OVERVIEW_DIR = "docs/overview"
OVERVIEW_NOTES_DIR = "docs/overview.d"
STATUS = "docs/STATUS.md"
TODO = "kit-todo"
GENERATED_FILES = (CHANGELOG, BACKLOG, OVERVIEW)
CHANGELOG_HEAD = "# Changelog\n\nNewest first. Each PR adds a file in `changelog.d/` with `kit changelog add`; the runner folds them in here.\n"
BLOCKS = {STATUS: "compliance", "README.md": "badge", "AGENTS.md": "kit"}
BACKLOG_MAX_BYTES = 60_000
BACKLOG_TARGET_BYTES = 30_000
ENTRY_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})-[A-Za-z0-9._-]+\.md$")
TICKET_NAME = re.compile(r"^([A-Z][A-Z0-9]*)-(\d+)-[A-Za-z0-9._-]+\.md$")
NEW_TICKET = re.compile(r"^new-[A-Za-z0-9._-]+\.md$")


def slug(text: str, limit: int = 48) -> str:
    return (re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:limit].strip("-")) or "item"


def _read(root: str, path: str) -> Optional[str]:
    full = os.path.join(root, path)
    if not os.path.isfile(full):
        return None
    with open(full, encoding="utf-8") as handle:
        return handle.read()


def outside(root: str, path: str) -> bool:
    """True when symlinks on the way take path out of the repo."""
    home = os.path.realpath(root)
    return not os.path.realpath(os.path.join(root, path)).startswith(home.rstrip(os.sep) + os.sep)


def write_file(root: str, path: str, content: Union[str, bytes]) -> None:
    """Replace a file in one step, so a write that fails leaves the old one whole. Never writes outside root."""
    if outside(root, path):
        raise errors.KitError("%s leads outside the repo through a symlink; put a real file there" % path)
    full = os.path.realpath(os.path.join(root, path))
    os.makedirs(os.path.dirname(full), exist_ok=True)
    mask = os.umask(0)
    os.umask(mask)
    handle, fresh = tempfile.mkstemp(prefix=".kit-new-", dir=os.path.dirname(full))
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(content.encode("utf-8") if isinstance(content, str) else content)
        os.chmod(fresh, stat.S_IMODE(os.stat(full).st_mode) if os.path.exists(full) else 0o666 & ~mask)
        os.replace(fresh, full)
    except BaseException:
        os.unlink(fresh)
        raise


def _write(root: str, path: str, text: str, changed: List[str]) -> None:
    if _read(root, path) == text:
        return
    write_file(root, path, text)
    changed.append(path)


def _remove(root: str, path: str, changed: List[str]) -> None:
    os.unlink(os.path.join(root, path))
    changed.append(path)


def _list(root: str, folder: str) -> List[str]:
    full = os.path.join(root, folder)
    return sorted(name for name in os.listdir(full) if os.path.isfile(os.path.join(full, name))) if os.path.isdir(full) else []


def set_block(text: str, name: str, body: str, after_heading: bool = True) -> str:
    """Replace the text between <!-- kit:NAME --> and <!-- /kit:NAME -->, or add the block."""
    start, end = "<!-- kit:%s -->" % name, "<!-- /kit:%s -->" % name
    block = "%s\n%s\n%s" % (start, body.rstrip("\n"), end)
    pattern = re.compile(re.escape(start) + r".*?" + re.escape(end), re.S)
    if pattern.search(text):
        return pattern.sub(lambda _m: block, text, count=1)
    lines = text.split("\n")
    if after_heading and lines and lines[0].startswith("# "):
        return "\n".join([lines[0], "", block] + lines[1:])
    return block + "\n\n" + text


def get_block(text: Optional[str], name: str) -> Optional[str]:
    if text is None:
        return None
    match = re.search(r"<!-- kit:%s -->(.*?)<!-- /kit:%s -->" % (re.escape(name), re.escape(name)), text, re.S)
    return match.group(1) if match else None


def fold_changelog(root: str, changed: List[str], archive_old: bool = True) -> None:
    entries: Dict[str, List[str]] = {}
    files = []
    for name in _list(root, CHANGELOG_DIR):
        match = ENTRY_NAME.match(name)
        if not match:
            continue
        body = (_read(root, os.path.join(CHANGELOG_DIR, name)) or "").strip()
        if body:
            lines = body.split("\n")
            item = "- " + lines[0].lstrip("-* ").strip() + ("\n" + "\n".join("  " + l for l in lines[1:]) if lines[1:] else "")
            entries.setdefault(match.group(1), []).append(item)
        files.append(os.path.join(CHANGELOG_DIR, name))
    text = _read(root, CHANGELOG) or CHANGELOG_HEAD
    if entries:
        preamble, old = roller.split_entries(text)
        for date, items in entries.items():
            plain = next((i for i, e in enumerate(old) if e.split("\n", 1)[0].rstrip() == "## " + date), None)
            if plain is None:
                old.insert(0, "## %s\n\n%s\n" % (date, "\n".join(items)))
            else:
                old[plain] = old[plain].rstrip("\n") + "\n" + "\n".join(items) + "\n"
        ordered = sorted(old, key=roller.entry_date, reverse=True)
        text = preamble.rstrip("\n") + "\n\n" + "\n".join(ordered)
    archives_existing = _list(root, CHANGELOG_ARCHIVE)
    text, archives = roller.roll(text, archives_existing, archive_folder=CHANGELOG_ARCHIVE) if archive_old else (text, {})
    for name, body in archives.items():
        _write(root, os.path.join(CHANGELOG_ARCHIVE, name), body, changed)
    _write(root, CHANGELOG, text, changed)
    for path in files:
        _remove(root, path, changed)


def ticket_fields(text: str) -> Tuple[str, Dict[str, str]]:
    title, fields = "", {}
    for line in text.split("\n"):
        if line.startswith("# ") and not title:
            title = line[2:].strip()
        match = re.match(r"^([a-z][a-z-]*):\s*(.*)$", line)
        if match and match.group(1) not in fields:
            fields[match.group(1)] = match.group(2).strip()
    return title, fields


def backlog_tickets(root: str) -> List[tuple]:
    tickets = []
    for name in _list(root, BACKLOG_DIR):
        match = TICKET_NAME.match(name)
        if match:
            title, fields = ticket_fields(_read(root, os.path.join(BACKLOG_DIR, name)) or "")
            tickets.append(("%s-%s" % (match.group(1), match.group(2)), name, title, fields))
    return tickets


def is_generated(root: str, path: str, text: str) -> bool:
    """True when this backlog or overview index is exactly what the kit writes from the repo's files, so replacing it loses
    nothing. An index with any other text, a stale one included, counts as a person's."""
    now = render_backlog(backlog_tickets(root)) if path == BACKLOG else render_overview(root)
    return text.replace("\r\n", "\n") == now


def new_ticket_names(names: List[str], archived: List[str], settings: Optional[Settings]) -> Dict[str, str]:
    """{new-<slug>.md: its numbered name}, counting on from the tickets there and those in the archive texts."""
    prefix = (settings.option("backlog-prefix", "B") if settings else "B").upper()
    numbers = [int(m.group(2)) for m in (TICKET_NAME.match(n) for n in names) if m]
    for text in archived:
        numbers += [int(n) for n in re.findall(r"^## %s-(\d+)" % re.escape(prefix), text, re.M)]
    new = [name for name in sorted(names) if NEW_TICKET.match(name)]
    return {name: "%s-%03d-%s" % (prefix, number, name[len("new-"):]) for number, name in enumerate(new, max(numbers or [0]) + 1)}


def build_backlog(root: str, settings: Optional[Settings], changed: List[str], archive_old: bool = True) -> None:
    archived = [_read(root, os.path.join(BACKLOG_ARCHIVE, name)) or "" for name in _list(root, BACKLOG_ARCHIVE)]
    for name, new_name in new_ticket_names(_list(root, BACKLOG_DIR), archived, settings).items():
        os.rename(os.path.join(root, BACKLOG_DIR, name), os.path.join(root, BACKLOG_DIR, new_name))
        changed.extend([os.path.join(BACKLOG_DIR, name), os.path.join(BACKLOG_DIR, new_name)])
    tickets = backlog_tickets(root)
    index = render_backlog(tickets)
    if archive_old and len(index.encode()) > BACKLOG_MAX_BYTES:
        done = sorted((t for t in tickets if t[3].get("status") == "done"), key=lambda t: (t[3].get("done", ""), t[0]))
        moved = []
        while done and len(render_backlog([t for t in tickets if t not in moved]).encode()) > BACKLOG_TARGET_BYTES:
            moved.append(done.pop(0))
        if moved:
            first, last = moved[0][3].get("done", "undated"), moved[-1][3].get("done", "undated")
            base, number = "%s_to_%s" % (first, last), 2
            archive = base + ".md"
            while archive in _list(root, BACKLOG_ARCHIVE):
                archive, number = "%s-%d.md" % (base, number), number + 1
            body = "# Finished backlog items %s to %s\n\n" % (first, last)
            for ticket_id, name, title, _ in moved:
                text = _read(root, os.path.join(BACKLOG_DIR, name)) or ""
                body += "## %s %s\n\n%s\n\n" % (ticket_id, title, "\n".join(text.split("\n")[1:]).strip())
                _remove(root, os.path.join(BACKLOG_DIR, name), changed)
            _write(root, os.path.join(BACKLOG_ARCHIVE, archive), body, changed)
            tickets = [t for t in tickets if t not in moved]
            index = render_backlog(tickets)
    _write(root, BACKLOG, index, changed)


def render_backlog(tickets: List[tuple]) -> str:
    def cell(text: str) -> str:
        return text.replace("|", "\\|")
    lines = ["# Backlog", "", "Generated from `docs/backlog/` (one file per ticket; add one with `kit backlog add \"title\"`). "
             "Do not edit this file by hand.", ""]
    open_items = [t for t in tickets if t[3].get("status", "open") not in ("done",) and t[3].get("kind") != "problem"]
    problems = [t for t in tickets if t[3].get("kind") == "problem"]
    done = [t for t in tickets if t[3].get("status") == "done" and t[3].get("kind") != "problem"]
    lines += ["## Open", "", "| Ticket | Title | Status | Added |", "| --- | --- | --- | --- |"]
    lines += ["| [%s](backlog/%s) | %s | %s | %s |" % (i, n, cell(t), f.get("status", "open"), f.get("added", "")) for i, n, t, f in open_items]
    lines += ["", "## Reported problems", "", "| Ticket | Problem | Status | Guard |", "| --- | --- | --- | --- |"]
    lines += ["| [%s](backlog/%s) | %s | %s | %s |" % (i, n, cell(t), f.get("status", "open"), cell(f.get("guard", "none yet"))) for i, n, t, f in problems]
    lines += ["", "## Done", "", "| Ticket | Title | Done |", "| --- | --- | --- |"]
    lines += ["| [%s](backlog/%s) | %s | %s |" % (i, n, cell(t), f.get("done", "")) for i, n, t, f in done]
    return "\n".join(lines) + "\n"


def parse_prints(value: str) -> Dict[str, str]:
    prints = {}
    for part in value.split():
        path, _, digest = part.rpartition("=")
        if path:
            prints[path] = digest
    return prints


def format_prints(prints: Dict[str, str]) -> str:
    return " ".join("%s=%s" % (path, digest) for path, digest in prints.items())


def parse_area(name: str, text: str) -> Dict[str, object]:
    title, fields = ticket_fields(text)
    covers = [c.strip() for c in fields.get("covers", "").replace(",", " ").split() if c.strip()]
    return {"file": os.path.join(OVERVIEW_DIR, name), "name": name[:-3], "title": title or name[:-3],
            "covers": covers, "fingerprint": parse_prints(fields.get("fingerprint", "")), "text": text}


def overview_areas(root: str) -> List[Dict[str, object]]:
    return [parse_area(name, _read(root, os.path.join(OVERVIEW_DIR, name)) or "")
            for name in _list(root, OVERVIEW_DIR) if name.endswith(".md")]


def overview_note_name(area: str, branch: str) -> str:
    return "%s--%s.md" % (area, slug(branch, 80))


def parse_overview_note(name: str, text: str) -> Dict[str, object]:
    _, fields = ticket_fields(text)
    area = fields.get("area", "")
    return {"file": os.path.join(OVERVIEW_NOTES_DIR, name), "area": area, "fingerprint": parse_prints(fields.get("fingerprint", "")),
            "no_change": fields.get("no-change", ""), "branch": name[len(area) + 2:-3] if name.startswith(area + "--") else name[:-3]}


def overview_notes(root: str) -> List[Dict[str, object]]:
    return [parse_overview_note(name, _read(root, os.path.join(OVERVIEW_NOTES_DIR, name)) or "")
            for name in _list(root, OVERVIEW_NOTES_DIR) if name.endswith(".md")]


def set_field(text: str, key: str, value: str, after: str) -> str:
    """Set the `key: value` line of an area file, adding it under the `after:` line when it is missing."""
    line = ("%s: %s" % (key, value.replace("\n", " "))).rstrip()
    if re.search(r"^%s:.*$" % re.escape(key), text, re.M):
        return re.sub(r"^%s:.*$" % re.escape(key), lambda _m: line, text, count=1, flags=re.M)
    return re.sub(r"^(%s:.*)$" % re.escape(after), lambda m: m.group(1) + "\n" + line, text, count=1, flags=re.M)


def fold_overview_notes(root: str, changed: List[str]) -> None:
    """Write each noted area's `fingerprint:` line as the hashes at this tree and its `last-confirmed:` line, then delete
    the notes. Runs on the candidate tree, so only the Runner ever writes these lines."""
    notes = overview_notes(root)
    if not notes:
        return
    for note in notes:
        path = os.path.join(OVERVIEW_DIR, "%s.md" % note["area"])
        text = _read(root, path) if note["area"] else None
        if text is not None:
            covers = parse_area(os.path.basename(path), text)["covers"]
            prints = gitutil.path_hashes_now(root, covers)
            confirmed = note["branch"] + (" (no overview change: %s)" % note["no_change"] if note["no_change"] else "")
            text = set_field(text, "fingerprint", format_prints(prints), "covers")
            _write(root, path, set_field(text, "last-confirmed", confirmed, "fingerprint"), changed)
        _remove(root, note["file"], changed)


def build_overview(root: str, changed: List[str]) -> None:
    if overview_areas(root) or _read(root, OVERVIEW) is not None:
        _write(root, OVERVIEW, render_overview(root), changed)


def render_overview(root: str) -> str:
    lines = ["# Code overview", "", "Pointers to one file per code area in `docs/overview/`. Generated; edit the area files, not this one. "
             "The big-picture diagram is in the README.", ""]
    details = [name for name in _list(root, "docs") if DETAILS_NAME.match(name)]
    if details:
        lines += ["How it is built, written by hand: %s." % ", ".join("[%s](%s)" % (name, name) for name in details), ""]
    lines += [
             "In an area file, write one bullet per covered file, sorted by file name, with a blank line between bullets. "
             "Never edit its `fingerprint:` or `last-confirmed:` lines: run `kit overview confirm <area>` (it writes a note in "
             "`docs/overview.d/`) and the Runner writes those lines at merge.", ""]
    for area in overview_areas(root):
        lines.append("- [%s](overview/%s.md): %s" % (area["title"], area["name"], ", ".join(area["covers"]) or "covers nothing yet"))
    return "\n".join(lines) + "\n"


def compliance(root: str) -> Tuple[bool, int, str]:
    text = _read(root, TODO)
    if text is None:
        return True, 0, ""
    rows = parse_rows(text, TODO)
    todos = [r for r in rows if r.kind == "todo"]
    deadline = next((r.name for r in rows if r.kind == "deadline"), "")
    return not todos, len(todos), deadline


def compliance_line(root: str) -> str:
    ok, count, deadline = compliance(root)
    if ok:
        return "**Compliant**: the migration to-do list is empty."
    return "**Not compliant**: %d to-do item%s left, deadline %s. Auto-merge is off until the list is empty." % (
        count, "" if count == 1 else "s", deadline or "not set")


def agents_section() -> str:
    return "\n".join([
        "## How to work here (kit-managed; kit release %s)" % VERSION,
        "",
        "Read in this order: this file, `docs/STATUS.md` (where things stand, next step), `PREFLIGHT.md` (the habits every plan and PR marks), then the plan your task links in `docs/plans/`.",
        "",
        "- Work in an agent worktree, never in the Owner's main clone.",
        "- Run `kit check` before you push (`kit check --level instant` for a few-second check). Only the Runner's full check earns a pass certificate.",
        "- A feature is done when it is shown working like a user would use it: run `kit test-drive` (its proofs are `feature` rows) before `kit pr`; the Runner posts the evidence that counts.",
        "- Open or update your PR with `kit pr --summary \"one line\"`; it writes the changelog entry, the `session:` line and the preflight list.",
        "- Then watch it: `kit pr --watch` wakes you when the Runner's results for your commit are in. Answer every item on the To fix list: fix it and push, or `kit answer <id> \"defer: reason\"` (files a backlog item) or `kit answer <id> \"won't fix: reason\"`; give every answer of one push in one call (`kit answer <id> \"<answer>\" <id> \"<answer>\" ...`), which posts one comment. A reviewer's BLOCKER keeps blocking until it is fixed, the reviewer accepts your answer, or the Owner ticks it. A review with only NOTEs ends the loop. When you push for other items anyway, fix the notes too; add only a note that belongs outside this PR with `kit backlog add` and answer `logged: <path>` (notes left unanswered reach the backlog through a Gatekeeper PR after the merge).",
        "- A session that `kit watch` started gets its PR and To fix list on stdin, in a worktree of the PR's branch: fix or answer each item, run `kit check`, push with `kit pr`, then stop (no `kit pr --watch`).",
        "- Never hand-edit generated files: `docs/CHANGELOG.md`, `docs/BACKLOG.md`, `docs/CODE_OVERVIEW.md`, or blocks between `<!-- kit:... -->` markers. Use `kit changelog add`, `kit backlog add` and `kit overview confirm`.",
        "- Owner-only files (`kit-settings`, `kit-todo`, `kit.lock`, `PREFLIGHT.md`, `AGENTS.md`, CI workflows) change only with the Owner's yes.",
        "- When a preflight habit fits your change and `kit-settings` has no row for it (`property`, `verify`, `feature`, or a formal model), add the row in your PR; the Owner approves it.",
        "- `kit --help` lists every command.",
    ])


def generate(root: str, settings: Optional[Settings] = None, fold_notes: bool = False, archive_old: bool = True) -> List[str]:
    """Write every generated file under root. Returns the paths that changed. Only the Runner's candidate build passes
    fold_notes: everywhere else a branch's overview notes stay, since its own checks read them. `archive_old=False` leaves
    long docs whole (`kit install`, whose plan must name every move)."""
    changed: List[str] = []
    fold_changelog(root, changed, archive_old)
    build_backlog(root, settings, changed, archive_old)
    build_overview(root, changed)
    status = _read(root, STATUS)
    if status is not None:
        body = compliance_line(root) + "\n\nKit release: %s" % VERSION
        _write(root, STATUS, set_block(status, "compliance", body), changed)
    readme = _read(root, "README.md")
    if readme is not None:
        ok, count, _ = compliance(root)
        badge = "`kit: compliant`" if ok else "`kit: not compliant (%d to-do)`" % count
        _write(root, "README.md", set_block(readme, "badge", badge), changed)
    agents = _read(root, "AGENTS.md")
    if agents is not None:
        _write(root, "AGENTS.md", set_block(agents, "kit", agents_section()), changed)
    if fold_notes:
        fold_overview_notes(root, changed)
    return sorted(set(changed))
