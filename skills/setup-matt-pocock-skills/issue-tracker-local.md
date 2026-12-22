# Issue tracker: Local Markdown

Issues and specs for this repo live as markdown files in `.scratch/`.

## Conventions

- One feature per directory: `.scratch/<feature-slug>/`
- The spec is `.scratch/<feature-slug>/spec.md`, marked `Labels: epic`
- Implementation issues are `.scratch/<feature-slug>/issues/<NN>-<slug>.md`, numbered from `01`
- Triage state is recorded as a `Status:` line near the top of each issue file (see `triage-labels.md` for the role strings)
- Comments and conversation history append to the bottom of the file under a `## Comments` heading

## When a skill says "publish to the issue tracker"

Create a new file under `.scratch/<feature-slug>/` (creating the directory if needed).

## When a skill says "fetch the relevant ticket"

Read the file at the referenced path. The user will normally pass the path or the issue number directly.

## Wayfinding operations

- **Map**: `.scratch/<effort>/map.md`, marked `Labels: wayfinder:map`.
- **Child ticket**: `.scratch/<effort>/issues/<NN>-<slug>.md` with `Labels: wayfinder:<type>` and `Status: open` lines.
- **Blocking**: a `Blocked by: <NN>, <NN>` line.
- **Claim**: set `Status: claimed` before starting work.
- **Frontier**: `Status: open` tickets whose blockers are all `Status: resolved`.
- **Resolve**: append the answer under `## Answer`, set `Status: resolved`, link it from the map's Decisions-so-far.
