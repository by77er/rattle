# Pinned library comparison at f730c3ca8

The [27-suite receipt](../run-f730c3ca8.json) records the compiler,
extractor and comparator hashes. Each JSON file here is the complete report
from the command of the same name in that receipt. The
[kernel checks](../kernels-f730c3ca8.txt) used the same source revision.
These runs used existing build inputs.

| Report | Question |
|---|---|
| [Admissions](admissions.json) | What changes when a consumer installs a gate once? |
| [Rewrites](rewrites.json) | Do the original and modified libraries pass with the same callers? |
| [Economy](economy.json) | Which written constraints disappear under inference? |
| [Permissions](permissions.json) | Can callers still restrict operations through callbacks? |
| [Steady state](steady.json) | How do the two implementations compare after startup? |

The shared admission client replaced two bounds and two parameters with
one installation. It grew from 50 to 52 authored lines. Both versions
rejected reuse of a permit. The timing builds both occupied 396,264
bytes and had different hashes. Across 20 paired samples the median
rates were 2.06 million and 2.08 million admissions per second for
explicit and scoped versions. The respective median p95 latencies were
635 ns and 657.5 ns. These timings come from separate builds without
proofs and do not establish a performance advantage.
