import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from render_config import BEGIN, END, render  # noqa: E402

PERSONAL = (
    "## Personal context\n\n"
    "- Never read ~/ai-context/private/ unless asked.\n"
)
CODEX = ".codex/AGENTS.md"
CLAUDE = ".claude/CLAUDE.md"
TEMPLATES = {CODEX: ".codex/AGENTS.md", CLAUDE: "CLAUDE.md"}


def template(target: str) -> str:
    return (ROOT / TEMPLATES[target]).read_text(encoding="utf-8")


class RenderTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)

    def write(self, target: str, text: str) -> None:
        path = self.home / target
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())

    def text(self, target: str) -> str:
        return render(self.home)[self.home / target].decode()

    def test_fresh_home_maps_both_instruction_files_and_all_roles(self):
        files = render(self.home)
        roles = {p.name for p in (ROOT / ".codex/agents").glob("*.toml")}
        expected = {self.home / CODEX, self.home / CLAUDE} | {
            self.home / ".codex/agents" / name for name in roles
        }
        self.assertEqual(set(files), expected)
        self.assertTrue(all(p.is_absolute() for p in files))

    def test_dangling_instruction_link_is_rejected(self):
        path = self.home / CLAUDE
        path.parent.mkdir()
        path.symlink_to(self.home / "missing")
        with self.assertRaises(ValueError):
            render(self.home)

    def test_render_writes_nothing(self):
        render(self.home)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_adopts_legacy_copy_without_duplicates(self):
        for target in TEMPLATES:
            with self.subTest(target=target):
                self.write(target, template(target) + "\n" + PERSONAL)
                out = self.text(target)
                headings = [
                    line for line in template(target).splitlines() if line.startswith("#")
                ]
                for heading in headings:
                    self.assertEqual(out.splitlines().count(heading), 1, heading)
                self.assertTrue(out.endswith(END + "\n\n" + PERSONAL))

    def test_adopts_crlf_legacy_copy(self):
        legacy = (template(CLAUDE) + "\n" + PERSONAL).replace("\n", "\r\n")
        self.write(CLAUDE, legacy)
        out = self.text(CLAUDE)
        self.assertEqual(out.count("## Web browsing"), 1)
        self.assertTrue(out.endswith(PERSONAL.replace("\n", "\r\n")))

    def test_keeps_locally_edited_section(self):
        edited = "## Web browsing\n\nUse Firefox only.\n"
        self.write(CLAUDE, edited)
        self.assertTrue(self.text(CLAUDE).endswith(edited))

    def test_ignores_headings_inside_code_fences(self):
        local = "## Mine\n\n```sh\n# Global Instructions\n```\n"
        self.write(CLAUDE, local)
        self.assertTrue(self.text(CLAUDE).endswith(local))

    def test_replaces_only_the_managed_block(self):
        before, after = "mine before\n\n", "\nmine after, no newline"
        self.write(CLAUDE, f"{before}{BEGIN}\nstale\n{END}\n{after}")
        out = self.text(CLAUDE)
        self.assertTrue(out.startswith(before + BEGIN))
        self.assertTrue(out.endswith(END + "\n" + after))
        self.assertNotIn("stale", out)

    def test_second_render_is_identical(self):
        self.write(CODEX, template(CODEX) + "\n" + PERSONAL)
        first = render(self.home)
        for path, data in first.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.assertEqual(render(self.home), first)

    def test_rejects_broken_markers(self):
        for broken in (f"{BEGIN}\n", f"{END}\n{BEGIN}\n", f"{BEGIN}\n{END}\n" * 2):
            with self.subTest(broken=broken):
                self.write(CLAUDE, broken)
                with self.assertRaises(ValueError):
                    render(self.home)

    def test_read_only_roles_are_registered_once_and_inherit_model(self):
        files = render(self.home)
        registry = tomllib.loads((ROOT / ".codex/config.toml").read_text())["agents"]
        for name in ("explorer", "docs-researcher", "code-reviewer"):
            registration = registry[name]
            role = tomllib.loads(files[self.home / ".codex" / registration["config_file"]].decode())
            self.assertEqual(role["name"], name)
            self.assertEqual(role["sandbox_mode"], "read-only")
            self.assertNotIn("model", role)
            self.assertEqual(role["description"], registration["description"])
        self.assertNotIn("docs_researcher", registry)
        self.assertNotIn("reviewer", registry)

    def test_roles_are_self_contained(self):
        files = render(self.home)
        for adapter in (ROOT / ".codex/agents").glob("*.toml"):
            with self.subTest(role=adapter.stem):
                source = tomllib.loads(adapter.read_text(encoding="utf-8"))
                role = tomllib.loads(
                    files[self.home / ".codex/agents" / adapter.name].decode()
                )
                canonical = (ROOT / "agents" / f"{adapter.stem}.md").read_text(
                    encoding="utf-8"
                )
                body = canonical.split("\n---\n", 1)[1].strip()
                instructions = role["developer_instructions"]
                self.assertIn(body, instructions)
                self.assertNotIn(f"agents/{adapter.stem}.md", instructions)
                for key in ("name", "description", "sandbox_mode"):
                    self.assertEqual(role[key], source[key])
                constraint = source["developer_instructions"].split(". ", 1)[1].strip()
                self.assertTrue(instructions.rstrip().endswith(constraint))


if __name__ == "__main__":
    unittest.main()
