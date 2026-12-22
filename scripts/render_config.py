"""Render the desired Claude and Codex files for a home directory.

`render` reads this checkout and the existing instruction files under `home`,
and returns bytes. It never writes; applying the result is the caller's job.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BEGIN = "<!-- claude-config:begin -->"
END = "<!-- claude-config:end -->"

_HEADING = re.compile(r"(#{1,6})\s")
_FENCE = re.compile(r"\s*(```|~~~)")


def render(home: Path) -> dict[Path, bytes]:
    """Map absolute destination paths under `home` to their desired content.

    Raises ValueError on broken managed markers or an unexpected role adapter,
    and OSError or UnicodeDecodeError on unreadable input.
    """
    home = home.absolute()
    codex_agents = home / ".codex" / "AGENTS.md"
    claude_md = home / ".claude" / "CLAUDE.md"
    files = {
        codex_agents: _merge(codex_agents, REPO_ROOT / ".codex" / "AGENTS.md", _codex_note()),
        claude_md: _merge(claude_md, REPO_ROOT / "CLAUDE.md", ""),
    }
    for adapter in sorted((REPO_ROOT / ".codex" / "agents").glob("*.toml")):
        files[home / ".codex" / "agents" / adapter.name] = _role(adapter)
    return files


def _codex_note() -> str:
    return (
        f"Relative paths in this block resolve against `{REPO_ROOT}`. "
        "Roles installed in `~/.codex/agents/` already embed their definitions, "
        "so they do not read `agents/<role>.md` again.\n"
    )


def _merge(destination: Path, template_path: Path, note: str) -> bytes:
    """Put the template in the managed block and keep everything else."""
    template = template_path.read_text(encoding="utf-8")
    if BEGIN in template or END in template:
        raise ValueError(f"template contains managed markers: {template_path}")
    if destination.is_symlink() and not destination.is_file():
        raise ValueError(f"unavailable instruction link: {destination}")
    existing = destination.read_bytes().decode("utf-8") if destination.is_file() else ""
    body = template.rstrip("\n") + "\n" + (f"\n{note}" if note else "")
    block = f"{BEGIN}\n{body}{END}\n"

    span = _managed_span(existing, destination)
    if span:
        start, stop = span
        return (existing[:start] + block + existing[stop:]).encode("utf-8")

    local = _without_shared_sections(existing, template)
    return (f"{block}\n{local}" if local else block).encode("utf-8")


def _managed_span(text: str, source: Path) -> tuple[int, int] | None:
    """Return the offsets of the managed block, including its final newline."""
    begins = list(re.finditer(rf"^{re.escape(BEGIN)}\r?$\n?", text, re.MULTILINE))
    ends = list(re.finditer(rf"^{re.escape(END)}\r?$\n?", text, re.MULTILINE))
    if not begins and not ends:
        return None
    if len(begins) != 1 or len(ends) != 1 or ends[0].start() < begins[0].end():
        raise ValueError(f"broken claude-config markers in {source}")
    return begins[0].start(), ends[0].end()


def _without_shared_sections(existing: str, template: str) -> str:
    """Drop sections of an unmanaged file that the template already contains.

    Only exact matches (ignoring line endings and trailing space) are dropped,
    so a locally edited section survives.
    """
    shared = {_normalise(section) for section in _sections(template)}
    kept = [s for s in _sections(existing) if _normalise(s) not in shared]
    return "".join(kept).lstrip("\r\n")


def _sections(text: str) -> list[str]:
    """Split Markdown before each heading, ignoring headings in code fences."""
    sections: list[str] = []
    current: list[str] = []
    fenced = False
    for line in text.splitlines(keepends=True):
        if _FENCE.match(line):
            fenced = not fenced
        elif not fenced and _HEADING.match(line) and current:
            sections.append("".join(current))
            current = []
        current.append(line)
    if current:
        sections.append("".join(current))
    return sections


def _normalise(section: str) -> str:
    return "\n".join(line.rstrip() for line in section.splitlines()).strip("\n")


def _role(adapter_path: Path) -> bytes:
    """Build a Codex role that embeds its canonical Markdown definition."""
    adapter = tomllib.loads(adapter_path.read_text(encoding="utf-8"))
    name = adapter_path.stem
    pointer = rf"Before acting, read `agents/{re.escape(name)}\.md` completely[^.]*\.\s*"
    match = re.match(pointer, adapter["developer_instructions"])
    if not match:
        raise ValueError(f"adapter does not point at agents/{name}.md: {adapter_path}")
    constraints = adapter["developer_instructions"][match.end():].strip()

    canonical_path = REPO_ROOT / "agents" / f"{name}.md"
    canonical = canonical_path.read_text(encoding="utf-8")
    frontmatter = re.match(r"---\n.*?\n---\n", canonical, re.DOTALL)
    if not frontmatter:
        raise ValueError(f"missing frontmatter: {canonical_path}")

    instructions = (
        f"{canonical[frontmatter.end():].strip()}\n\n"
        "## Codex constraints (these override the role definition above)\n\n"
        f"{constraints}\n"
    )
    settings = {**adapter, "developer_instructions": instructions}
    lines = [f"{key} = {_toml_string(value)}\n" for key, value in settings.items()]
    header = "# Generated by scripts/render_config.py. Edit the sources, not this file.\n"
    return (header + "".join(lines)).encode("utf-8")


def _toml_string(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError(f"role settings must be strings, got {value!r}")
    # A JSON string is a valid TOML basic string, except that TOML rejects raw DEL.
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")
