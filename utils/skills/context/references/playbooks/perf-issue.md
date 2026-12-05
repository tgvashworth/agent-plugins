# Performance issue

Use a repeatable benchmark to find the bottleneck and measure the fix.

1. **Establish the baseline.** Reproduce the slowdown through the affected workflow with realistic inputs and load. State the metric and target. Record the workload, environment and settings. Repeat runs to gauge variation.
2. **Find what limits performance.** Trace the code and use a profile, trace or counters to test the suspected bottleneck. Confirm the benchmark exercises the intended work and produces valid results.
3. **Try the cheapest change first.** Remove unused work, avoid repeats, do less, defer work, move it off the critical path, parallelise independent work, or reduce its cost. Use a [prototype](prototype.md) when an experiment can distinguish competing approaches. Verify each change and stop when the target is met.
4. **Repeat the benchmark.** Match the baseline workload and conditions. Check behaviour still meets its contract. Compare the measured change with the variation across runs and flag inconclusive results.
5. **Report what you measured.** Give the baseline, the new result, the difference and any caveats that affect interpretation. Link the evidence and include what someone needs to rerun the benchmark.
