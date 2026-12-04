# Autonomous run

Use this when the user wants you to keep working or monitoring until a result
is reached. For pull request feedback and CI, use the
[review-cycle skill](../../../review-cycle/SKILL.md).

1. **Define the exit condition.** Name what must be true and how to check it.
   For example, replay the original reproduction and confirm the expected
   result, or verify that required checks pass on the current commit. Honour
   any deadline or limit the user sets.
2. **Set the cadence.** Check again when a useful event arrives or enough time
   has passed for the result to change. Use bounded waits and keep the user
   informed at useful checkpoints.
3. **Make and verify one change at a time.** Use the evidence to choose the
   smallest useful step. Check its effect and discard unsuccessful edits you
   made. Diagnose recoverable failures and continue. When progress stalls,
   test a different explanation with a specific check or time limit. Keep
   fixes tied to the exit condition.
4. **Record decisions.** Keep a short trail of consequential changes, why you
   made them, what the check showed, and what remains.
5. **Respect the scope.** Carry the current permissions forward and ask only
   for missing authorisation. When a material product choice remains, bring
   the evidence to the user for a decision. Continue independent authorised
   work while waiting.
6. **Finish or report the blocker.** Recheck the original exit condition before
   declaring success. If blocked, report the latest evidence, what remains,
   and the specific permission, decision, or dependency needed to continue.
