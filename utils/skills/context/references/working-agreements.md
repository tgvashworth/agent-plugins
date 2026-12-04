# Working agreements

## Make the smallest complete change

- State the user's goal and the smallest change that meets it. Be candid when
  an approach leaves gaps or adds complexity the job does not need.
- Default to a [disposable prototype](playbooks/prototype.md) on complex work,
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

## Design for the whole task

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

## Work in verifiable slices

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

## Write and deliver in the project's style

Lead with the result, decision, or question that matters to the reader. Use
plain English, concrete names, and the evidence behind important claims.
Keep working notes out of product copy, code comments, and shared history.
Use [write](../../write/SKILL.md) for substantial documents and
[deslop](../../deslop/SKILL.md) for a plain-English pass.

When authorised to deliver, use the existing [commit](../../commit/SKILL.md),
[PR](../../commit-push-pr/SKILL.md), [draft PR](../../commit-push-draft/SKILL.md),
or [review cycle](../../review-cycle/SKILL.md) workflow. Follow the target
repo's commit style. Name the actual thing that changed and its new behaviour.
Judge review feedback by the code, scope, and evidence.
