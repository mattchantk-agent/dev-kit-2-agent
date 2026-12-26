"""A made-up iOS repo still on dev-kit 1.x, with hand-written docs, for the `kit install` tests and proof."""
import os
import re
import stat
from typing import Dict, List, Tuple

from harness import git

DESIGN = """# Code overview

How it is built. Work left: [BACKLOG.md](BACKLOG.md).

## System design

```mermaid
flowchart LR
    App[Screens] --> Api[Key server]
```

The server never sees a photo.
"""

BACKLOG = """# Backlog

Unbuilt work in priority order.

| Code | Item | Owner | Impact | Effort |
|---|---|---|---|---|
| APP-036 | [Keep missed photos 3 days](backlog/APP/APP-036.md) | Claude | Medium | S |
| [SEC-001](backlog/SEC/SEC-001.md) | Check the request signature | \u2014 | High | S |
| OPS-009 | Faster test runs (no file yet) | \u2014 | Medium | S |

After these: the "Later" list in [PLAN.md](PLAN.md).
"""

CHANGELOG = """# Changelog

Newest first. Lessons go here too.

## 2026-12-04: second release of the day

- Second entry.

## 2026-12-04: first release of the day

- First entry. See [the ticket](backlog/APP/APP-036.md).

## 2026-12-01 Tours on first open

- Tour entry.
"""

FILES = {
    "kit/VERSION": "v1.7.3\n",
    "kit/tools/kit.sh": "#!/bin/sh\necho kit\n",
    "kit/tools/lane.sh": "#!/bin/sh\nexec \"$@\"\n",
    "kit/ios/xcodebuild.sh": "#!/bin/sh\nxcodebuild \"$@\"\n",
    "kit/ios/simctl.sh": "#!/bin/sh\nxcrun simctl \"$@\"\n",
    "kit.env": "KIT_PROJECT=sample\nKIT_CHECKS=\"\ntools/test.sh\npython3 -I tools/theme_check.py --say 'hi'\n"
               "python3 kit/tools/lint_repo.py\n\"\nKIT_QA_FULL=\"tools/test.sh\"\n",
    "kit.ios.env": "KIT_SCHEME=Sample\nKIT_LAYOUT_JOBS=3\n",
    "Sample.xcodeproj/project.pbxproj": "// project\n",
    "Sample/App.swift": "struct App {}\n",
    "tests/PlanTests.swift": "struct PlanTests {}\n",
    "tools/test.sh": "#!/bin/sh\necho app tests\n",
    "tools/theme_check.py": "print('theme ok')\n",
    "tools/raw_build.sh": "#!/bin/sh\nxcodebuild -scheme Sample\n",
    "tools/queued_build.sh": "#!/bin/sh\npython3 kit.pyz ios xcodebuild -- -scheme Sample\npython3 kit.pyz ios simctl list devices\n",
    "server/test.sh": "#!/bin/sh\nkit/tools/lane.sh light node --test\n",
    "CLAUDE.md": "# Rules\n\nRead [the design](docs/CODE_OVERVIEW.md#system-design) first.\n",
    "README.md": "# Sample\n\nThe sample app.\n",
    "docs/CODE_OVERVIEW.md": DESIGN,
    "docs/BACKLOG.md": BACKLOG,
    "docs/CHANGELOG.md": CHANGELOG,
    "docs/PLAN.md": "# Plan\n\nNext: [signature check](backlog/SEC/SEC-001.md).\n",
    "docs/backlog/TEMPLATE.md": "# KIND-000 Short title\n",
    "docs/backlog/APP/APP-036.md": "# APP-036 Keep missed photos 3 days\n- **Impact:** Medium.\n- **Risks:** see "
                                   "[SEC-001](../SEC/SEC-001.md) and [the plan](../../PLAN.md).\n\n"
                                   "[Back to the backlog](../../BACKLOG.md)\n",
    "docs/backlog/SEC/SEC-001.md": "# SEC-001 Check the request signature\n- **What:** refuse unsigned calls.\n",
}


def plain(line: str) -> str:
    """A line without what a move may change: link targets and the ticket code in a heading."""
    return re.sub(r"^# [A-Z]+-\d+[ :]*", "# ", re.sub(r"\]\([^)]*\)", "]", line)).strip()


def lost_lines(root: str, files: Dict[str, str]) -> List[Tuple[str, str]]:
    """(old path, line) for each hand-written line of these files that no tracked file has any more, the old kit folder apart."""
    kept = set()
    for path in git(["ls-files", "--cached", "--others", "--exclude-standard"], root).splitlines():
        full = os.path.join(root, path)
        if path != "kit.pyz" and os.path.isfile(full):
            with open(full, encoding="utf-8") as handle:
                kept |= {plain(line) for line in handle}
    return [(path, line) for path, text in files.items() if not path.startswith("kit/") for line in text.splitlines()
            if plain(line) not in kept]


def write(root: str, files: Dict[str, str]) -> None:
    for path, text in files.items():
        full = os.path.join(root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(text)
        if path.endswith(".sh"):
            os.chmod(full, os.stat(full).st_mode | stat.S_IXUSR)


def make(root: str, files: Dict[str, str] = FILES) -> str:
    """Commit the files on main in root/main and return a linked worktree on branch `work`."""
    main = os.path.join(root, "main")
    os.makedirs(main)
    write(main, files)
    git(["init", "-q", "-b", "main"], main)
    git(["add", "-A"], main)
    git(["commit", "-qm", "start"], main)
    tree = os.path.join(root, "work")
    git(["worktree", "add", "-q", tree, "-b", "work"], main)
    return tree
