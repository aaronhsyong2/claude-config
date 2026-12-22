# claude-config

Shared Claude Code and Codex configuration. The checkout is the source of truth. Files under `~/.claude/` and `~/.codex/` are installed from it.

- Edit sources here: `agents/`, `skills/`, `commands/`, `rules/`, `hooks/`. `CLAUDE.md` and `.codex/AGENTS.md` are templates for the personal instruction files.
- `.codex/agents/*.toml` are adapters for `agents/*.md`. `scripts/render_config.py` combines the two and returns the desired files without writing them.
- Do not change live files under the home directory unless the user asks. Preview the installer with `python3 scripts/sync.py --dry-run`.
- Keep credentials, trust records, machine paths and personal context out of the repo.

Tests (Python 3.11+):

```sh
python3 -m unittest discover -s tests
for test in tests/*.test.sh; do bash "$test"; done
```
