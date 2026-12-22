"""Desired native client settings for a home directory. Reads only, never writes.

render(home) returns exactly two entries, keyed by absolute path:
    home/.claude/settings.json
    home/.codex/config.toml
A value equal to the file's current bytes means nothing to change. Otherwise the
caller owns backup and writing, including symlinked targets (these are read
through, so replacing the path would replace the link). CODEX_HOME is ignored.
Values may contain credentials: do not log or diff them.

Raises RenderError, naming the file but never its contents, on any input that
cannot be updated safely.
"""

import copy
import json
import re
import shlex
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ROLE_KEYS = ("description", "config_file")
TEMPLATE_HOOK = re.compile(r"""(["']?)\$HOME/\.claude/hooks/([\w.-]+)\1""")


class RenderError(Exception):
    pass


def render(home: Path) -> dict[Path, bytes]:
    if not home.is_absolute():
        raise RenderError("home must be an absolute path")
    claude = home / ".claude/settings.json"
    codex = home / ".codex/config.toml"
    return {claude: _claude(claude, home), codex: _codex(codex)}


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        if path.is_symlink():
            raise RenderError(f"{path}: dangling symlink") from None
        return None
    except OSError as error:
        raise RenderError(f"{path}: {error.strerror}") from None


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def _reject_constant(_):
    raise ValueError("non-standard number")


def _parse_settings(path: Path, raw: bytes) -> dict:
    """Parse and check the shape of everything under "hooks"."""
    try:
        data = json.loads(
            raw.decode(),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
        for groups in data.get("hooks", {}).values():
            if not isinstance(groups, list):
                raise ValueError
            for group in groups:
                if not isinstance(group["hooks"], list):
                    raise ValueError
                if not all(isinstance(h.get("command", ""), str) for h in group["hooks"]):
                    raise ValueError
        if not isinstance(data, dict):
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError):
        raise RenderError(f"{path}: invalid or unsupported JSON") from None
    return data


def _template_settings(home: Path) -> dict:
    path = REPO / "settings.json"
    data = _parse_settings(path, _read(path) or b"")
    hooks_dir = home / ".claude/hooks"

    def adapt(hook):
        command = TEMPLATE_HOOK.sub(
            lambda m: shlex.quote(str(hooks_dir / m[2])), hook["command"]
        )
        return {**hook, "command": command}

    hooks = {
        event: [{**g, "hooks": [adapt(h) for h in g["hooks"]]} for g in groups]
        for event, groups in data["hooks"].items()
    }
    return {**data, "hooks": hooks}


def _is_registered(hook: dict, groups: list) -> bool:
    """A tracked hook counts as present if its script runs anywhere in the event."""
    script = TEMPLATE_HOOK.search(hook["command"])
    needle = script[2] if script else hook["command"]
    pattern = re.compile(rf"(?<![\w.-]){re.escape(needle)}(?![\w.-])")
    return any(
        pattern.search(h.get("command", "")) for g in groups for h in g["hooks"]
    )


def _claude(path: Path, home: Path) -> bytes:
    raw = _read(path)
    template = _template_settings(home)
    if raw is None:
        return _dump(template)
    current = _parse_settings(path, raw)
    original = _parse_settings(REPO / "settings.json", _read(REPO / "settings.json"))
    hooks = dict(current.get("hooks", {}))
    changed = False
    for event, groups in template["hooks"].items():
        for group, source in zip(groups, original["hooks"][event]):
            missing = [
                adapted
                for adapted, tracked in zip(group["hooks"], source["hooks"])
                if not _is_registered(tracked, [
                    g for g in hooks.get(event, [])
                    if g.get("matcher") in (None, "", "*", group.get("matcher"))
                ])
            ]
            if missing:
                hooks[event] = [*hooks.get(event, []), {**group, "hooks": missing}]
                changed = True
    return _dump({**current, "hooks": hooks}) if changed else raw


def _dump(data: dict) -> bytes:
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode()


def _parse_toml(path: Path, text: str) -> dict:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        raise RenderError(f"{path}: invalid TOML") from None


def _set_role(path: Path, lines: list[str], name: str, updates: dict, eol: str) -> list[str]:
    """Return lines with the keys set inside the [agents.<name>] table."""
    header = re.compile(rf"\s*\[\s*agents\.{re.escape(name)}\s*\]\s*(#.*)?\r?")
    start = next((i for i, line in enumerate(lines) if header.fullmatch(line)), None)
    if start is None:
        raise RenderError(f"{path}: unsupported layout for agents.{name}")
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")),
        len(lines),
    )
    body = lines[start + 1 : end]
    added = []
    for key, value in updates.items():
        assignment = re.compile(
            rf"""(\s*{key}\s*=\s*)(?:"(?:[^"\\]|\\.)*"|'[^']*')(\s*(?:#.*)?\r?)"""
        )
        encoded = json.dumps(value, ensure_ascii=False)
        matches = [assignment.fullmatch(line) for line in body]
        if any(matches):
            body = [m[1] + encoded + m[2] if m else line for m, line in zip(matches, body)]
        else:
            added = [*added, f"{key} = {encoded}" + eol.removesuffix("\n")]
    return [*lines[: start + 1], *added, *body, *lines[end:]]


def _codex(path: Path) -> bytes:
    template_path = REPO / ".codex/config.toml"
    template_raw = _read(template_path)
    if template_raw is None:
        raise RenderError(f"{template_path}: missing template")
    raw = _read(path)
    if raw is None:
        return template_raw

    try:
        text = raw.decode()
    except UnicodeDecodeError:
        raise RenderError(f"{path}: not UTF-8") from None
    current = _parse_toml(path, text)
    roles = _parse_toml(template_path, template_raw.decode())["agents"]
    agents = current.get("agents", {})
    if not isinstance(agents, dict):
        raise RenderError(f"{path}: agents is not a table")

    eol = "\r\n" if "\r\n" in text else "\n"
    lines = text.split("\n")
    appended = ""
    expected = copy.deepcopy(current)
    for name, role in roles.items():
        if not isinstance(role, dict):
            continue
        wanted = {key: role[key] for key in ROLE_KEYS}
        existing = agents.get(name)
        if existing is None:
            entries = [f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in wanted.items()]
            appended += eol.join(["", f"[agents.{name}]", *entries, ""])
        elif not isinstance(existing, dict):
            raise RenderError(f"{path}: agents.{name} is not a table")
        else:
            updates = {k: v for k, v in wanted.items() if existing.get(k) != v}
            if updates:
                lines = _set_role(path, lines, name, updates, eol)
        expected.setdefault("agents", {}).setdefault(name, {}).update(wanted)

    result = "\n".join(lines)
    if appended:
        separator = "" if not result or result.endswith("\n") else eol
        result += separator + appended
    # Line editing is only trusted if reparsing shows the intended change and
    # nothing else. This rejects multiline strings, inline and dotted tables.
    if _parse_toml(path, result) != expected:
        raise RenderError(f"{path}: unsupported TOML layout")
    return result.encode()
