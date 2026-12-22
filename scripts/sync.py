#!/usr/bin/env python3
"""Link this checkout's skills, agents, commands, rules and hooks into a home directory.

Any conflict stops --apply before the first write. Everything --apply replaces moves
to ~/.local/state/claude-config-sync/<run>/files, and --rollback moves it back.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import filecmp
import hashlib
import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
STATE = Path(".local/state/claude-config-sync")
SHARED_SKILLS = Path(".agents/skills")
CODEX_SKILLS = Path(".codex/skills")
RULES = Path(".claude/rules")
SKILL_TARGETS = {
    "skills": (SHARED_SKILLS, Path(".claude/skills")),
    ".codex/skills": (SHARED_SKILLS,),
}
FILE_TARGETS = {
    "agents": ("*.md", Path(".claude/agents")),
    "commands": ("*.md", Path(".claude/commands")),
    "rules": ("**/*.md", RULES),
    "hooks": ("*", Path(".claude/hooks")),
}
SOURCES = (*SKILL_TARGETS, *FILE_TARGETS)
TARGET_ROOTS = (SHARED_SKILLS, Path(".claude/skills"), *(t for _, t in FILE_TARGETS.values()))
IGNORED = {".DS_Store"}


class SyncError(Exception):
    """A problem to report before exiting with status 2."""


class Conflict(Exception):
    """State that sync must not overwrite. Exits with status 1."""


@dataclass(frozen=True)
class Action:
    path: str  # relative to home
    source: str | None  # link destination, or None to remove the entry
    replaces: bool  # an existing entry moves to the backup
    reason: str
    digest: str | None = None


@dataclass(frozen=True)
class Plan:
    actions: tuple[Action, ...]
    conflicts: tuple[str, ...]


# Planning


def inventory(repo):
    """Map each home-relative target to its source in the repo."""
    links = {}
    for source, targets in SKILL_TARGETS.items():
        for skill in sorted((repo / source).glob("*/SKILL.md")):
            for target in targets:
                path = target / skill.parent.name
                if path in links:
                    raise SyncError(f"{skill.parent} and {links[path]} both install to {path}")
                links[path] = skill.parent
    for source, (pattern, target) in FILE_TARGETS.items():
        for file in sorted((repo / source).glob(pattern)):
            if file.is_file() and not file.name.startswith("."):
                links[target / file.relative_to(repo / source)] = file
    if not links:
        raise SyncError(f"no installable files under {repo}")
    return links


def link_destination(link):
    """Return the absolute path one hop from link, with its parent directory resolved."""
    destination = Path(os.path.normpath(link.parent / os.readlink(link)))
    return Path(os.path.realpath(destination.parent)) / destination.name


def points_into_repo(link, repo):
    destination = Path(os.path.realpath(link))
    return any(destination.is_relative_to(repo / source) for source in SOURCES)


def identical(left, right):
    """Compare two trees by entry names, types, link text, bytes and the executable bit."""
    if left.is_symlink() or right.is_symlink():
        return left.is_symlink() and right.is_symlink() and os.readlink(left) == os.readlink(right)
    if left.is_dir() and right.is_dir():
        names = {p.name for p in left.iterdir()} - IGNORED
        if names != {p.name for p in right.iterdir()} - IGNORED:
            return False
        return all(identical(left / name, right / name) for name in names)
    if not (left.is_file() and right.is_file()):
        return False
    same_mode = (left.stat().st_mode ^ right.stat().st_mode) & 0o111 == 0
    return same_mode and filecmp.cmp(left, right, shallow=False)


def ancestors(relative):
    """Return the directories between home and relative, outermost first."""
    return list(relative.parents)[-2::-1]


def parent_conflict(home, relative):
    """Describe the first ancestor below home that is a symlink or not a directory."""
    for parent in ancestors(relative):
        path = home / parent
        if path.is_symlink():
            return f"{parent} is a symlink; sync will not write through it"
        if os.path.lexists(path) and not path.is_dir():
            return f"{parent} is not a directory"
    return None


def check_target(home, relative, source, adopted):
    """Return the action one target needs, None if it is current, or raise Conflict."""
    path = home / relative
    if problem := parent_conflict(home, relative):
        raise Conflict(problem)
    if not os.path.lexists(path):
        return Action(str(relative), str(source), False, "link")
    if path.is_symlink() and link_destination(path) == source:
        return None
    if path.is_symlink() and os.path.realpath(path) == str(source):
        reason = "relink"
    elif identical(path, source):
        reason = "replace identical copy"
    elif relative in adopted:
        reason = "adopt (local version moves to backup)"
    else:
        raise Conflict(f"{relative} differs from the repo; review it, then pass --adopt {relative}")
    return Action(str(relative), str(source), True, reason)


def check_legacy(home, name, source, repo, adopted):
    """Return the removal one ~/.codex/skills entry needs, None to keep it, or raise Conflict."""
    relative = CODEX_SKILLS / name
    path = home / relative
    if path.is_symlink() and link_destination(path) in {repo / root / name for root in SKILL_TARGETS}:
        reason = "retire legacy link"
    elif source is None:
        return None
    elif identical(path, source):
        reason = "retire identical legacy copy"
    elif relative in adopted:
        reason = "retire legacy version (moves to backup)"
    else:
        raise Conflict(f"{relative} differs from the repo skill; review it, then pass --adopt {relative}")
    if problem := parent_conflict(home, relative):
        raise Conflict(problem)
    return Action(str(relative), None, True, reason)


def stale_links(home, repo, links):
    """Yield dangling links into the repo that no longer match an inventory entry."""
    for root in TARGET_ROOTS:
        if problem := parent_conflict(home, root / "entry"):
            raise Conflict(problem)
        for directory, dirs, files in os.walk(home / root):
            for name in sorted(dirs + files):
                path = Path(directory, name)
                relative = path.relative_to(home)
                if relative in links or not path.is_symlink() or path.exists():
                    continue
                if points_into_repo(path, repo):
                    yield relative
            if root != RULES:  # only rules are nested
                break


def legacy_skills(home, links):
    """Map each visible ~/.codex/skills entry to the repo skill of that name, if any."""
    folder = home / CODEX_SKILLS
    names = sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []
    return {n: links.get(SHARED_SKILLS / n) for n in names if not n.startswith(".")}


def rendered_files(home, repo):
    if not (repo / ".codex/config.toml").exists() and repo != REPO:
        return {}
    if sys.version_info < (3, 11):
        raise SyncError("Python 3.11 or newer is required")
    import native_settings
    import render_config

    for folder in (".claude", ".codex", ".codex/agents"):
        if problem := parent_conflict(home, Path(folder) / "file"):
            raise Conflict(problem)
    try:
        files = {**native_settings.render(home), **render_config.render(home)}
    except (native_settings.RenderError, ValueError) as error:
        raise SyncError(str(error)) from error
    return {p.relative_to(home): data for p, data in files.items()}


def check_file(home, relative, data, adopted, previous):
    path = home / relative
    role = relative.parent == Path(".codex/agents")
    present = os.path.lexists(path)
    if path.is_symlink():
        if not role or link_destination(path) != REPO / relative:
            raise Conflict(f"{relative} is an external symlink; move it aside first")
    elif present:
        if not path.is_file():
            raise Conflict(f"{relative} is not a regular file")
        old = path.read_bytes()
        if old == data:
            return None
        if role and relative not in adopted and previous.get(str(relative)) != hashlib.sha256(old).hexdigest():
            raise Conflict(f"{relative} differs locally; review it, then pass --adopt {relative}")
    return Action(str(relative), None, present, "render", hashlib.sha256(data).hexdigest())


def build_plan(home, repo, adopted, files):
    links = inventory(repo)
    check_state(home)
    previous = {a.path: a.digest for _, run in read_runs(home) for a in run["actions"] if a.digest}
    known = {p for p in files if p.parent == Path(".codex/agents")} | set(links) | {CODEX_SKILLS / p.name for p in links if p.parent == SHARED_SKILLS}
    if unknown := sorted(str(p) for p in adopted - known):
        raise SyncError(f"--adopt path is not managed by sync: {', '.join(unknown)}")
    checks = [
        *(lambda r=r, data=data: check_file(home, r, data, adopted, previous) for r, data in files.items()),
        *(lambda r=r, s=s: check_target(home, r, s, adopted) for r, s in links.items()),
        *(lambda n=n, s=s: check_legacy(home, n, s, repo, adopted)
          for n, s in legacy_skills(home, links).items()),
    ]
    actions, conflicts = [], []
    for check in checks:
        try:
            actions.append(check())
        except Conflict as error:
            conflicts.append(str(error))
    actions += [Action(str(r), None, True, "remove stale link") for r in stale_links(home, repo, links)]
    return Plan(tuple(a for a in actions if a), tuple(dict.fromkeys(conflicts)))


# Journals and rollback


def read_runs(home):
    """Return (folder, journal) for each recorded run not yet rolled back, oldest first."""
    runs = []
    for path in sorted((home / STATE).glob("*/journal.json")):
        try:
            if path.parent.is_symlink() or path.is_symlink():
                raise SyncError(f"unexpected journal link: {path}")
            journal = json.loads(path.read_text())
            if journal["status"] != "rolled-back":
                actions = [Action(**a) for a in journal["actions"]]
                for name in [*journal["dirs"], *(a.path for a in actions)]:
                    relative = Path(name)
                    if not relative.parts or relative.parts[0] not in {".claude", ".codex", ".agents"} or ".." in relative.parts:
                        raise SyncError(f"unsafe path in journal {path}")
                runs.append((path.parent, {**journal, "actions": actions}))
        except (ValueError, KeyError, TypeError) as error:
            raise SyncError(f"cannot read journal {path}: {error!r}") from error
    return runs


def check_state(home):
    if problem := parent_conflict(home, STATE / "run"):
        raise Conflict(problem)
    if any(journal["status"] != "applied" for _, journal in read_runs(home)):
        raise Conflict("an earlier run was interrupted; run --rollback first")


def write_journal(run, status, actions, dirs):
    temporary = run / "journal.tmp"
    data = {"status": status, "actions": [asdict(a) for a in actions], "dirs": dirs}
    temporary.write_text(json.dumps(data, indent=2) + "\n")
    os.replace(temporary, run / "journal.json")


def create_run(home):
    state = home / STATE
    state.mkdir(parents=True, exist_ok=True)
    numbers = [int(p.name) for p in state.iterdir() if p.name.isdigit()]
    run = state / f"{max(numbers, default=0) + 1:06d}"
    run.mkdir(mode=0o700)
    return run


def perform(home, run, actions, dirs, files):
    for name in dirs:
        (home / name).mkdir(exist_ok=True)
    for action in actions:
        path, backup = home / action.path, run / "files" / action.path
        if action.digest:
            staged = run / "pending"
            with os.fdopen(os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
                stream.write(files[Path(action.path)])
        if action.replaces:
            backup.parent.mkdir(parents=True, exist_ok=True)
            os.rename(path, backup)
        if action.digest:
            os.replace(staged, path)
        elif action.source:
            os.symlink(action.source, path)


def apply(home, actions, files):
    """Carry out the actions, undoing all of them if one fails. Return the run folder."""
    parents = {p for a in actions if a.source or a.digest for p in ancestors(Path(a.path))}
    dirs = sorted(str(p) for p in parents if not (home / p).exists())
    run = create_run(home)
    write_journal(run, "applying", actions, dirs)
    try:
        perform(home, run, actions, dirs, files)
        write_journal(run, "applied", actions, dirs)
    except BaseException as error:
        try:
            undo(home, run, {"status": "applying", "actions": actions, "dirs": dirs})
        except (Conflict, OSError) as failure:
            raise SyncError(f"apply failed ({error}); automatic rollback failed too: {failure}") from error
        if isinstance(error, OSError):
            raise SyncError(f"apply failed and was rolled back: {error}") from error
        raise
    return run


def undo_step(home, run, action, finished):
    """Return (unlink, restore) for one action, or raise Conflict if its state is unexpected."""
    path, backup = home / action.path, run / "files" / action.path
    if problem := parent_conflict(home, Path(action.path)):
        raise Conflict(problem)
    present, saved = os.path.lexists(path), os.path.lexists(backup)
    ours = bool(action.source) and path.is_symlink() and os.readlink(path) == action.source
    if action.digest and not path.is_symlink() and path.is_file():
        ours = hashlib.sha256(path.read_bytes()).hexdigest() == action.digest
    if action.replaces and not saved and (finished or ours or not present):
        raise Conflict(f"backup for {action.path} is missing from {run}")
    if present and not ours and (finished or saved):
        raise Conflict(f"{action.path} changed since the run; move it aside first")
    return ours, saved


def undo(home, run, journal):
    """Reverse one run. Checks every path first, and can resume after an interruption."""
    actions, dirs = journal["actions"], journal["dirs"]
    finished = journal["status"] == "applied"
    steps = [(a, *undo_step(home, run, a, finished)) for a in actions]
    write_journal(run, "rolling-back", actions, dirs)
    for action, unlink, restore in reversed(steps):
        path = home / action.path
        if unlink:
            path.unlink()
        if restore:
            path.parent.mkdir(parents=True, exist_ok=True)
            os.rename(run / "files" / action.path, path)
    for name in reversed(dirs):
        with contextlib.suppress(OSError):  # keep directories that gained other files
            (home / name).rmdir()
    write_journal(run, "rolled-back", actions, dirs)


def rollback(home):
    if problem := parent_conflict(home, STATE / "run"):
        raise Conflict(problem)
    runs = read_runs(home)
    if not runs:
        raise Conflict("nothing to roll back")
    run, journal = runs[-1]
    undo(home, run, journal)
    print(f"rolled back {run}")


# Command line


@contextlib.contextmanager
def locked(home):
    descriptor = os.open(home, os.O_RDONLY)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise SyncError("another sync is running for this home") from error
        yield
    finally:
        os.close(descriptor)


def resolve_home(value, repo):
    home = Path(value).expanduser().resolve()
    if not home.is_dir():
        raise SyncError(f"home is not a directory: {home}")
    for relative in (*TARGET_ROOTS, CODEX_SKILLS, STATE):
        path = home / relative
        if path.is_relative_to(repo) or repo.is_relative_to(path):
            raise SyncError(f"{path} overlaps the checkout {repo}")
    return home


def adoption_path(value, home, typed_home):
    """Return an --adopt argument relative to home. Symlinks stay unresolved on purpose."""
    path = Path(os.path.normpath(home / Path(value).expanduser()))
    for base in (home, Path(os.path.abspath(Path(typed_home).expanduser()))):
        if path.is_relative_to(base):
            return path.relative_to(base)
    raise SyncError(f"--adopt path is outside home: {value}")


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--home", default=str(Path.home()), metavar="PATH",
                        help="default: your home directory")
    parser.add_argument("--adopt", action="append", default=[], metavar="PATH",
                        help="replace this locally different entry, keeping it in the backup; repeatable")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="exit 1 if anything is out of sync")
    mode.add_argument("--dry-run", action="store_true", help="show the plan; exit 1 only on conflicts")
    mode.add_argument("--apply", action="store_true", help="make the changes")
    mode.add_argument("--rollback", action="store_true", help="reverse the newest run not yet rolled back")
    args = parser.parse_args(argv)
    if args.rollback and args.adopt:
        parser.error("--adopt cannot be combined with --rollback")
    return args


def sync(args, home, repo):
    adopted = {adoption_path(p, home, args.home) for p in args.adopt}
    files = rendered_files(home, repo)
    plan = build_plan(home, repo, adopted, files)
    for action in plan.actions:
        print(f"{action.reason}: {action.path}" + (f" -> {action.source}" if action.source else ""))
    for conflict in plan.conflicts:
        print(f"conflict: {conflict}", file=sys.stderr)
    if plan.conflicts:
        return 1
    if not plan.actions:
        print("in sync")
    elif args.apply:
        print(f"applied {len(plan.actions)} changes, recorded in {apply(home, plan.actions, files)}")
    return 1 if args.check and plan.actions else 0


def main(argv=None, repo=REPO):
    args = parse_args(argv)
    try:
        home = resolve_home(args.home, repo)
        if home == Path.home().resolve() and not args.rollback:
            for key, folder in (("CODEX_HOME", ".codex"), ("CLAUDE_CONFIG_DIR", ".claude")):
                if os.getenv(key) and Path(os.environ[key]).expanduser().resolve() != home / folder:
                    raise SyncError(f"custom {key} is unsupported; no changes made")
        with locked(home) if args.apply or args.rollback else contextlib.nullcontext():
            if args.rollback:
                rollback(home)
                return 0
            return sync(args, home, repo)
    except Conflict as error:
        print(f"conflict: {error}", file=sys.stderr)
        return 1
    except (SyncError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
