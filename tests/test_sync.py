"""Tests for scripts/sync.py. Every test writes to temporary directories only."""

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "sync.py"
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("sync", SCRIPT)
sync = importlib.util.module_from_spec(spec)
sys.modules["sync"] = sync
spec.loader.exec_module(sync)


def write(path, text="x\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def snapshot(root):
    """Map every path below root to its type and content, without following links."""
    result = {}
    for directory, dirs, files in os.walk(root):
        for name in dirs + files:
            path = Path(directory, name)
            key = str(path.relative_to(root))
            if path.is_symlink():
                result[key] = ("link", os.readlink(path))
            elif path.is_dir():
                result[key] = ("dir",)
            else:
                result[key] = ("file", path.read_bytes(), path.stat().st_mode)
    return result


class SyncCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.repo, self.home = base / "repo", base / "home"
        self.home.mkdir()
        write(self.repo / "skills/alpha/SKILL.md", "alpha\n")
        write(self.repo / "skills/alpha/references/note.md", "note\n")
        write(self.repo / "skills/beta/SKILL.md", "beta\n")
        write(self.repo / ".codex/skills/adapter/SKILL.md", "adapter\n")
        write(self.repo / "agents/backend.md", "backend\n")
        write(self.repo / "commands/plan.md", "plan\n")
        write(self.repo / "rules/common/style.md", "style\n")
        write(self.repo / "hooks/guard.sh", "guard\n")

    def run_sync(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                code = sync.main(["--home", str(self.home), *args], repo=self.repo)
            except SystemExit as error:
                code = error.code
        self.output = out.getvalue()
        return code

    def user_files(self):
        state = sync.STATE.parts[0]
        return {k: v for k, v in snapshot(self.home).items() if Path(k).parts[0] != state}

    def copy_alpha(self, relative):
        write(self.home / relative / "SKILL.md", "alpha\n")
        write(self.home / relative / "references/note.md", "note\n")
        return self.home / relative

    def assert_blocked(self, *args):
        before = snapshot(self.home)
        self.assertEqual(self.run_sync("--apply", *args), 1, self.output)
        self.assertEqual(snapshot(self.home), before)


class InstallTests(SyncCase):
    def test_fresh_home_gets_every_link_and_second_run_is_clean(self):
        self.assertEqual(self.run_sync("--apply"), 0, self.output)
        expected = {
            ".agents/skills/alpha": "skills/alpha",
            ".agents/skills/beta": "skills/beta",
            ".agents/skills/adapter": ".codex/skills/adapter",
            ".claude/skills/alpha": "skills/alpha",
            ".claude/skills/beta": "skills/beta",
            ".claude/agents/backend.md": "agents/backend.md",
            ".claude/commands/plan.md": "commands/plan.md",
            ".claude/rules/common/style.md": "rules/common/style.md",
            ".claude/hooks/guard.sh": "hooks/guard.sh",
        }
        links = {k: v[1] for k, v in self.user_files().items() if v[0] == "link"}
        self.assertEqual(links, {k: str(self.repo / v) for k, v in expected.items()})
        self.assertFalse((self.home / ".codex").exists())
        before = snapshot(self.home)
        self.assertEqual(self.run_sync("--check"), 0)
        self.assertEqual(self.run_sync("--apply"), 0)
        self.assertEqual(snapshot(self.home), before)

    def test_check_and_dry_run_write_nothing(self):
        self.assertEqual(self.run_sync("--check"), 1)
        self.assertEqual(self.run_sync("--dry-run"), 0)
        self.assertIn(".agents/skills/alpha", self.output)
        self.assertEqual(snapshot(self.home), {})

    def test_mode_is_required_and_exclusive(self):
        self.assertEqual(self.run_sync(), 2)
        self.assertEqual(self.run_sync("--check", "--apply"), 2)

    def test_identical_copies_are_replaced_and_restored(self):
        self.copy_alpha(".claude/skills/alpha")
        write(self.home / ".claude/agents/backend.md", "backend\n")
        before = self.user_files()
        self.assertEqual(self.run_sync("--apply"), 0, self.output)
        self.assertTrue((self.home / ".claude/skills/alpha").is_symlink())
        self.assertEqual(self.run_sync("--rollback"), 0, self.output)
        self.assertEqual(self.user_files(), before)

    def test_unrelated_entries_survive(self):
        write(self.home / ".claude/skills/mine/SKILL.md")
        write(self.home / ".claude/settings.json", "{}\n")
        write(self.home / ".codex/skills/.system/tool/SKILL.md")
        write(self.home / ".codex/agents/backend.toml")
        (self.home / ".claude/skills/other").symlink_to("../missing")
        before = self.user_files()
        self.assertEqual(self.run_sync("--apply"), 0, self.output)
        self.assertLessEqual(before.items(), self.user_files().items())

    def test_stale_repo_link_is_pruned_but_live_alias_stays(self):
        skills = self.home / ".claude/skills"
        skills.mkdir(parents=True)
        (skills / "gone").symlink_to(self.repo / "skills/gone")
        (skills / "alias").symlink_to(self.repo / "skills/alpha")
        self.assertEqual(self.run_sync("--apply"), 0, self.output)
        self.assertFalse((skills / "gone").is_symlink())
        self.assertTrue((skills / "alias").is_symlink())

    def test_link_routed_through_legacy_codex_entry_is_relinked(self):
        codex = self.home / ".codex/skills/alpha"
        claude = self.home / ".claude/skills/alpha"
        codex.parent.mkdir(parents=True)
        claude.parent.mkdir(parents=True)
        codex.symlink_to(self.repo / "skills/alpha")
        claude.symlink_to(codex)
        self.assertEqual(self.run_sync("--apply"), 0, self.output)
        self.assertEqual((claude / "SKILL.md").read_text(), "alpha\n")

    def test_name_collision_between_skill_and_adapter_is_an_error(self):
        write(self.repo / ".codex/skills/alpha/SKILL.md")
        self.assertEqual(self.run_sync("--dry-run"), 2)


class ConflictTests(SyncCase):
    def test_local_edit_blocks_everything_until_adopted(self):
        edited = self.copy_alpha(".claude/skills/alpha")
        write(edited / "SKILL.md", "local edit\n")
        self.assert_blocked()
        self.assertIn(".claude/skills/alpha", self.output)
        self.assertEqual(self.run_sync("--dry-run"), 1)
        before = self.user_files()
        self.assertEqual(self.run_sync("--apply", "--adopt", ".claude/skills/alpha"), 0, self.output)
        self.assertTrue(edited.is_symlink())
        self.assertEqual(self.run_sync("--rollback"), 0, self.output)
        self.assertEqual(self.user_files(), before)

    def test_extra_file_in_copy_is_a_local_edit(self):
        write(self.copy_alpha(".claude/skills/alpha") / "extra.md")
        self.assert_blocked()

    def test_foreign_symlink_needs_adoption_and_keeps_its_target(self):
        external = write(self.home / "external/SKILL.md", "ext\n").parent
        link = self.home / ".claude/skills/alpha"
        link.parent.mkdir(parents=True)
        link.symlink_to("../../external")
        self.assert_blocked()
        self.assertEqual(self.run_sync("--apply", "--adopt", str(link)), 0, self.output)
        self.assertEqual((external / "SKILL.md").read_text(), "ext\n")
        self.assertEqual(self.run_sync("--rollback"), 0)
        self.assertEqual(os.readlink(link), "../../external")

    def test_unknown_adoption_path_is_rejected(self):
        for path in (".claude/settings.json", "../elsewhere", "/etc/passwd"):
            self.assertEqual(self.run_sync("--apply", "--adopt", path), 2)
        self.assertEqual(snapshot(self.home), {})

    def test_symlinked_parent_is_refused_even_with_adoption(self):
        for parent in (".claude", ".claude/skills", ".agents", ".claude/rules/common", ".local"):
            with self.subTest(parent=parent):
                outside = self.home / "outside"
                outside.mkdir(exist_ok=True)
                link = self.home / parent
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to(outside)
                self.assert_blocked("--adopt", ".claude/skills/alpha")
                self.assertEqual(list(outside.iterdir()), [])
                link.unlink()

    def test_file_in_place_of_parent_is_refused(self):
        write(self.home / ".claude/skills")
        self.assert_blocked()

    def test_home_overlapping_repo_is_refused(self):
        before = snapshot(self.repo)
        self.home = self.repo
        self.assertEqual(self.run_sync("--apply"), 2)
        self.assertEqual(snapshot(self.repo), before)


class RetireTests(SyncCase):
    def test_repo_links_and_identical_copies_are_retired_and_restored(self):
        self.copy_alpha(".codex/skills/alpha")
        (self.home / ".codex/skills/adapter").symlink_to(self.repo / ".codex/skills/adapter")
        (self.home / ".codex/skills/gone").symlink_to(self.repo / "skills/gone")
        write(self.home / ".codex/skills/mine/SKILL.md")
        before = self.user_files()
        self.assertEqual(self.run_sync("--apply"), 0, self.output)
        self.assertEqual([p.name for p in (self.home / ".codex/skills").iterdir()], ["mine"])
        self.assertEqual(self.run_sync("--rollback"), 0, self.output)
        self.assertEqual(self.user_files(), before)

    def test_legacy_alias_survives_and_redirected_skill_needs_review(self):
        folder = self.home / ".codex/skills"
        folder.mkdir(parents=True)
        (folder / "alias").symlink_to(self.repo / "skills/alpha")
        self.assertEqual(self.run_sync("--apply"), 0, self.output)
        self.assertTrue((folder / "alias").is_symlink())
        (folder / "beta").symlink_to(self.repo / "skills/alpha")
        self.assert_blocked()

    def test_edited_legacy_copy_needs_adoption(self):
        legacy = self.copy_alpha(".codex/skills/alpha")
        write(legacy / "SKILL.md", "older wording\n")
        self.assert_blocked()
        self.assertEqual(self.run_sync("--apply", "--adopt", ".codex/skills/alpha"), 0, self.output)
        self.assertFalse(legacy.exists())
        self.assertEqual(self.run_sync("--check"), 0)
        self.assertEqual(self.run_sync("--rollback"), 0)
        self.assertEqual((legacy / "SKILL.md").read_text(), "older wording\n")


class RollbackTests(SyncCase):
    def journals(self):
        return sorted((self.home / sync.STATE).glob("*/journal.json"))

    def test_rollback_of_fresh_install_leaves_no_empty_directories(self):
        self.assertEqual(self.run_sync("--apply"), 0)
        self.assertEqual(self.run_sync("--rollback"), 0, self.output)
        self.assertEqual(self.user_files(), {})
        self.assertEqual(self.run_sync("--rollback"), 1)

    def test_rollback_refuses_when_a_target_changed(self):
        self.copy_alpha(".claude/skills/alpha")
        self.assertEqual(self.run_sync("--apply"), 0)
        target = self.home / ".claude/agents/backend.md"
        target.unlink()
        write(target, "new local file\n")
        before = snapshot(self.home)
        self.assertEqual(self.run_sync("--rollback"), 1)
        self.assertEqual(snapshot(self.home), before)

    def test_rollback_refuses_when_backup_is_missing(self):
        write(self.home / ".claude/agents/backend.md", "backend\n")
        self.assertEqual(self.run_sync("--apply"), 0)
        (self.journals()[0].parent / "files/.claude/agents/backend.md").unlink()
        before = snapshot(self.home)
        self.assertEqual(self.run_sync("--rollback"), 1)
        self.assertEqual(snapshot(self.home), before)

    def test_rollback_refuses_a_parent_that_became_a_symlink(self):
        self.assertEqual(self.run_sync("--apply"), 0)
        (self.home / ".claude").rename(self.home / "moved")
        (self.home / ".claude").symlink_to("moved")
        before = snapshot(self.home)
        self.assertEqual(self.run_sync("--rollback"), 1)
        self.assertEqual(snapshot(self.home), before)

    def test_runs_roll_back_newest_first_without_reusing_backups(self):
        self.assertEqual(self.run_sync("--apply"), 0)
        first = self.user_files()
        write(self.repo / "skills/gamma/SKILL.md")
        self.assertEqual(self.run_sync("--apply"), 0)
        self.assertEqual(len(self.journals()), 2)
        self.assertEqual(self.run_sync("--rollback"), 0)
        self.assertEqual(self.user_files(), first)
        self.assertEqual(self.run_sync("--rollback"), 0)
        self.assertEqual(self.user_files(), {})

    def test_failed_apply_restores_the_original_home(self):
        self.copy_alpha(".claude/skills/alpha")
        before = self.user_files()
        real, calls = os.symlink, []

        def flaky(*args, **kwargs):
            calls.append(args)
            if len(calls) == 5:
                raise OSError("disk full")
            return real(*args, **kwargs)

        with mock.patch.object(sync.os, "symlink", flaky):
            self.assertEqual(self.run_sync("--apply"), 2)
        self.assertIn("disk full", self.output)
        self.assertEqual(self.user_files(), before)

    def test_interrupted_run_blocks_apply_until_rolled_back(self):
        self.copy_alpha(".claude/skills/alpha")
        before = self.user_files()
        self.assertEqual(self.run_sync("--apply"), 0)
        journal = self.journals()[0]
        journal.write_text(json.dumps({**json.loads(journal.read_text()), "status": "applying"}))
        (self.home / ".claude/hooks/guard.sh").unlink()
        self.assertEqual(self.run_sync("--check"), 1)
        self.assert_blocked()
        self.assertIn("--rollback", self.output)
        self.assertEqual(self.run_sync("--rollback"), 0, self.output)
        self.assertEqual(self.user_files(), before)

    def test_journal_cannot_escape_home(self):
        self.assertEqual(self.run_sync("--apply"), 0)
        path = self.journals()[0]
        data = json.loads(path.read_text())
        data["dirs"].append("../outside")
        path.write_text(json.dumps(data))
        self.assertEqual(self.run_sync("--rollback"), 2)

    def test_corrupt_journal_is_reported(self):
        self.assertEqual(self.run_sync("--apply"), 0)
        self.journals()[0].write_text("{")
        self.assertEqual(self.run_sync("--rollback"), 2)


class RealRepoTests(unittest.TestCase):
    def test_cli_round_trip_against_this_checkout(self):
        with tempfile.TemporaryDirectory() as home:
            for mode, code in (("--check", 1), ("--apply", 0), ("--check", 0), ("--rollback", 0)):
                result = subprocess.run(
                    [sys.executable, str(SCRIPT), "--home", home, mode],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
