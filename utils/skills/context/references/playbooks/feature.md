# Feature development

1. **Trace the affected path.** Start at the normal entry point and follow the
   data through the system. Read the existing contracts, callers, and design
   conventions. State what changes for the user and how you can observe success.
2. **Map the complete experience.** Record the main flow, alternate paths,
   loading and empty states, errors, recovery actions, and interstitials that
   matter. For backend changes, include relevant failures, retries, and partial
   completion. Give each state an expected result.
3. **Prototype complex features by default.** Use the [prototype playbook](prototype.md)
   to test the important decisions away from production.
   Sketch or reference states that need less detail. Show the prototype and wait
   for the user's judgement before implementing meaningful choices about UX, UI,
   design-system use, or the overall shape of the app. Proceed on evidence when
   a clear technical criterion settles the choice. Discard the prototype code.
   Keep the decisions, evidence, state map, and checks.
4. **Choose the data shape.** Define the states, transitions, and boundaries
   before writing logic. Reuse existing contracts where they fit. Use a typed
   model, state machine, or table when it makes repeated assumptions explicit.
   Identify prerequisites and shared state that constrain the order of work.
5. **Build and verify named slices.** Give each slice an observable result
   through the normal entry point. Assign each state in the map to a slice and
   keep the map current. Verify each slice before taking the next. Exercise
   every mapped state on the finished feature, including failures and recovery.
   Verify affected callers when shared code changes. Report any check you could
   only run in part.
6. **Close with the result.** State what changed, the design decision when it
   matters, what you verified, and any remaining gaps. For authorised delivery,
   use the [commit skill](../../../commit/SKILL.md) or the
   [pull request skill](../../../commit-push-pr/SKILL.md). Follow the project's
   established message style.
