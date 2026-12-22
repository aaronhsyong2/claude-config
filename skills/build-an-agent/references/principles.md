# Principles: why agents built this way stay reliable

Deeper rationale behind the procedure in SKILL.md. Read this when designing a new
agent architecture or when deciding how to refactor a flaky one.

## The progression that led here

1. **Custom API wrappers (the monolith era).** Giving an LLM real-world access meant
   bespoke integration code per tool. Brittle, unshareable.
2. **MCP (Nov 2024).** A standard client/server protocol over JSON-RPC. Exposes three
   primitives: *resources* (read-only context), *tools* (actions), *prompts* (domain
   templates). This solved the *integration* problem — but standardizing the
   connection doesn't teach the model your job.
3. **The god-prompt regression.** With plumbing solved, people poured bespoke
   workflows into giant `system_prompt.txt` files. Context windows blew up, attention
   degraded, bills climbed.
4. **Agent skills (agentskills.io).** Modular, file-system procedural memory loaded on
   demand. The current best practice, and what this skill encodes.

## Lost-in-the-middle

Transformer attention does not weight a long context uniformly. Give a model 50k
tokens of rules and it anchors hardest on the beginning and end, with a measurable
trough in the middle. Rules buried mid-prompt get ignored or hallucinated over. This
is why "just add another line to the system prompt" degrades reliability past a
certain size — and why on-demand loading of small, relevant chunks beats one big
prompt.

## Skills as package management for behavior

Think npm/pip, but for agent behavior. Instead of one monolith trying to teach the
model everything at once, you maintain an indexed library of discrete, atomic
standard operating procedures, and the agent imports only what a given task needs.
Benefits that follow directly:

- **Version-controlled expertise.** Behavior is markdown + scripts in git. Prompt
  engineering stops being a dark art in a web UI and becomes reviewable software:
  PRs, CI, peer review, blame, rollback.
- **Composability.** Skills call skills, forming an execution graph rather than
  isolated silos.
- **Portability.** One open file-system standard runs across Claude Code, Cursor,
  Copilot, etc. Author once, share everywhere.

## Determinism vs. heuristics — use each for what it's good at

LLMs excel at fuzzy reasoning and orchestration; they are unreliable at rigid,
exact, repeatable computation. The architecture exploits this split deliberately:

- Let the **model** decide *what* to do and *in what order* (heuristic orchestration).
- Let **bundled scripts** do the parts with exactly one correct answer (deterministic
  execution), sandboxed, with only their stdout/stderr returning to the model.

Activation of a skill is itself semantic (non-deterministic) matching on the
description — which is precisely why description quality matters and why
performance-critical logic should sit in scripts, not in whether-the-skill-fired.

## The decoupling that makes it all hold together

The single most important structural choice: **separate the interface (MCP) from the
behavior (skills).** When those are tangled, every workflow change risks the
integration layer and vice versa, and complexity compounds until the agent collapses
under its own token bloat. Kept separate, each evolves independently — you can swap a
data source without touching a playbook, and revise a playbook without touching
plumbing.
