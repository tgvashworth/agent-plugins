# Refactoring

Change the structure while preserving observable behaviour. If the work needs new behaviour or a fix, track it separately and use [Feature development](feature.md) or [Bug fixing](bug-fix.md).

1. Record the contract before editing. Trace the affected entry points and identify what callers rely on, including error responses, side effects and behaviour for existing data. Run an existing behaviour check, or capture a baseline with a focused test, snapshot or replay. Use the same fixtures and conditions before and after the change.
2. Name the target structure. Describe the data shape, who owns it and how callers reach it. Choose the smallest design that makes the state or control flow easier to understand. For example, group related flags into explicit states if their combinations obscure which transitions are valid.
3. Remove dead code, orphan references and wrappers that add no useful boundary before introducing the new shape. Keep validation that protects an external boundary. Leave clear, local code in place. Drop changes that increase the rewrite without making the affected paths easier to follow.
4. Make one small, verifiable change at a time. For an internal API, migrate every caller you control before removing the old entry point. Check usages that a rename can miss, including strings, configuration, documentation and integrations. For external callers or live data, preserve compatibility until the migration is verified and removal is authorised.
5. Run the baseline check again after each meaningful change. Verify the finished result through the normal entry points, including failure paths and representative existing data where relevant. For larger moves, compare before-and-after outputs and side effects or replay a recorded workload. Builds and static checks can catch wiring errors. Use runtime evidence to establish equivalence.
6. Read the diff from the next maintainer's perspective. Point to the branch, dependency or indirection they now have less of. If you cannot name a concrete improvement, narrow the change or remove it.

Report the structure that changed, the behaviour checked and any gaps in the evidence. Use repository-relative paths. When asked to commit, follow the [commit skill](../../../commit/SKILL.md) and name the actual component or symbol that changed.
