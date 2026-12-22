# Pre-ship checklist for an agent or skill

Run through this before considering an agent or skill done.

## Behavior is scoped, not centralized
- [ ] No single system prompt carries more than a short, stable core of rules.
- [ ] Domain-specific logic lives in scoped skills, not the base prompt.
- [ ] Each skill does one coherent job; nothing is a catch-all "do everything" skill.
- [ ] Manager skills *call* atomic skills instead of absorbing their logic.

## Triggering is reliable
- [ ] Every skill `description` states what it does AND when it should fire.
- [ ] Descriptions are specific enough to not collide with neighboring skills.
- [ ] Tested a few realistic prompts and confirmed the right skill activates.

## Context stays lean (progressive disclosure)
- [ ] Only metadata loads at startup; bodies load on match.
- [ ] Bulky docs are in `references/`, not inline in SKILL.md.
- [ ] SKILL.md bodies are under ~500 lines.

## Determinism is offloaded
- [ ] Anything with one correct answer (parsing, validation, fixed API calls) is a
      bundled script, not prose for the model to reimplement.
- [ ] The skill reads script stdout/stderr rather than pulling raw code into context.

## Interface vs. behavior is decoupled
- [ ] MCP/tools provide capabilities; skills provide the playbook that uses them.
- [ ] Swapping an MCP server doesn't require rewriting the skill's logic.

## Versioned and reviewable
- [ ] Skills are committed to git alongside the code they serve.
- [ ] A bad agent action can be traced to a specific commit and rolled back.

## Secure
- [ ] No hard-coded, long-lived API keys in skills or prompts.
- [ ] Agents use scoped, short-lived, per-session credentials (zero-trust).
- [ ] Each agent can touch only what its task requires.

## Portable
- [ ] The skill directory works unchanged across the agents you run.
- [ ] Instruction files (AGENTS.md / CLAUDE.md) point at the same source of truth.
