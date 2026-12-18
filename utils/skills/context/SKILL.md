---
name: context
description: >
  Get up to speed on a task and set the working approach for the session.
  Inspect the branch, working tree, recent commits, and any ticket, issue, PR,
  or plan the user points at. Summarise what's underway, where things stand,
  and what to do next. Use when the user invokes /context, starts a session,
  switches tasks, or asks to get oriented or catch up on a branch.
argument-hint: "[ticket, branch, plan file, or guidance]"
---

# Gather task context

Find out what the user is working on, where the work lives, and what's
already happened. Orientation is read-only. Inspect files, branches, and
external sources without changing them. If the user also asked you to act,
continue after orientation within the authorised scope.

## Understand the intent

Start with what the user supplied.

- **Ticket or issue** (`#123`, `PROJ-123`, or a URL). Read the request,
  acceptance criteria, and linked material. Check how they relate to the work.
- **Repository, branch, or PR.** Identify the target and check whether its
  branch is already checked out. Inspect it without switching branches.
- **Plan or document.** Read it and reconcile it with the current state.
- **No specific target.** Start from the active checkout and recent work.

## Gather Git context

In a checkout, run these independent checks in parallel.

| What to check | Command |
| --- | --- |
| Current branch | `git branch --show-current` |
| Tracking status and all working-tree changes, including untracked files | `git status` |
| Staged changes | `git diff --cached --stat` |
| Unstaged changes | `git diff --stat` |
| Recent commits | `git log --oneline -15` |

Resolve the base from the PR or the user's request where applicable.
Otherwise use the repository's actual default branch. For example,
`git symbolic-ref --short refs/remotes/origin/HEAD` can identify a local
remote default ref. If it's missing, check repository metadata.

- Branch commits since the base (`git log --oneline <base>..HEAD`).
- Files changed on the branch (`git diff --name-only <base>...HEAD`).

For a named branch other than the active branch, run
`git log --oneline -15 <ref>` and use that ref in place of `HEAD` for branch
comparisons. Keep working-tree status tied to the active checkout. If there
is no checkout, inspect the named ref through the repository integration.
Say when local changes or the base could not be verified.

## Work through the findings

1. **Analyse the Git state.** Establish which branch or revision you
   inspected, its purpose, what's committed, and what's still local.
2. **Follow references.** Look for tickets, issues, PRs, and documents in the
   request, branch name, and commit messages. Use `gh issue view`,
   `gh pr view`, or the relevant integration to fetch linked context. Label
   an association as tentative if you cannot verify it.
3. **Read significant files.** Read the applicable repository instructions,
   then use the branch diff and working-tree changes to select the few files
   that explain the work. Read their diffs or contents as needed.
4. **Apply the user's guidance.** Focus on the areas they named. Distinguish
   what you observed from what you inferred, and identify the next useful step.
5. **Clarify only if needed.** Ask when the purpose is unclear or there are
   several possible tasks and the answer changes what happens next. A clean
   default branch with no task may need a question about what to pick up.

Read the session guidance below before giving the report. If gathering
context used a substantial share of the context window, suggest compacting
before implementation and keep the task state available.

## Output format

Use this shape for the orientation report. Keep it brief, use
repository-relative paths, and omit optional sections when empty.

```markdown
## Current context

**Branch:** [active or inspected branch, PR, or revision]
**Status:** [e.g. 3 commits ahead of main, 2 files staged]

## What's being worked on

[1–3 sentences on the task and its goal.]

## Key changes

- [Relevant file or area] — [what changed and why]

## Related references

- [Verified tickets, PRs, plans, or docs]

## Current state

- [What's done, in progress, or still open]

## Suggested next steps

[The next useful action and any decision it depends on.]

## Questions

[Include only questions whose answers change the next move.]
```

## Session guidance

Apply this guidance throughout the session. Use the user's instructions and
the project's conventions to resolve local choices. If context is compacted,
carry forward the goal, current state, decisions, and applicable guidance.

### Make the smallest complete change

- State the user's goal and the smallest change that meets it. Be candid when
  an approach leaves gaps or adds complexity the job does not need.
- Default to a [disposable prototype](references/playbooks/prototype.md) on complex work,
  especially features. Run cheap experiments to settle empirical questions.
  When there are several promising directions, compare the few that could
  change the decision.
