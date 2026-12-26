"""`kit install` on a repo that has content already: what a person wrote moves into the 2.0 layout or stays, never lost."""
import os
import random
import re
import subprocess
import sys
import tempfile
import unittest
from typing import Dict, Optional
from unittest import mock

import old_repo
from harness import git, pyz

from kit import errors, generate, install, migrate, rules, templates
from kit.settings import load_text, parse_rows

LINK = re.compile(r"\]\(([^)#\s]+)")


class Repo(unittest.TestCase):
    def repo(self, files: Optional[Dict[str, str]] = None) -> str:
        folder = tempfile.TemporaryDirectory(prefix="kit-migrate-")
        self.addCleanup(folder.cleanup)
        return old_repo.make(folder.name, old_repo.FILES if files is None else files)

    def text(self, root: str, path: str) -> str:
        with open(os.path.join(root, path), encoding="utf-8") as handle:
            return handle.read()

    def installed(self, root: str) -> install.Plan:
        plan = install.make_plan(root, b"kit", "o", "a")
        self.assertEqual(plan.blockers, [])
        install.apply(root, plan, b"kit")
        return plan

    def blocked(self, root: str) -> str:
        """What stops an install, from the plan's own list or an error while planning."""
        try:
            return " ".join(install.make_plan(root, b"kit").blockers)
        except errors.KitError as problem:
            return str(problem)


