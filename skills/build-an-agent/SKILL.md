---
name: build-an-agent
description: Reference architecture and procedure for building AI agents, agent skills, and agentic workflows the right way. Use this whenever the user wants to design, scaffold, refactor, or review an agent, a skill, an MCP integration, a system prompt, or a multi-step agentic workflow — even if they don't say the word "skill". Trigger on requests like "build an agent for X", "write a skill", "turn this workflow into a skill", "my system prompt is huge", "the agent keeps forgetting rules", "set up an MCP for the agent", or "make this agent more reliable".
---

# Build an Agent

This skill encodes a house style for building agents that stay reliable as they
grow. The core idea: **decouple the interface (what the agent can touch) from the
behavior (what the agent knows how to do)**, and load behavior on demand instead
of cramming it into one giant prompt.

Apply this whenever you design or refactor an agent, write a new skill, wire up an
MCP server, or someone complains that their agent is flaky, forgetful, or
expensive.

## The mental model

Three layers, kept strictly separate:

1. **MCP = plumbing / interface.** Tools, resources, and data access over a
   standard protocol. MCP exposes *capabilities* (query Datadog, open a PR, post
   to Slack). It has no idea what your job is or how your org does things.
2. **Skills = procedural memory / behavior.** A skill is a portable file-system
   directory holding the playbook: when to act, which steps to run, which metrics
   matter, which scripts to call. This is your domain expertise, version-controlled.
3. **The model = reasoning.** Orchestrates skills and MCP calls. It should hold as
   little standing context as possible so its attention stays sharp.

Kitchen analogy: MCP is the oven and the ingredients; a skill is the recipe and the
trained chef; the model is the line cook deciding what to make next.

## The anti-pattern to kill: the "god prompt"

The failure mode this whole approach fixes is stuffing every coding standard,
deployment checklist, banned library, and edge case into one massive system prompt.
It breaks because of **lost-in-the-middle**: when a model gets tens of thousands of
tokens of rules, attention anchors on the start and end and silently drops the
middle. The agent forgets to lint, uses deprecated endpoints, ignores rule #47.

If you catch yourself adding "always do X / never do Y" lines to a growing system
prompt, stop — that content belongs in a scoped skill that loads only when relevant.

## How to build a skill (the unit of agent behavior)

A skill is just a directory:

```
skill-name/
├── SKILL.md            # required
│   ├── YAML frontmatter: name + description (the trigger)
│   └── markdown body: step-by-step procedure
├── scripts/            # deterministic code the agent runs instead of improvising
└── references/         # deep docs loaded only when a step needs them
```

Procedure for authoring one:

1. **Scope it narrowly.** One skill = one coherent job (e.g. `diagnose-kafka-lag`,
   not `handle-all-incidents`). Narrow skills compose; broad ones become god prompts
   again. If a skill is becoming a manager, let it *call* smaller atomic skills
   rather than absorbing them.
2. **Write a sharp `description`.** Activation is semantic matching against this
   line. Vague descriptions trigger inconsistently. State plainly what the skill
   does AND the concrete situations that should fire it. Lean slightly pushy —
   models under-trigger skills more often than they over-trigger.
3. **Write the body as an imperative procedure.** Numbered steps, the metric
   thresholds that matter, the order of operations. Explain *why* a step matters
   instead of barking ALWAYS/NEVER — a model with good theory of mind follows
   reasoning better than rules. Keep it under ~500 lines.
4. **Push bulk detail into `references/`.** A 50-page architecture wiki does not
   belong in SKILL.md. Put it in `references/` and point to it; the agent pulls
   only the chunks it needs, when it reaches that step.
5. **Push deterministic work into `scripts/`.** See next section.
6. **Commit it to git.** Skills live next to your code, so agent behavior becomes
   subject to PRs, review, CI, and rollback. A bad agent action traces to a commit.

See `references/skill-template.md` for a fill-in-the-blank starting point and
`references/principles.md` for the deeper rationale.

## Protect the context window with progressive disclosure

Never load every skill into memory at once. Information arrives in three tiers:

- **Level 1 — metadata catalog (~30–50 tokens/skill):** only the name + description
  + triggers load at startup. The model uses this as a router.
- **Level 2 — procedure:** when a prompt semantically matches a skill, inject that
  skill's markdown body. Only that one.
- **Level 3 — deep retrieval:** bulky `references/` docs are parsed in chunks
  (bash/grep/RAG) only when a step needs them.

This lets you give an agent effectively unlimited domain knowledge without bloating
context or degrading reasoning. Design skills so the expensive detail sits at
Level 3, not Level 1 or 2.

## Offload deterministic tasks to bundled scripts

Models are strong heuristic reasoners and terrible at rigid, exact tasks. Making an
LLM hand-write a parser or validator on the fly invites hallucinated edge cases.

For anything deterministic — validating a CSV, parsing a custom log format, a fixed
API sequence, file manipulation — **bundle a pre-written, human-verified script** in
`scripts/` (e.g. `parse_billing_logs.py`). The agent runs it in a sandbox and reads
only stdout/stderr ("validation passed", "regex match failed on line 14"), then
adjusts its plan. The raw code never enters the context window. You get the
precision of real software fused with the flexibility of an LLM orchestrator.

Rule of thumb: if the task has one correct answer and you could unit-test it, it
should be a script, not a prompt.

## Compose, don't centralize

Skills can call other skills. Build a high-level `resolve-incident` skill that
*orchestrates* atomic skills (`fetch-k8s-logs`, `analyze-stack-trace`,
`post-incident-summary`) rather than one skill that does everything. You're building
an execution graph of capabilities, each independently testable and reusable.

## Secure the agent

Agentic access to prod infra is a real attack surface. Do not hard-code API keys —
they leak. Prefer scoped, short-lived, per-session tokens (OAuth 2.1 / PKCE,
dynamic client registration) so each agent can touch only what that task needs.
Treat every credential as zero-trust. (Managed identity platforms exist for this;
evaluate them on merit rather than defaulting to any one vendor.)

## Portability across agents

Keep the [Agent Skills](https://agentskills.io) directory in version control.
Expose the whole directory, including references and scripts, through each
client's discovery path. For personal skills use [Codex](https://developers.openai.com/codex/skills/)
`~/.agents/skills/<name>/` and [Claude Code](https://code.claude.com/docs/en/skills)
`~/.claude/skills/<name>/`. For project skills use the corresponding paths
relative to the repository root. Check for duplicate names and verify each
client can discover the skill and resolve its references.

## Pre-ship checklist

Before calling an agent or skill done, run through `references/checklist.md`.
