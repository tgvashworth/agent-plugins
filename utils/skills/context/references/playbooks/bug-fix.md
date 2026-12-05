# Bug fix

Use this when observed behaviour differs from what the task or existing
contract requires. Record the expected behaviour and the observed failure.

1. **Reproduce the failure.** Use the affected interface and match the reported
   version, inputs, and relevant state. Narrow the sequence, vary conditions,
   or add temporary instrumentation if it is intermittent. Ask for a missing
   detail only when available tools cannot establish it. Explain what you tried.
2. **Find the cause.** Trace the failing path and check the change history when
   it can narrow the search. For a regression, compare a known good version
   with the failing version under the same conditions. List plausible
   explanations and run the check most likely to distinguish them. Inspect live
   state or add targeted logging when the path is unclear. If two fixes fail
   against the same assumption, test it directly before trying another.
   Confirm the mechanism with evidence from the failing run.
3. **Fix the cause.** Make the smallest change that restores the expected
   behaviour and preserves other callers' contracts. Remove changes based on
   disproved hypotheses and any temporary probes. When a focused regression
   test adds useful coverage at low cost, run it against the original behaviour
   before applying the fix.
4. **Verify the original scenario.** Repeat the same steps on the affected
   interface, check the expected result, and run relevant regression checks.
   If the fix changes a shared boundary, exercise other callers that depend on
   the affected behaviour. Label any proxy check or unverified condition and
   explain what prevented direct verification.

Report what failed, why, what changed, and the before-and-after evidence.
Include the command or exact output when it helps someone repeat the check.
When the task authorises committing, follow the [commit skill](../../../commit/SKILL.md).
