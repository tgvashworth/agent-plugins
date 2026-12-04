# Multi-phase plan

Use a written plan when dependencies, risk or sequencing need to stay visible across several changes. For a small change with an obvious approach, a short explanation is enough.

1. **Define the outcome.** State what will change, the scope and how you will know the work is complete. Link the relevant issue, design or existing behaviour.
2. **Settle open questions.** Use a [prototype](prototype.md) when an experiment can resolve a choice. Follow its user review step for consequential product or design decisions before implementing that direction.
3. **Order the work.** Give each independently checkable change a name, prerequisites, affected areas, an observable result and an exit criterion. Show which changes can proceed independently. Use separate pull requests when they help review or delivery.
4. **Choose verification for each change.** Exercise the real entry point for behaviour changes and name the scenario and expected result. Add regression checks where they help. For a performance requirement, state the workload, baseline and acceptable threshold.
5. **Hand off or continue.** When the requested deliverable is the plan, share it with its dependencies, review points and open questions. When implementation is requested, check each change before starting work that depends on it. Update the plan as evidence changes it.
