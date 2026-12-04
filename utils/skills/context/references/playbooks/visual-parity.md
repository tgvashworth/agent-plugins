# Visual parity

Use this playbook to preserve the rendered UI during a migration or refactor.

1. Before editing, capture a baseline across relevant UI states and viewport
   sizes in the target browser. Control test data, fonts, settings and
   animations. When matching another implementation, capture it as the reference.
2. Set the comparison rule before editing. Require zero differences for
   pixel-exact work and record any agreed tolerances. Keep the baseline and
   comparison harness fixed. Verify suspected faults separately and agree
   corrections with the user before changing either.
3. Compare each component using an image diff under the baseline conditions.
   Investigate differences against the agreed rule.
4. When an intentional change raises a meaningful UX choice, show a
   [prototype](prototype.md) and wait for the user's judgement before
   implementing that direction.

Report the states and viewports checked, the diff results, the baseline and
harness locations, and any gaps in coverage.
