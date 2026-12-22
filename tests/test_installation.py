"""End-to-end contract for a shared installation, without touching the real home."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Installation(unittest.TestCase):
    def test_upgrade_is_repeatable(self):
        with tempfile.TemporaryDirectory(prefix="shared home ") as directory:
            home = Path(directory)
            codex = home / ".codex"
            codex.mkdir()
            local = "\n## Personal context\nKeep this local instruction.\n"
            baseline = (ROOT / ".codex/AGENTS.md").read_text()
            (codex / "AGENTS.md").write_text(baseline + local)
            (codex / "config.toml").write_text('# local\nmodel = "personal"\n')
            roles = codex / "agents"
            roles.mkdir()
            old_role = ROOT / ".codex/agents/backend.toml"
            (roles / old_role.name).symlink_to(old_role)
            original = old_role.read_bytes()
            command = [sys.executable, str(ROOT / "scripts/sync.py"), "--home", directory]

            def run(mode):
                result = subprocess.run(command + [mode], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            run("--dry-run")
            self.assertFalse((home / ".claude").exists())
            run("--apply")
            run("--check")
            run("--apply")
            run("--check")
            self.assertEqual((codex / "AGENTS.md").read_text().count(local.strip()), 1)
            self.assertIn('# local', (codex / "config.toml").read_text())
            config = tomllib.loads((codex / "config.toml").read_text())
            self.assertEqual(config["model"], "personal")
            for source in (ROOT / ".codex/agents").glob("*.toml"):
                role = config["agents"][source.stem]
                installed = codex / role["config_file"]
                self.assertFalse(installed.is_symlink())
                self.assertEqual(tomllib.loads(installed.read_text())["name"], source.stem)
            for client in (".agents", ".claude"):
                for skill in (ROOT / "skills").glob("*/SKILL.md"):
                    target = home / client / "skills" / skill.parent.name
                    self.assertEqual(target.resolve(), skill.parent)
            hooks = json.loads((home / ".claude/settings.json").read_text())["hooks"]
            self.assertIn(str(home), json.dumps(hooks))
            self.assertEqual(original, old_role.read_bytes())
            run("--rollback")
            self.assertTrue((roles / old_role.name).is_symlink())
            self.assertEqual((codex / "AGENTS.md").read_text(), baseline + local)
            self.assertEqual((codex / "config.toml").read_text(), '# local\nmodel = "personal"\n')
            self.assertFalse((home / ".claude").exists())
