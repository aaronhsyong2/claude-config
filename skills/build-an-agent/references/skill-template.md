# Skill template

Copy this directory structure for a new skill. Replace the bracketed parts and
delete the guidance comments.

```
my-skill/
├── SKILL.md
├── scripts/        # optional: deterministic helpers
└── references/     # optional: deep docs
```

## SKILL.md starter

```markdown
---
name: [kebab-case-name, matches the directory name]
description: [What it does, then the concrete situations that should trigger it.
  Be specific and slightly pushy — models under-trigger. e.g. "Diagnose Kafka
  consumer lag spikes. Use whenever the user reports lag, a stuck consumer group,
  or a billing-service latency alert, even if they don't mention Kafka by name."]
---

# [Skill Name]

[One or two sentences: what this skill is for and when it applies.]

## When this applies
[The trigger conditions in prose — reinforces the description.]

## Procedure
1. [First step. Say why it matters, not just what to do.]
2. [Which metrics/thresholds matter. Reference an MCP tool by name if relevant.]
3. [Run scripts/<name>.py to do the deterministic part — never eyeball it.]
4. [How to report / what "done" looks like.]

## Inputs & assumptions
[What must be true before this runs; what data it needs.]

## References
- references/[doc].md — [when to read it]
```

## Naming and scope rules

- One job per skill. If the description needs the word "and" twice, split it.
- Name the directory and the `name` field identically, in kebab-case.
- If a skill grows past ~500 lines, move detail into `references/` and link to it.

## When to add a script

Add `scripts/<name>.py` when a step has exactly one correct output and could be
unit-tested: parsing, validation, fixed API sequences, file transforms. The skill
body should say "run `scripts/<name>.py` and interpret its stdout" rather than
describing the logic for the model to reimplement each run.