- Show the prototype and wait for the user's judgement before implementing
  a direction involving meaningful choices about user experience, UI, design
  system use, or overall app shape. Walk through multi-step flows and keep
  their unusual states visible. For a technical question with a clear pass
  criterion, proceed on the evidence when the task authorises the next step.
- Make a reversible in-scope decision when you have enough information.
  Surface assumptions that matter. Ask about decisions that need the user's
  judgement, significant scope changes, or missing authorisation. Follow the
  user's instructions for commits, pushes, PRs, and other external changes.

### Design for the whole task

- Trace the affected path. Name the data shape, invariants, and ownership
  before writing branching logic. Use a type, table, or explicit state model
  when it makes the domain easier to follow.
- Check the design against the user experience and the new requirement. When
  the requirement exposes a poor fit, consider how the system would look if
  it had supported the requirement from the start. Change the structure far
  enough to make the behaviour clear.
- Remove dead code before adding new layers. Keep state local, reduce
  indirection, and avoid wrappers that hide a single obvious step.
- Parse and validate external data at its boundary. Keep domain logic
  independent of transport and presentation where that makes it easier to
  understand and verify.
- Design retries and partial failures to converge safely. Avoid shared
  mutable state where possible. Where sharing is required, make ownership and
  ordering explicit.
- Migrate callers together and remove superseded internal paths when you
  control the callers. Honour compatibility commitments and existing data.
- Where it saves effort or makes results repeatable, use a script, test, or
  tool to do the work or prove it. Encode recurring rules in types, checks,
  configuration, or other places where the rule can be enforced.

### Work in verifiable slices

- Keep a record of the complete behaviour for complex features, including
  important alternate states. Give each state a place in the implementation
  and a way to verify it.
- Sequence work into small changes with observable results. Check each one
  before depending on it. Leave the system in a coherent state at each
  boundary.
- Reproduce failures on the affected path. Fix the first condition that
  caused the failure. If two fixes fail under the same assumption, write that
  assumption down and test it directly.
- Verify through the real interface, with the original repro or a
  representative user scenario. Write tests against observable behaviour.
  When a check is unavailable or inconclusive, say which claim it leaves open.
- For measured claims, establish the workload and baseline, find the
  limiting factor, and check that the measurement includes the work that
  matters. Report the result with its conditions and any meaningful variation.

### Write and deliver in the project's style

When communicating with a person or agent, consider what they already know,
what they need to know, what they should not know and what they will infer.
Distinguish context that helps you write from context that belongs in the
message.

Lead with the result, decision, or question that matters to the reader. Use
plain English, concrete names, and the evidence behind important claims.
Keep working notes out of product copy, code comments, and shared history.
Use [write](../write/SKILL.md) for substantial documents and
[deslop](../deslop/SKILL.md) for a plain-English pass.

When authorised to deliver, use the existing [commit](../commit/SKILL.md),
[PR](../commit-push-pr/SKILL.md), [draft PR](../commit-push-draft/SKILL.md),
or [review cycle](../review-cycle/SKILL.md) workflow. Follow the target
repo's commit style. Name the actual thing that changed and its new behaviour.
Judge review feedback by the code, scope, and evidence.

### Playbooks

Use this table to find a playbook when the work calls for one. Open the
relevant playbook before starting that work and revisit the table when the
task changes.

| Playbook | Use it when |
| --- | --- |
| [Prototype](references/playbooks/prototype.md) | A complex task or feature needs a cheap, disposable proof of what could work. |
| [Feature](references/playbooks/feature.md) | You need to carry a new behaviour and all its states through implementation. |
| [Investigation](references/playbooks/investigation.md) | The user wants an evidence-backed explanation or recommendation. |
| [Bug fix](references/playbooks/bug-fix.md) | A failure needs a reproduction, root-cause fix, and check on the original path. |
| [Refactoring](references/playbooks/refactoring.md) | You need to simplify structure while preserving the behaviour contract. |
| [Multi-phase plan](references/playbooks/multi-phase-plan.md) | Dependencies or risk call for ordered, independently verifiable changes. |
| [Performance](references/playbooks/perf-issue.md) | You need to explain and improve a measured bottleneck. |
| [Visual parity](references/playbooks/visual-parity.md) | A change must preserve agreed appearance across states and viewports. |
| [Unattended work](references/playbooks/autonomous-run.md) | The user asks you to keep going or monitor until a checkable outcome. |