class OldKitRepoTest(Repo):
    def test_the_command_migrates_everything_and_its_quick_check_passes(self):
        root, kit = self.repo(), pyz()
        dry = subprocess.run([sys.executable, kit, "install", "--dry-run", "--pyz", kit], cwd=root, capture_output=True, text=True)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertEqual(git(["status", "--porcelain"], root), "", "a dry run writes nothing")
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t",
                   GIT_COMMITTER_EMAIL="t@example.invalid")
        done = subprocess.run([sys.executable, kit, "install", "--owner", "o", "--agent", "a", "--pyz", kit], cwd=root, env=env,
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(dry.stdout.split("\n", 1)[1].strip(), done.stdout, "the dry run says what the real run does")
        for old, new in (("docs/CODE_OVERVIEW.md", "docs/CODE_OVERVIEW_DETAILS.md"), ("docs/BACKLOG.md", "docs/backlog/archive/legacy-backlog.md"),
                         ("kit.ios.env", "docs/archive/dev-kit-1/kit.ios.env.txt")):
            self.assertIn("%s -> %s" % (old, new), dry.stdout)
        check = subprocess.run([sys.executable, "kit.pyz", "check", "--level", "quick-check", "--base", "main"], cwd=root, env=env,
                               capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)

    def test_the_hand_written_overview_is_kept_linked_and_never_overwritten_again(self):
        root = self.repo()
        self.installed(root)
        self.assertEqual(old_repo.lost_lines(root, old_repo.FILES), [])
        self.assertEqual(self.text(root, generate.OVERVIEW_DETAILS), old_repo.DESIGN)
        self.assertIn("(CODE_OVERVIEW_DETAILS.md)", self.text(root, generate.OVERVIEW))
        self.assertIn("docs/CODE_OVERVIEW_DETAILS.md#system-design", self.text(root, "AGENTS.md"))
        again = install.make_plan(root, b"kit")
        self.assertEqual([a for a in again.actions if a[0] in ("move", "remove", "update")], [], "a second install moves nothing")

    def test_tickets_in_kind_folders_reach_the_index_with_their_row(self):
        root = self.repo()
        self.installed(root)
        index = self.text(root, generate.BACKLOG)
        for name in ("APP-036-keep-missed-photos-3-days", "SEC-001-check-the-request-signature", "OPS-009-faster-test-runs-no-file-yet"):
            self.assertIn("(backlog/%s.md)" % name, index)
        title, fields = generate.ticket_fields(self.text(root, "docs/backlog/APP-036-keep-missed-photos-3-days.md"))
        self.assertEqual((title, fields), ("Keep missed photos 3 days", {"status": "open", "owner": "Claude", "impact": "Medium",
                                                                        "effort": "S", "priority": "1"}))
        self.assertIn("After these: the \"Later\" list", self.text(root, migrate.LEGACY_BACKLOG))
        self.assertFalse(os.path.exists(os.path.join(root, "docs/backlog/APP")))

    def test_every_relative_link_still_points_at_a_file(self):
        root = self.repo()
        self.installed(root)
        git(["add", "-A"], root)
        broken = []
        for path in git(["ls-files", "*.md"], root).splitlines():
            for target in LINK.findall(self.text(root, path)):
                if "://" not in target and not os.path.exists(os.path.join(root, os.path.dirname(path), target)):
                    broken.append((path, target))
        self.assertEqual(broken, [])
        self.assertIn("Next: [signature check](backlog/SEC-001-check-the-request-signature.md).", self.text(root, "docs/PLAN.md"))
        self.assertIn("[SEC-001](SEC-001-check-the-request-signature.md) and [the plan](../PLAN.md)",
                      self.text(root, "docs/backlog/APP-036-keep-missed-photos-3-days.md"))

    def test_the_to_do_list_has_only_files_that_are_still_there_and_really_break_a_rule(self):
        root = self.repo()
        self.installed(root)
        todo = [(r.opts["rule"], r.opts["file"]) for r in parse_rows(self.text(root, "kit-todo")) if r.kind == "todo"]
        self.assertEqual(todo, [("forbid:xcodebuild ", "tools/raw_build.sh")])

    def test_old_checks_become_rows_and_no_pytest_row_is_guessed(self):
        root = self.repo()
        plan = self.installed(root)
        rows = load_text(self.text(root, "kit-settings")).of("check")
        self.assertEqual([(r.name, r.opts["run"], r.opts["queue"]) for r in rows],
                         [("tools-test-sh", "tools/test.sh", "heavy"),
                          ("tools-theme-check-py", "python3 -I tools/theme_check.py --say 'hi'", "heavy")])
        notes = "\n".join(plan.notes)
        self.assertIn("left out: python3 kit/tools/lint_repo.py", notes)
        self.assertIn("or it breaks: server/test.sh", notes)

    def test_old_settings_files_are_archived_and_an_untracked_one_stays(self):
        root = self.repo()
        self.installed(root)
        self.assertEqual(self.text(root, "docs/archive/dev-kit-1/kit.env.txt"), old_repo.FILES["kit.env"])
        self.assertEqual(self.text(root, "docs/archive/dev-kit-1/kit.ios.env.txt"), old_repo.FILES["kit.ios.env"])
        self.assertFalse(os.path.exists(os.path.join(root, "kit.ios.env")))
        other = self.repo({"README.md": "# x\n", ".gitignore": "kit.env\n"})
        old_repo.write(other, {"kit.env": "PRIVATE=1\n"})
        plan = self.installed(other)
        self.assertEqual(self.text(other, "kit.env"), "PRIVATE=1\n")
        self.assertIn("kit.env is not in git, so it stays", "\n".join(plan.notes))

    def test_checks_in_a_settings_file_that_is_not_in_git_are_not_copied(self):
        root = self.repo({"README.md": "# x\n", ".gitignore": "kit.env\n"})
        old_repo.write(root, {"kit.env": "KIT_CHECKS=\"tools/private_check.sh --as someone\"\n"})
        plan = self.installed(root)
        self.assertNotIn("private_check", "\n".join(list(plan.writes.values()) + plan.notes))
        self.assertNotIn("private_check", self.text(root, "kit-settings"))

    def test_a_write_that_fails_leaves_every_original_in_place(self):
        root = self.repo()
        plan = install.make_plan(root, b"kit")
        old_repo.write(root, {"docs/archive": "a file, not a folder\n"})
        with self.assertRaises(OSError):
            install.apply(root, plan, b"kit")
        for path in ("kit.env", "kit/VERSION", "docs/CODE_OVERVIEW.md", "docs/BACKLOG.md", "docs/backlog/APP/APP-036.md", "CLAUDE.md"):
            self.assertEqual(self.text(root, path), old_repo.FILES[path], path)
        self.assertIn("docs/archive is in the way", " ".join(install.make_plan(root, b"kit").blockers))

    def test_a_file_that_was_not_written_in_full_stops_before_anything_is_removed(self):
        root = self.repo()
        plan = install.make_plan(root, b"kit")
        with mock.patch.object(migrate, "read", return_value="half"), self.assertRaisesRegex(errors.KitError, "nothing was removed"):
            install.apply(root, plan, b"kit")
        self.assertEqual(old_repo.lost_lines(root, old_repo.FILES), [])
        self.assertEqual(self.text(root, "kit.env"), old_repo.FILES["kit.env"])

    def test_a_symlink_is_never_read_or_written_through(self):
        outside = tempfile.TemporaryDirectory(prefix="kit-outside-")
        self.addCleanup(outside.cleanup)
        old_repo.write(outside.name, {"private": "KIT_CHECKS=\"tools/private_check.sh\"\n"})
        root = self.repo({"README.md": "# x\n"})
        os.symlink(os.path.join(outside.name, "private"), os.path.join(root, "kit.env"))
        git(["add", "kit.env"], root)
        git(["commit", "-qm", "link"], root)
        self.assertIn("kit.env is a symlink", self.blocked(root))
        self.assertNotIn("private_check", self.blocked(root))
        for path in ("docs/archive", "docs/backlog", "docs/CODE_OVERVIEW.md", "docs/backlog/APP-001-private.md"):
            root = self.repo({"kit.env": "A=1\n", "docs/PLAN.md": "# Plan\n", "README.md": "# x\n"})
            os.makedirs(os.path.dirname(os.path.join(root, path)), exist_ok=True)
            os.symlink(os.path.join(outside.name, "private") if path.endswith("private.md") else outside.name, os.path.join(root, path))
            self.assertIn(path, self.blocked(root), path)
        for path in ("docs/backlog/APP-001-private.md", "docs/overview/app.md"):
            root = self.repo({"docs/BACKLOG.md": "# Backlog\n\nmine\n", "docs/CODE_OVERVIEW.md": "# Design\n", "README.md": "# x\n"})
            os.makedirs(os.path.dirname(os.path.join(root, path)))
            os.symlink(os.path.join(outside.name, "private"), os.path.join(root, path))
            with mock.patch.object(generate, "_read", side_effect=AssertionError("read a generator input")):
                self.assertIn(path, self.blocked(root))
        for path in ("kit-settings", "kit-todo", "kit.lock"):
            root = self.repo({"README.md": "# x\n"})
            os.symlink(os.path.join(outside.name, "private"), os.path.join(root, path))
            self.assertIn(path + " is a symlink", self.blocked(root))
        for path in ("docs/STATUS.md", "AGENTS.md"):
            root = self.repo({"docs/PLAN.md": "# Plan\n", "README.md": "# x\n"})
            os.symlink(os.path.join(outside.name, "private"), os.path.join(root, path))
            self.assertIn("%s leads outside the repo" % path, self.blocked(root))
            with self.assertRaises(errors.KitError):
                generate.write_file(root, path, "new")
        self.assertEqual(os.listdir(outside.name), ["private"])
        self.assertIn("private_check", self.text(outside.name, "private"))

    def test_old_checks_are_named_when_kit_settings_is_already_there(self):
        settings = "check theme run=\"python3 -I tools/theme_check.py --say 'hi'\" queue=standard\n"
        root = self.repo(dict(old_repo.FILES, **{"kit-settings": settings}))
        notes = "\n".join(self.installed(root).notes)
        self.assertIn("add the ones you still need: tools/test.sh; python3 kit/tools/lint_repo.py", notes)
        self.assertEqual(self.text(root, "kit-settings"), settings)
        other = self.repo(dict(old_repo.FILES, **{"kit-settings": "check t run=\"tools/test.sh --smoke\" queue=standard\n"}))
        self.assertIn("still need: tools/test.sh;", "\n".join(install.make_plan(other, b"kit").notes))

    def test_settings_edits_that_are_not_in_git_stop_the_install(self):
        root = self.repo()
        old_repo.write(root, {"kit.env": old_repo.FILES["kit.env"] + "TOKEN=local\n"})
        plan = install.make_plan(root, b"kit")
        self.assertIn("kit.env has edits that are not in git", " ".join(plan.blockers))
        self.assertNotIn("TOKEN=local", "".join(plan.writes.values()))

    def test_a_failed_replace_leaves_the_old_file_whole(self):
        root = self.repo()
        readme = os.path.join(root, "README.md")
        with mock.patch.object(os, "replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
            generate.write_file(root, "README.md", "new")
        self.assertEqual(self.text(root, "README.md"), old_repo.FILES["README.md"])
        self.assertEqual([name for name in os.listdir(root) if name.startswith(".kit-new-")], [])
        script = os.path.join(root, "tools/test.sh")
        generate.write_file(root, "tools/test.sh", "#!/bin/sh\n")
        self.assertTrue(os.access(script, os.X_OK))

    def test_a_moved_file_is_judged_at_its_new_path(self):
        settings = "forbid \"KIT_SCHEME\" in=docs/archive/ msg=\"no\"\nforbid \"KIT_LAYOUT\" in=kit.ios.env msg=\"no\"\n"
        plan = install.make_plan(self.repo(dict(old_repo.FILES, **{"kit-settings": settings})), b"kit")
        todo = [(r.opts["rule"], r.opts["file"]) for r in parse_rows(plan.writes["kit-todo"]) if r.kind == "todo"]
        self.assertEqual(todo, [("forbid:KIT_SCHEME", "docs/archive/dev-kit-1/kit.ios.env.txt")])

    def test_unsaved_work_in_the_old_kit_folder_stops_the_install(self):
        for path in ("kit/tools/lane.sh", "kit/tools/mine.sh", "kit/tools/__pycache__/notes.md", "kit/tools/\"odd\" name.md"):
            root = self.repo()
            old_repo.write(root, {path: "unsaved\n", "kit/tools/__pycache__/x.pyc": "x"})
            plan = install.make_plan(root, b"kit")
            self.assertEqual(len(plan.blockers), 1)
            self.assertIn(path, plan.blockers[0])
            self.assertNotIn("x.pyc", plan.blockers[0])
            done = subprocess.run([sys.executable, pyz(), "install", "--pyz", pyz()], cwd=root, capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0)
            self.assertEqual(self.text(root, path), "unsaved\n")
            self.assertFalse(os.path.exists(os.path.join(root, "kit-settings")))

    def test_an_ignored_new_path_stops_the_install(self):
        root = self.repo(dict(old_repo.FILES, **{".gitignore": "docs/archive/\n"}))
        self.assertIn("docs/archive/dev-kit-1/kit.env.txt is git-ignored", " ".join(install.make_plan(root, b"kit").blockers))
        root = self.repo(dict(old_repo.FILES, **{".gitignore": "docs/backlog/OPS-*\n"}))
        self.assertIn("docs/backlog/OPS-009-faster-test-runs-no-file-yet.md is git-ignored", " ".join(install.make_plan(root, b"kit").blockers))

    def test_a_private_flat_ticket_is_not_named_in_the_index(self):
        root = self.repo({"README.md": "# x\n", ".gitignore": "*-private.md\n.DS_Store\n"})
        old_repo.write(root, {"docs/backlog/APP-001-private.md": "# Secret plan\n", "docs/backlog/.DS_Store": "x"})
        self.assertRegex(self.blocked(root), "^docs/backlog/APP-001-private.md is git-ignored, and the kit would copy text[^;]*;[^;]*$")

    def test_an_ignored_file_with_a_quoted_name_is_seen(self):
        root = self.repo({"README.md": "# x\n", ".gitignore": "*private*\n"})
        name = "docs/backlog/APP/APP-001-\"private\" caf\u00e9.md"
        old_repo.write(root, {name: "# APP-001 Mine\n"})
        self.assertIn(name + " is git-ignored, and install would commit", self.blocked(root))

    def test_a_private_ticket_is_not_moved_into_git(self):
        root = self.repo({"README.md": "# x\n", ".gitignore": "docs/backlog/OWN/\n"})
        old_repo.write(root, {"docs/backlog/OWN/OWN-001.md": "# OWN-001 Mine\n"})
        self.assertIn("docs/backlog/OWN/OWN-001.md is git-ignored, and install would commit", " ".join(install.make_plan(root, b"kit").blockers))

    def test_a_product_folder_called_kit_is_not_the_old_kit(self):
        root = self.repo({"kit/tools/saw.py": "x = 1\n", "README.md": "# x\n"})
        self.installed(root)
        self.assertEqual(self.text(root, "kit/tools/saw.py"), "x = 1\n")
        for extra in ({"kit/VERSION": "1.4\n"}, {"kit/VERSION": "7.0\n", "kit.env": "A=1\n"}):
            root = self.repo(dict(extra, **{"kit/tools/saw.py": "x = 1\n", "README.md": "# x\n"}))
            self.assertIn("so install left it alone", "\n".join(self.installed(root).notes))
            self.assertEqual(self.text(root, "kit/tools/saw.py"), "x = 1\n")

    def test_edits_that_git_status_hides_stop_the_install(self):
        for path in ("kit.env", "kit/tools/lane.sh"):
            for flag in ("--assume-unchanged", "--skip-worktree"):
                root = self.repo()
                git(["update-index", flag, path], root)
                old_repo.write(root, {path: "TOKEN=local\n"})
                self.assertEqual(git(["status", "--porcelain"], root), "")
                plan = install.make_plan(root, b"kit")
                self.assertIn(path, " ".join(plan.blockers))
                self.assertNotIn("TOKEN=local", "".join(plan.writes.values()))


class GeneratedReposTest(Repo):
    def test_every_marked_line_is_in_its_new_file_and_every_link_reaches_its_target(self):
        for seed in range(8):
            with self.subTest(seed=seed):
                self.check(random.Random(seed))

    def check(self, rng: random.Random) -> None:
        docs = ["docs/PLAN.md", "docs/guides/setup.md"]
        codes = ["%s-%03d" % (rng.choice(("APP", "OPS", "SEC2")), number) for number in rng.sample(range(1, 400), 6)]
        tickets = ["docs/backlog/%s/%s.md" % (code.split("-")[0], code) for code in codes]
        files = {"docs/CODE_OVERVIEW.md": "# Design\n", "docs/BACKLOG.md": "# Backlog\n\n| Code | Item |\n|---|---|\n", "README.md": "# Sample\n"}
        files.update({path: "# %s\n" % path for path in docs})
        for code, path in zip(codes, tickets):
            files[path] = rng.choice(("# %s Do %s\n", "# %s: Do | %s\n", "# About %s and %s\n", "No heading %s %s\n")) % (code, code.lower())
            if rng.random() < 0.6:
                files["docs/BACKLOG.md"] += "| %s | Item %s | \n" % (rng.choice((code, "[%s](backlog/%s/%s.md)" % (code, code.split("-")[0], code))), code)
        targets = tickets + docs + ["docs/CODE_OVERVIEW.md"]
        links = {}
        for path in list(files):
            files[path] += "\n"
            for number in range(rng.randint(1, 5)):
                target, mark = rng.choice(targets), "%s line %d" % (path.replace("/", " "), number)
                href = os.path.relpath(target, os.path.dirname(path) or ".")
                links[mark] = (path, target)
                files[path] += "%s: [go](%s) and `[example](%s)`\n" % (mark, href, href)
            files[path] += "```\n[example %s](old/place.md)\n```\n" % path
        root = self.repo(files)
        plan = self.installed(root)
        for mark, (path, target) in links.items():
            now, want = plan.moves.get(path, path), plan.moves.get(target, target)
            found = [line for line in self.text(root, now).splitlines() if line.startswith(mark + ":")]
            self.assertEqual(len(found), 1, mark)
            real, example = re.findall(r"\]\(([^)]+)\)", found[0])
            self.assertEqual(os.path.normpath(os.path.join(os.path.dirname(now), real)), want, mark)
            self.assertEqual(example, os.path.relpath(target, os.path.dirname(path) or "."), "an example is not a link")
        for path in files:
            self.assertIn("[example %s](old/place.md)" % path, self.text(root, plan.moves.get(path, path)))
        index = self.text(root, generate.BACKLOG)
        self.assertEqual([code for code in codes if "[%s]" % code not in index], [])


class OtherLayoutsTest(Repo):
    def test_a_deleted_ticket_does_not_come_back_from_an_old_generated_index(self):
        root = self.repo()
        self.installed(root)
        os.unlink(os.path.join(root, "docs/backlog/OPS-009-faster-test-runs-no-file-yet.md"))
        self.installed(root)
        self.assertNotIn("OPS-009", self.text(root, generate.BACKLOG))
        self.assertIn("OPS-009", self.text(root, "docs/backlog/archive/legacy-backlog-2.md"))

    def test_a_comment_in_a_code_block_is_not_the_title(self):
        code = "Run this first.\n\n```sh\n# install dependencies\nmake\n```\n"
        row = {"title": "Set up", "status": "open"}
        self.assertEqual(migrate.ticket_text(code, "APP-001", row), "# Set up\n\nstatus: open\n\n" + code)
        self.assertEqual(migrate.ticket_text(code + "\n# APP-001 Tools\n\nMore.\n", "APP-001", row), "# Tools\n\nstatus: open\n\n" + code + "\nMore.\n")

    def test_links_with_a_query_and_links_to_new_tickets_follow(self):
        links = "[a](docs/backlog/APP/APP-036.md?plain=1#details) [b](docs/backlog/new-example.md)\n"
        root = self.repo(dict(old_repo.FILES, **{"README.md": links, "docs/backlog/new-example.md": "# Example\n\nstatus: open\n"}))
        plan = self.installed(root)
        numbered = plan.moves["docs/backlog/new-example.md"]
        self.assertEqual(numbered, "docs/backlog/B-037-example.md")
        self.assertIn("[a](docs/backlog/APP-036-keep-missed-photos-3-days.md?plain=1#details) [b](%s)" % numbered, self.text(root, "README.md"))
        self.assertIn("(backlog/B-037-example.md)", self.text(root, generate.BACKLOG))

    def test_a_ticket_never_replaces_a_file_whose_name_differs_only_in_case(self):
        for extra in ({"docs/backlog/APP/APP-001.md": "# APP-001 One\n"}, {"docs/BACKLOG.md": "| Code | Item |\n|---|---|\n| APP-001 | One |\n"}):
            root = self.repo(dict(extra, **{"docs/backlog/app-001-one.md": "# mine\n", "README.md": "# x\n"}))
            same_file = os.path.exists(os.path.join(root, "docs/backlog/APP-001-one.md"))
            self.assertEqual("docs/backlog/APP-001-one.md is there already" in self.blocked(root), same_file)

    def test_only_a_plain_done_label_closes_tickets(self):
        for label, status in (("Not done", "open"), ("Done", "done"), ("Shipped (2026)", "done"), ("What done means", "open"), ("Recently closed", "done")):
            table = "# Backlog\n\n## %s\n\n| Code | Item |\n|---|---|\n| APP-001 | One |\n" % label
            self.assertEqual(migrate.table_rows(table)["APP-001"]["status"], status, label)
        root = self.repo({"docs/backlog/not-done/APP-001.md": "# One\n", "docs/backlog/done/APP-002.md": "# Two\n", "README.md": "# x\n"})
        self.installed(root)
        self.assertIn("status: open", self.text(root, "docs/backlog/APP-001-one.md"))
        self.assertIn("status: done", self.text(root, "docs/backlog/APP-002-two.md"))

    def test_a_code_listed_twice_is_named(self):
        table = "| Code | Item |\n|---|---|\n| APP-001 | One |\n| APP-002 | Two |\n| APP-001 | Other |\n"
        notes = " ".join(self.installed(self.repo({"docs/BACKLOG.md": table, "README.md": "# x\n"})).notes)
        self.assertIn("compare the others in the kept copy: APP-001 ", notes + " ")

    def test_a_link_within_its_own_page_keeps_its_query(self):
        text = "[a](?plain=1#details) [b](?x=1) [c](#top)\n"
        self.assertEqual(migrate.relink(text, "docs/a.md", "docs/b/a.md", migrate.Plan()), text)

    def test_a_flat_ticket_the_old_table_lists_is_unchanged_and_named(self):
        flat = "# One\n\nstatus: open\n"
        root = self.repo({"docs/backlog/APP-001-one.md": flat, "docs/backlog/x/APP-002.md": "# Two\n", "README.md": "# x\n",
                          "docs/BACKLOG.md": "| Code | Item | Owner |\n|---|---|---|\n| APP-001 | One | Sam |\n"})
        plan = self.installed(root)
        self.assertEqual(self.text(root, "docs/backlog/APP-001-one.md"), flat)
        self.assertIn("order, done): APP-001", "\n".join(plan.notes))
        self.assertTrue(os.path.exists(os.path.join(root, "docs/backlog/APP-002-two.md")), "a folder called x is no obstacle")

    def test_links_in_angle_brackets_follow(self):
        links = "[a](<docs/backlog/Old Items/APP-001.md>) [b](<docs/my plan.md>) [c](<docs/backlog/Old Items/APP-001.md#more> \"t\")\n"
        root = self.repo({"docs/backlog/Old Items/APP-001.md": "# One\n\n[plan](<../../my plan.md>)\n", "docs/my plan.md": "# Plan\n", "README.md": links})
        self.installed(root)
        self.assertIn("[a](<docs/backlog/APP-001-one.md>) [b](<docs/my plan.md>) [c](<docs/backlog/APP-001-one.md#more> \"t\")", self.text(root, "README.md"))
        self.assertIn("[plan](<../my plan.md>)", self.text(root, "docs/backlog/APP-001-one.md"))

    def test_hooks_that_other_repos_may_share_stop_the_install(self):
        shared = tempfile.TemporaryDirectory(prefix="kit-hooks-")
        self.addCleanup(shared.cleanup)
        old_repo.write(shared.name, {"pre-commit": "theirs\n"})
        linked, configured = self.repo({"README.md": "# x\n"}), self.repo({"README.md": "# x\n"})
        hooks = os.path.join(linked, git(["rev-parse", "--git-path", "hooks"], linked))
        os.rename(hooks, hooks + "-old")
        os.symlink(shared.name, hooks)
        git(["config", "core.hooksPath", shared.name], configured)
        for root in (linked, configured):
            self.assertIn("which other repos may share", self.blocked(root))
            with self.assertRaises(errors.KitError):
                install.install_hooks(root)
        self.assertEqual((os.listdir(shared.name), self.text(shared.name, "pre-commit")), (["pre-commit"], "theirs\n"))

    def test_a_new_ticket_never_gets_a_code_that_files_left_in_subfolders_have(self):
        root = self.repo({"docs/backlog/A/B-001.md": "# One\n", "docs/backlog/C/B-001.md": "# Two\n", "docs/backlog/new-example.md": "# Three\n",
                          "README.md": "# x\n"})
        self.assertEqual(self.installed(root).moves, {"docs/backlog/new-example.md": "docs/backlog/B-002-example.md"})

    def test_the_to_do_list_covers_the_generated_index(self):
        root = self.repo({"docs/backlog/APP/APP-001.md": "# Drop the oldname\n", "README.md": "# x\n",
                          "kit-settings": "forbid \"oldname\" in=docs/BACKLOG.md msg=\"no\"\n"})
        self.installed(root)
        todo = [(r.opts["rule"], r.opts["file"]) for r in parse_rows(self.text(root, "kit-todo")) if r.kind == "todo"]
        self.assertEqual(todo, [("forbid:oldname", "docs/BACKLOG.md")])

    def test_links_with_parentheses_follow(self):
        root = self.repo({"docs/backlog/Old(2025)/APP-001.md": "# One\n", "README.md": "([a](docs/backlog/Old(2025)/APP-001.md)) [b](x(y)z.md)\n"})
        self.installed(root)
        self.assertIn("([a](docs/backlog/APP-001-one.md)) [b](x(y)z.md)", self.text(root, "README.md"))

    def test_a_title_keeps_its_own_punctuation(self):
        for heading, title in (("APP-001 .NET migration", ".NET migration"), ("APP-001: One", "One"), ("APP-001 - One", "One"), ("APP-001. One", "One"),
                               ("APP-001:One", "One"), ("APP-001 \u2014 One", "One"), ("APP-001 -5 degrees", "-5 degrees")):
            self.assertEqual(migrate.ticket_text("# %s\n" % heading, "APP-001", {}).split("\n")[0], "# " + title)

    def test_a_table_in_a_code_block_is_an_example(self):
        table = "# Backlog\n\n```\n| Code | Item |\n|---|---|\n| APP-009 | Example |\n```\n\n| Code | Item |\n|---|---|\n| `APP-001` | Use `x` |\n"
        self.assertEqual(list(migrate.table_rows(table)), ["APP-001"])

    def test_an_install_archives_nothing_from_a_long_backlog_or_changelog(self):
        files = {"docs/backlog/B-%03d-%s.md" % (n, "x" * 60): "# %s\n\nstatus: done\ndone: 2026-01-01\n" % ("Long title " * 12) for n in range(1, 260)}
        files["docs/CHANGELOG.md"] = "# Changelog\n" + "".join("\n## 2026-01-%02d\n\n- %s\n" % (day, "word " * 1000) for day in range(28, 0, -1))
        files["README.md"] = "[one](docs/backlog/B-001-%s.md)\n" % ("x" * 60)
        files["changelog.d/2026-02-01-new.md"] = "Waits for the merge\n"
        root = self.repo(files)
        self.installed(root)
        self.assertEqual([path for path in files if not os.path.exists(os.path.join(root, path))], [])
        self.assertGreater(len(self.text(root, generate.BACKLOG)), generate.BACKLOG_MAX_BYTES)
        self.assertEqual(old_repo.lost_lines(root, {generate.CHANGELOG: files["docs/CHANGELOG.md"]}), [])
        self.assertFalse(os.path.exists(os.path.join(root, generate.CHANGELOG_ARCHIVE)))
        generate.generate(root)
        self.assertLess(len(self.text(root, generate.BACKLOG)), generate.BACKLOG_MAX_BYTES)

    def test_a_heading_with_a_longer_code_is_not_cut(self):
        self.assertTrue(migrate.ticket_text("# APP-0010 investigation\n", "APP-001", {"status": "open"}).startswith("# APP-0010 investigation\n"))

    def test_a_generated_index_with_lines_a_person_added_is_kept_too(self):
        root = self.repo()
        self.installed(root)
        for path in (generate.OVERVIEW, generate.BACKLOG):
            self.assertTrue(generate.is_generated(root, path, self.text(root, path)), path)
        old_repo.write(root, {generate.OVERVIEW: self.text(root, generate.OVERVIEW).replace("written by hand: ", "written by hand: My own note. "),
                              generate.BACKLOG: self.text(root, generate.BACKLOG).replace("Check the request", "My own note. Check the request")})
        self.installed(root)
        self.assertIn("My own note.", self.text(root, "docs/CODE_OVERVIEW_DETAILS-2.md"))
        self.assertIn("My own note.", self.text(root, "docs/backlog/archive/legacy-backlog-2.md"))
        self.assertIn("[CODE_OVERVIEW_DETAILS-2.md](CODE_OVERVIEW_DETAILS-2.md)", self.text(root, generate.OVERVIEW))
        self.assertEqual(self.text(root, generate.OVERVIEW_DETAILS), old_repo.DESIGN)

    def test_a_backlog_without_codes_or_tickets_is_kept_whole(self):
        text = "# Backlog\n\n- Try [the plan](PLAN.md)\n"
        root = self.repo({"docs/BACKLOG.md": text, "docs/PLAN.md": "# Plan\n", "README.md": "# x\n"})
        self.installed(root)
        self.assertEqual(self.text(root, migrate.LEGACY_BACKLOG), text.replace("PLAN.md", "../../PLAN.md"))

    def test_a_code_used_twice_and_other_files_stay_and_are_named(self):
        root = self.repo({"docs/backlog/APP/APP-001.md": "# APP-001 One\n", "docs/backlog/OLD/APP-001.md": "# APP-001 Other\n",
                          "docs/backlog/APP/shot.png": "x", "README.md": "# x\n"})
        for table in ({}, {"docs/BACKLOG.md": "| Code | Item | Owner |\n|---|---|---|\n| [APP-001](backlog/OLD/APP-001.md) | Other | Sam |\n"}):
            old_repo.write(root, table)
            plan = install.make_plan(root, b"kit")
            self.assertNotIn("APP-001", " ".join(path for path in plan.writes if path.startswith("docs/backlog/APP-")))
            self.assertIn("none of the files in subfolders moved; give each its own code and move it to docs/backlog/ yourself: APP-001",
                          "\n".join(plan.notes))
        install.apply(root, plan, b"kit")
        self.assertEqual(self.text(root, "docs/backlog/OLD/APP-001.md"), "# APP-001 Other\n")
        self.assertEqual(self.text(root, "docs/backlog/APP/APP-001.md"), "# APP-001 One\n")
        self.assertTrue(os.path.exists(os.path.join(root, "docs/backlog/APP/shot.png")))
        self.assertIn("docs/backlog/APP/shot.png, docs/backlog/APP/APP-001.md, docs/backlog/OLD/APP-001.md", "\n".join(plan.notes))

    def test_a_link_to_a_ticket_folder_follows_it_only_when_the_folder_goes(self):
        root = self.repo({"docs/backlog/APP/APP-001.md": "# APP-001 One\n", "docs/backlog/OPS/OPS-001.md": "# OPS-001 Two\n",
                          "docs/backlog/OPS/shot.png": "x", "README.md": "[app](docs/backlog/APP/) [ops](docs/backlog/OPS)\n"})
        self.installed(root)
        self.assertIn("[app](docs/backlog/) [ops](docs/backlog/OPS)", self.text(root, "README.md"))

    def test_a_ticket_that_is_not_utf8_is_named_and_nothing_changes(self):
        root = self.repo({"docs/backlog/APP/APP-001.md": "# APP-001 One\n", "README.md": "# x\n"})
        with open(os.path.join(root, "docs/backlog/APP/APP-001.md"), "wb") as handle:
            handle.write(b"# APP-001 caf\xe9\n")
        before = git(["status", "--porcelain"], root)
        with self.assertRaisesRegex(errors.KitError, "docs/backlog/APP/APP-001.md is not UTF-8"):
            install.make_plan(root, b"kit")
        self.assertEqual(git(["status", "--porcelain"], root), before)

    def test_finished_and_unlisted_tickets(self):
        table = "# Backlog\n\n| Code | Item |\n|---|---|\n| APP-001 | One |\n\n## Done\n\n| Code | Item |\n|---|---|\n| APP-002 | Two |\n"
        root = self.repo({"docs/BACKLOG.md": table, "docs/backlog/APP/APP-001.md": "# APP-001: One\n\nstatus: blocked\n",
                          "docs/backlog/APP/APP-002.md": "no heading\n", "docs/backlog/done/APP-003.md": "# Three\n",
                          "docs/backlog/APP/APP-004.md": "# APP-004\n", "README.md": "# x\n"})
        plan = self.installed(root)
        fields = {name[:7]: generate.ticket_fields(self.text(root, "docs/backlog/" + name)) for name in generate._list(root, generate.BACKLOG_DIR)}
        self.assertEqual({code: (title, f["status"]) for code, (title, f) in fields.items()},
                         {"APP-001": ("One", "blocked"), "APP-002": ("Two", "done"), "APP-003": ("Three", "done"), "APP-004": ("APP-004", "open")})
        self.assertIn("finished ones: APP-004", "\n".join(plan.notes))

    def test_a_changelog_of_plain_sentences_is_kept_and_linked(self):
        root = self.repo({"docs/CHANGELOG.md": "# Changelog\n\nWe rewrote the server in May.\n", "README.md": "# x\n"})
        self.installed(root)
        self.assertIn("We rewrote the server in May.", self.text(root, migrate.LEGACY_CHANGELOG))
        self.assertIn("(changelog/before-kit-2.md)", self.text(root, generate.CHANGELOG))

    def test_a_link_to_a_section_reaches_the_heading_in_its_new_file(self):
        links = "[a](docs/backlog/APP/APP-036.md#app-036-keep-missed-photos-3-days) [b](docs/BACKLOG.md#backlog) [c](docs/BACKLOG.md)\n"
        ticket = "# APP-036 Keep missed photos 3 days\n\n[top](#app-036-keep-missed-photos-3-days)\n"
        root = self.repo(dict(old_repo.FILES, **{"docs/backlog/APP/APP-036.md": ticket, "README.md": links}))
        self.installed(root)
        new = "docs/backlog/APP-036-keep-missed-photos-3-days.md"
        self.assertIn("[a](%s#keep-missed-photos-3-days) [b](docs/backlog/archive/legacy-backlog.md#backlog) [c](docs/BACKLOG.md)" % new,
                      self.text(root, "README.md"))
        self.assertIn("# Keep missed photos 3 days\n", self.text(root, new))
        self.assertIn("[top](#keep-missed-photos-3-days)", self.text(root, new))

    def test_a_changelog_without_dated_entries_is_kept_and_linked(self):
        old = "# Changelog\n\n## v1.2.0\n\n- Tours. See [plan](PLAN.md).\n"
        root = self.repo({"docs/CHANGELOG.md": old, "docs/PLAN.md": "# Plan\n", "README.md": "# x\n"})
        self.installed(root)
        self.assertEqual(self.text(root, migrate.LEGACY_CHANGELOG), old.replace("PLAN.md", "../PLAN.md"))
        old_repo.write(root, {"changelog.d/2026-12-26-new.md": "New thing\n"})
        generate.generate(root)
        now = self.text(root, generate.CHANGELOG)
        self.assertIn("(changelog/before-kit-2.md)", now)
        self.assertIn("## 2026-12-26\n\n- New thing", now)
        self.assertEqual([a for a in install.make_plan(root, b"kit").actions if a[0] == "move"], [])

    def test_a_second_install_keeps_the_owners_to_do_rows(self):
        root = self.repo()
        self.installed(root)
        mine = self.text(root, "kit-todo").replace("existing before kit install", "waits for the new build").replace("deadline 20", "deadline 21")
        old_repo.write(root, {"kit-todo": mine, "tools/more.sh": "xcodebuild -list\n"})
        self.installed(root)
        now = self.text(root, "kit-todo")
        self.assertTrue(now.startswith(mine))
        self.assertEqual(now[len(mine):], 'todo rule="forbid:xcodebuild " file=tools/more.sh reason="existing before kit install"\n')

    def test_only_real_python_tests_get_a_pytest_row(self):
        cases = (({"tests/PlanTests.swift": "x"}, False), ({"tests/helper.py": "x = 1\n"}, False), ({"tests/test_a.py": "x = 1\n"}, True),
                 ({"src/a_test.py": "x = 1\n", "pyproject.toml": ""}, True), ({"tools/test_a.py": "x = 1\n"}, False), ({"pyproject.toml": ""}, False))
        for files, wanted in cases:
            settings = install.make_plan(self.repo(dict(files, **{"README.md": "# x\n"})), b"kit").writes["kit-settings"]
            self.assertEqual(any("pytest" in r.opts["run"] for r in load_text(settings).of("check")), wanted, files)

    def test_an_earlier_saved_hook_is_not_replaced(self):
        root = self.repo({"README.md": "# x\n"})
        hooks = os.path.join(root, git(["rev-parse", "--git-path", "hooks"], root))
        for text in ("first", "second"):
            with open(os.path.join(hooks, "pre-commit"), "w") as handle:
                handle.write(text)
            install.install_hooks(root)
        self.assertEqual([self.text(hooks, "pre-commit.before-kit" + end) for end in ("", "-2")], ["first", "second"])
        self.assertEqual(install.hook_changes(root), [], "the kit's own hooks are left alone")
        os.chmod(os.path.join(hooks, "pre-commit"), 0o644)
        install.install_hooks(root)
        self.assertTrue(os.access(os.path.join(hooks, "pre-commit"), os.X_OK))
        own = templates.PRE_COMMIT_HOOK.replace("exec ", "npm test && exec ")
        old_repo.write(hooks, {"pre-commit": own})
        self.assertIn(("hook", "pre-commit (the one there now is kept as pre-commit.before-kit-3)"), install.make_plan(root, b"kit").actions)
        install.install_hooks(root)
        self.assertEqual(self.text(hooks, "pre-commit.before-kit-3"), own)
        shared = os.path.join(root, "shared-hook")
        for target in (shared, os.path.join(root, "missing")):
            old_repo.write(root, {"shared-hook": "run kit.pyz and more\n"})
            os.unlink(os.path.join(hooks, "pre-commit"))
            os.symlink(target, os.path.join(hooks, "pre-commit"))
            install.install_hooks(root)
            self.assertFalse(os.path.islink(os.path.join(hooks, "pre-commit")))
        self.assertEqual(self.text(root, "shared-hook"), "run kit.pyz and more\n")
        self.assertFalse(os.path.exists(os.path.join(root, "missing")))
        self.assertEqual([os.readlink(os.path.join(hooks, "pre-commit.before-kit-%d" % n)) for n in (4, 5)], [shared, os.path.join(root, "missing")])


class ChangelogFoldTest(Repo):
    def test_entries_that_share_a_date_all_survive_a_fold(self):
        root = self.repo()
        old_repo.write(root, {"changelog.d/2026-12-04-a.md": "Folded a\n", "changelog.d/2026-12-26-b.md": "Folded b\n"})
        generate.generate(root)
        text = self.text(root, generate.CHANGELOG)
        wanted = ["Folded b", "Folded a", "second release of the day", "Second entry.", "first release of the day", "First entry.", "Tour entry."]
        self.assertEqual(sorted(wanted, key=text.index), wanted)
        old_repo.write(root, {"changelog.d/2026-12-04-c.md": "Folded c\n"})
        generate.generate(root)
        self.assertIn("## 2026-12-04\n\n- Folded a\n- Folded c\n", self.text(root, generate.CHANGELOG))


class AllowTest(Repo):
    def test_allow_lets_the_recommended_call_through_and_nothing_else(self):
        row = parse_rows('forbid "xcodebuild " in=. allow="kit ios xcodebuild ,kit.pyz ios xcodebuild "')[0]
        for text, bad in (("kit ios xcodebuild -- -list", False), ("python3 kit.pyz ios xcodebuild -- build", False), ("xcodebuild -list", True),
                          ("kit ios xcodebuild -- -list && xcodebuild -list", True), ("/usr/bin/xcodebuild -list", True),
                          ("env PLATFORM=ios xcodebuild -list", True), ("otherkit ios xcodebuild -list", True),
                          ("my-kit ios xcodebuild -list", True), ("./kit ios xcodebuild -- -list", False)):
            self.assertEqual(rules.forbidden(row, text), bad, text)

    def test_allow_that_cannot_work_is_refused(self):
        for line in ('forbid "a" in=. allow="b"', 'forbid "a+" in=. regex=yes allow="aa+"', 'restrict "a" in=x allow="ab"'):
            with self.assertRaises(errors.KitError, msg=line):
                load_text(line)


if __name__ == "__main__":
    unittest.main()
