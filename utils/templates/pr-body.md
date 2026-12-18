# Writing a pull request

Use this guide when opening a PR or rewriting an existing one.

## Writing the title

A PR title can become the commit subject after a squash merge. Someone reading
`git log` should be able to tell what changed from the title alone.

- Start with a conventional commit prefix (`feat:`, `fix:`, `refactor:`,
  `perf:`, `docs:`, `test:`, `chore:`, `build:`, `ci:`, or `style:`).
- Name something a reader can find in the repository, such as a command, page,
  or setting. Say what changed about it.
- Avoid vague openings like “a change” or “what changed”.
- Describe what the code does in plain English. For example,
  `fix: reuse dropdown options across rows on the equipment admin page`.
- Use literal wording in the title and body. “Reduce the retry limit” says
  exactly what changed.
- Aim for fewer than 72 characters.

### Repository style

Use the first style guide you find in this order:

1. `.github/COMMIT_STYLE.md`
2. `.claude/commit-style.md`

If a guide exists, use it as the sole source of repository style alongside
the title rules above. Otherwise, check `git log --oneline -20` for local
conventions. If recent titles conflict with these rules, follow the rules and
mention the difference in your reply to the user.

## Finding related issues

Check the branch name, the user's request, and the commit messages for issue
references in the appropriate issue tracker.

- **GitHub.** A branch named `feature/123-foo` may refer to issue #123.
  Use `gh issue list` or `gh search issues "<keywords from the diff>"` to find
  other relevant issues. Read each candidate with `gh issue view <number>`.
- **Linear.** Look up the full issue ID (for example, `ENG-123`) or open the
  Linear issue URL. Search the relevant team or project for terms from the
  diff to find other issues that describe the same problem.

Read each issue and compare it with the diff before linking it.

## Drafting the body in two passes

1. Review all commits on the branch and draft a description of what changed
   and why. When updating a PR, write a fresh draft from the current diff.
2. Read the draft as someone coming to the change for the first time. Explain
   the problem and how the change addresses it. Cut references to earlier
   attempts or review conversations.

Use repository-relative paths for files.

When opening a PR or drafting a new description, run the
[fresh-reader loop](../references/communication.md) on the finished title
and body together. Check what reviewers infer about scope, tests actually
run and issues the change will close. Skip the loop for wording-only edits.

## Format

Start with one to three summary bullets, then give the test plan as a
checklist. Include next steps if relevant.

## Linking issues

List every related issue on its own line in the PR body:

| What the PR does | GitHub | Linear |
| --- | --- | --- |
| Fully resolves the issue | `Closes #123` | `Closes ENG-123` |
| Contributes to the issue | `Refs #123` | `Refs ENG-123` |
| Mentions the issue for context | `Refs #123` | `Related to ENG-123` |

If you found no related issues, mention that only in your reply to the user.
