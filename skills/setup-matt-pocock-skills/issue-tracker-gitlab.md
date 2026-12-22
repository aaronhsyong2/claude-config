# Issue tracker: GitLab

Issues and specs for this repo live as GitLab issues. Use the [`glab`](https://gitlab.com/gitlab-org/cli) CLI for all operations.

## Conventions

- **Create an issue**: `glab issue create --title "..." --description "..."`. Use `--description-file -` with a heredoc for multi-line descriptions. Pass `--description -` to open an editor.
- **Read an issue**: `glab issue view <number> --comments`. Use `--output json` for machine-readable output.
- **List issues**: [`glab issue list --output json`](https://docs.gitlab.com/cli/issue/list/) with appropriate `--label` filters. Open issues are the default. Use `--closed` for closed issues or `--all` for both.
- **Comment on an issue**: `glab issue note <number> --message "..."`. GitLab calls comments "notes".
- **Apply / remove labels**: `glab issue update <number> --label "..."` / `--unlabel "..."`. Multiple labels can be comma-separated or by repeating the flag.
- **Close**: `glab issue close <number>`. `glab issue close` does not accept a closing comment, so post the explanation first with `glab issue note <number> --message "..."`, then close.
- **Merge requests**: GitLab calls PRs "merge requests". Use `glab mr create`, `glab mr view`, `glab mr note`, etc. — the same shape as `gh pr ...` with `mr` in place of `pr` and `note`/`--message` in place of `comment`/`--body`.

Infer the repo from `git remote -v` — `glab` does this automatically when run inside a clone.

## When a skill says "publish to the issue tracker"

Create a GitLab issue.

## When a skill says "fetch the relevant ticket"

Run `glab issue view <number> --comments`.

## Merge requests as a request surface

External merge requests are triaged: **no**. If yes, define "external" here. Issues use `#<n>` and merge requests `!<n>`.

## Wayfinding operations

- **Map**: an issue labelled `wayfinder:map`.
- **Child ticket**: an issue labelled `wayfinder:<type>`, listed in the map body, with `Part of #<map>` in its own body.
- **Blocking**: native "blocks" links where the plan offers them. Otherwise a `Blocked by: #<n>` line in the ticket body.
- **Claim**: assign yourself before starting work.
- **Frontier**: open, unassigned children whose blockers are all closed.
- **Resolve**: note the answer, close the ticket, add its link to the map's Decisions-so-far.
