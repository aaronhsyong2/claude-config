# Issue tracker: GitHub

Issues and specs for this repo live as GitHub issues. Use the `gh` CLI for all operations.

## Conventions

- **Create an issue**: `gh issue create --title "..." --body "..."`. Use a heredoc for multi-line bodies.
- **Read an issue**: `gh issue view <number> --comments`, filtering comments by `jq` and also fetching labels.
- **List issues**: `gh issue list --state open --json number,title,body,labels,comments --jq '[.[] | {number, title, body, labels: [.labels[].name], comments: [.comments[].body]}]'` with appropriate `--label` and `--state` filters.
- **Comment on an issue**: `gh issue comment <number> --body "..."`
- **Apply / remove labels**: `gh issue edit <number> --add-label "..."` / `--remove-label "..."`
- **Close**: `gh issue close <number> --comment "..."`

Infer the repo from `git remote -v` — `gh` does this automatically when run inside a clone.

## When a skill says "publish to the issue tracker"

Create a GitHub issue.

## When a skill says "fetch the relevant ticket"

Run `gh issue view <number> --comments`.

## Pull requests as a request surface

External pull requests are triaged: **no**. If yes, define "external" here. Issues and PRs share one number space; resolve a bare `#42` with `gh pr view 42`, then `gh issue view 42`.

## Wayfinding operations

- **Map**: an issue labelled `wayfinder:map`.
- **Child ticket**: a sub-issue of the map, labelled `wayfinder:<type>`. Without sub-issues, list it in the map body and start the ticket body with `Part of #<map>`.
- **Blocking**: native issue dependencies. Without them, a `Blocked by: #<n>` line in the ticket body.
- **Claim**: assign yourself before starting work.
- **Frontier**: open, unassigned children whose blockers are all closed.
- **Resolve**: comment the answer, close the ticket, add its link to the map's Decisions-so-far.
