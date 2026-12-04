---
name: context
description: >
  Get up to speed on a task and set the working approach for the session.
  Inspect the repository, branch, recent commits, and any ticket, issue, PR, or
  plan the user points at. Summarise the current state and apply the session
  guidance as work continues. Use when the user invokes /context, starts a
  session, switches tasks, or asks to get oriented or catch up on a branch.
---

# Gather task context

Read [working agreements](references/working-agreements.md) now. Apply them
throughout the session, including after a change of task or a context reset.
Use the user's instructions and the project's conventions to resolve local
choices. Reopen the relevant guidance if the task changes.

Orientation is read-only. Inspect what is available without switching
branches or changing files or external state. If the user also asks you to
act, continue after orientation within that scope.

## Establish the task

Start with what the user supplied.

- **Repository, branch or PR.** Inspect the named target. If it differs from
  the active checkout or only remote information is available, say which state
  you inspected. Use the available repository integration for remote context.
- **Ticket or issue.** Read the request, acceptance criteria and linked
  material. Check how they relate to the code and branch.
- **Plan or document.** Read it and reconcile it with the current state.
- **No specific target.** Orient from the checkout, existing changes and
  recent work.

Gather independent facts together. In a checkout, check the active branch,
tracking status, staged and unstaged changes, untracked files, recent history,
and changes against the repository's actual base branch. Read applicable
repository instructions and the files needed to understand the task. Follow
relevant references from the branch, commits or user. Mark links or
associations you cannot verify.

## Set the first move

Lead with what the user is trying to accomplish and the current state that
matters. Call out relevant changes, constraints, open decisions, and the next
useful step. Separate observed facts from your interpretation. Use
repository-relative paths. Fit the summary to the task rather than filling in
a fixed report.

Ask only when the missing answer changes the next move. If you have enough
scope to act, proceed. For complex work, use the routing below when you begin
execution.

## Choose a playbook

Read the relevant playbook when you reach that kind of work. Combine them
where useful and scale the process to the task.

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
