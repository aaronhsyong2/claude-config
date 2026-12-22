"""Run: python3 -m unittest discover -s tests -p 'test_native_settings.py'"""

import json
import shlex
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

from native_settings import RenderError, render  # noqa: E402

TEMPLATE_SETTINGS = json.loads((REPO / "settings.json").read_text())
TEMPLATE_CODEX = tomllib.loads((REPO / ".codex/config.toml").read_text())
ROLES = {k: v for k, v in TEMPLATE_CODEX["agents"].items() if isinstance(v, dict)}


def commands(settings):
    return [
        hook["command"]
        for groups in settings["hooks"].values()
        for group in groups
        for hook in group["hooks"]
    ]


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "a home"
        self.claude = self.home / ".claude/settings.json"
        self.codex = self.home / ".codex/config.toml"

    def put(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())


class FreshHome(Base):
    def test_returns_both_absolute_paths_and_writes_nothing(self):
        out = render(self.home)
        self.assertEqual(set(out), {self.claude, self.codex})
        self.assertFalse(self.home.exists())

    def test_seeds_templates_with_adapted_quoted_hook_paths(self):
        out = render(self.home)
        settings = json.loads(out[self.claude])
        for command in commands(settings):
            script = Path(shlex.split(command)[1])
            self.assertEqual(script.parent, self.home / ".claude/hooks")
        self.assertEqual(settings["permissions"], TEMPLATE_SETTINGS["permissions"])
        self.assertEqual(out[self.codex], (REPO / ".codex/config.toml").read_bytes())

    def test_relative_home_rejected(self):
        with self.assertRaises(RenderError):
            render(Path("relative"))


class ExistingClaude(Base):
    def test_wrong_matcher_does_not_disable_guard(self):
        settings = json.loads(render(self.home)[self.claude])
        settings["hooks"]["PreToolUse"][0]["matcher"] = "Bash"
        self.put(self.claude, json.dumps(settings))
        groups = json.loads(render(self.home)[self.claude])["hooks"]["PreToolUse"]
        self.assertEqual([g["matcher"] for g in groups], ["Bash", "Write|Edit"])


    def test_complete_registrations_keep_bytes(self):
        text = render(self.home)[self.claude].decode().replace("\n", "\n\n", 1)
        self.put(self.claude, text)
        self.assertEqual(render(self.home)[self.claude], text.encode())

    def test_adds_only_missing_hooks_and_preserves_the_rest(self):
        mine = {"type": "command", "command": "node /x/caveman-activate.js"}
        existing = {
            "permissions": {"allow": ["Read"]},
            "env": {"TOKEN": "s3cret-é"},
            "hooks": {"SessionStart": [{"hooks": [mine]}]},
        }
        self.put(self.claude, json.dumps(existing))
        out = render(self.home)[self.claude]
        result = json.loads(out)
        self.assertEqual(result["permissions"], {"allow": ["Read"]})
        self.assertEqual(result["env"], existing["env"])
        self.assertNotIn("tui", result)
        self.assertEqual(result["hooks"]["SessionStart"], [{"hooks": [mine]}])
        self.assertEqual(result["hooks"]["PreToolUse"][0]["matcher"], "Write|Edit")
        self.assertEqual(len(commands(result)), 3)
        self.put(self.claude, out.decode())
        self.assertEqual(render(self.home)[self.claude], out)

    def test_unsupported_shapes_fail_without_leaking(self):
        for text in (
            "{ s3cret",
            '["s3cret"]',
            '{"hooks": ["s3cret"]}',
            '{"hooks": {"SessionStart": {"x": "s3cret"}}}',
            '{"hooks": {"SessionStart": [{"hooks": "s3cret"}]}}',
            '{"a": "s3cret", "a": 2}',
            '{"a": NaN}',
        ):
            with self.subTest(text=text):
                self.put(self.claude, text)
                with self.assertRaises(RenderError) as caught:
                    render(self.home)
                self.assertNotIn("s3cret", str(caught.exception))

    def test_dangling_symlink_fails(self):
        self.claude.parent.mkdir(parents=True)
        self.claude.symlink_to(self.home / "nowhere")
        with self.assertRaises(RenderError):
            render(self.home)


class ExistingCodex(Base):
    def test_updates_drifted_role_keys_and_appends_missing_roles(self):
        text = (
            "# mine\n"
            'sandbox_mode = "read-only"  # keep\n'
            "[mcp_servers.x]\n"
            'http_headers = { Authorization = "s3cret" }\n'
            "[agents.docs] # header note\n"
            'description = "old"  # why\n'
            'model = "custom"\n'
            "[agents.personal]\n"
            'description = "mine"\n'
        )
        self.put(self.codex, text)
        out = render(self.home)[self.codex].decode()
        data = tomllib.loads(out)
        for name, role in ROLES.items():
            self.assertEqual(data["agents"][name]["description"], role["description"])
            self.assertEqual(data["agents"][name]["config_file"], role["config_file"])
        self.assertEqual(data["agents"]["docs"]["model"], "custom")
        self.assertEqual(data["agents"]["personal"], {"description": "mine"})
        self.assertEqual(data["sandbox_mode"], "read-only")
        for absent in ("approval_policy", "web_search", "features"):
            self.assertNotIn(absent, data)
        self.assertNotIn("max_concurrent_threads_per_session", data["agents"])
        for kept in ("# mine", "# keep", "# header note", "  # why", "s3cret"):
            self.assertIn(kept, out)
        self.put(self.codex, out)
        self.assertEqual(render(self.home)[self.codex], out.encode())

    def test_preserves_crlf(self):
        self.put(self.codex, '[agents.docs]\r\ndescription = "old"\r\n')
        out = render(self.home)[self.codex]
        self.assertEqual(out.count(b"\n"), out.count(b"\r\n"))

    def test_unsupported_shapes_fail_without_leaking(self):
        for text in (
            'x = "s3cret',
            'agents = "s3cret"',
            'agents = { docs = { description = "s3cret" } }',
            '[agents]\ndocs = "s3cret"',
            '[agents."docs"]\ndescription = "s3cret"',
            '[agents.docs]\ndescription = """\ns3cret"""',
            'note = """\n[agents.docs]\ndescription = "s3cret"\n"""\n'
            '[agents.docs]\ndescription = "old"',
        ):
            with self.subTest(text=text):
                self.put(self.codex, text)
                with self.assertRaises(RenderError) as caught:
                    render(self.home)
                self.assertNotIn("s3cret", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
