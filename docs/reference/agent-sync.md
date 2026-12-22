---
title: "Agent configuration sync"
category: research
tags: [agent-config, claude-code, codex]
created: 2026-12-23
updated: 2026-12-23
status: active
related:
  - "[Skill Dependencies](skill-dependencies.md)"
---

# Agent configuration sync

## Installed workflow

Use the [shared installer](../../scripts/sync.py) described in [Step 4](../../README.md#step-4-sync-claude-code-and-codex).
It links each shared skill, installs Claude rules, hooks, commands and roles,
renders Codex roles from Markdown, and keeps personal instruction sections outside
managed blocks. The initial migration on this Mac passed a rollback rehearsal and
a second apply with no changes.

The review below records the **pre-migration** state and the reasons for the changes.

## Claude Code

Treat the checkout as the source of truth. The [README installation steps](../../README.md) copy files into `~/.claude/`. Pulling changes leaves those copies untouched, and copying again leaves renamed or deleted files behind.

- **Instructions.** Keep [CLAUDE.md](../../CLAUDE.md) short. Claude loads user instructions and rules across projects. Scope language rules with `paths` frontmatter where appropriate. Claude supports symlinks in rules directories. Check loaded instructions with `/memory`. [Anthropic’s memory guide](https://code.claude.com/docs/en/memory)
- **Skills.** Install each complete `skills/<name>/` directory under `~/.claude/skills/` so scripts and references travel with `SKILL.md`. Keep legacy commands thin. A personal skill can shadow a same-named project skill. Leave `skills/synced/` to Claude’s account sync. [Anthropic’s skills guide](https://code.claude.com/docs/en/skills)
- **Subagents.** Install `agents/*.md` under `~/.claude/agents/`. Project definitions in `.claude/agents/` win on name collisions, the reverse of skill precedence. Check both scopes when a role behaves unexpectedly. [Anthropic’s subagent guide](https://code.claude.com/docs/en/sub-agents)
- **Settings and hooks.** Review the diff against `~/.claude/settings.json` before applying [settings.json](../../settings.json). Resolve hook paths for the target machine and preserve local preferences. Use gitignored `.claude/settings.local.json` for personal project overrides. [Anthropic’s settings reference](https://code.claude.com/docs/en/settings)

For repeatable installs, track the files this repo manages. Preview changes, flag locally modified copies, and prune only previously installed files that still match the last install. Preserve machine-specific exclusions and unrelated files. Test from a separate project to catch dependencies on the checkout.

## Codex

- **Skills.** [OpenAI’s skills guide](https://learn.chatgpt.com/docs/build-skills) documents personal `~/.agents/skills/`, project `.agents/skills/`, and symlink support. This session also discovers the [installer’s](../../scripts/install-codex.sh) `~/.codex/skills/` links. Migrate one skill first and check for duplicate names before moving the rest. Codex can show both entries.
- **Instructions.** [Codex walks from the repository root to the working directory](https://learn.chatgpt.com/docs/agent-configuration/agents-md). The tracked [.codex/AGENTS.md](../../.codex/AGENTS.md) is an installer input. A fresh checkout lacks root guidance. Put repository rules in a root `AGENTS.md` and keep personal defaults in the user file. Claude can [import the shared file](https://code.claude.com/docs/en/memory) with `@AGENTS.md` in a project-level `CLAUDE.md`. Keep the current global Claude template separate.
- **Roles.** [Codex supports personal and project TOML agents](https://learn.chatgpt.com/docs/agent-configuration/subagents). The [backend adapter](../../.codex/agents/backend.toml) asks for a relative `agents/backend.md` that can resolve in an unrelated checkout. Generate personal TOML from the canonical Markdown body with native permissions, or resolve a stable installed path. Document which of the 15 Markdown roles need the 11 current adapters.
- **Configuration.** Keep [Codex settings](https://developers.openai.com/codex/config-basic/) and Claude settings native. Share policy intent and test each client's enforcement separately. Keep trust records, credentials, and machine paths local.

## Migration order

1. **Protect local instructions first.** On 2026-12-23, `scripts/install-codex.sh --check` flagged the new skill and the global instruction file. Applying the installer would back up and replace the latter, dropping the personal-context section from active use. Manage a delimited section or compose the file from shared and local inputs. Test that a second run is clean and local additions survive.
2. **Pilot with build-an-agent.** Of 35 shared skills, 34 Codex directories resolved to this checkout and only one Claude directory did. Claude had 32 matching names. The old Claude symlink and Codex copy held identical content before the portability edit. Point both clients at the repo directory, preserving old targets for rollback. Start fresh sessions outside this checkout, ask each to review a skill, and confirm it finds one entry and opens the bundled checklist.
3. **Extend the existing installer.** Give both clients one inventory with per-client exclusions, dry-run, check, backup and explicit apply. Check entire directories, stale links and duplicate names. Test fresh and upgraded homes, a locally edited file, and a role invoked from another repo before retiring legacy links.
