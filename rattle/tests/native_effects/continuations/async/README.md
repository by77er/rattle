# Runtime and service controls

Run from `rattle/` on x86-64 Linux with both [pinned repositories](../LIBRARIES.md)
under the same parent. The driver reads committed snapshots with `git archive`.
Each record must be a new file. For an identical CPU selection on both runs,
pass the same available CPU number to `--cpu`.

```sh
suite=tests/native_effects/continuations/async
python3 -B "$suite/test_benchmark.py"
python3 -B "$suite/benchmark.py" /workspace --compiler build/effects --record /tmp/before.json
python3 -B "$suite/benchmark.py" /workspace --compiler "$candidate" \
    --baseline /tmp/before.json --record /tmp/after.json
```

## What runs

1. The unchanged context suite runs with one and four workers. The context
   example must print `request 41`, and all 64 middleware checks must pass.
   The lowered service workload must return zero after a busy response, an
   unauthorized request, cancellation and retry.
2. A second build prints `size_of::<F>()` and `align_of::<F>()` at
   `Runtime::run`. It measures the inline future supplied by each unchanged
   client. These sizes exclude heap objects and the scheduler's stack.
3. Separate diagnostic builds log the context example and service workload
   on one worker. Hooks record task polls, join waker registration, calls
   to the task's `wake` and `wake_by_ref`, poll results, service outcomes
   and permit and slot releases. The log uses fixed atomic storage and
   prints after shutdown. The captured inner future sizes are specific to
   this build. The driver requires its top-level sizes to match step 2.

The context example uses two workers in steps 1 and 2. Step 3 uses one so
the parent must park before its child can finish. Each diagnostic runs 31
times by default. The driver rejects a changed event sequence on any run.
A wake callback need not schedule another poll. In the service workload,
the losing worker wakes the task before its cancellation, and the retry
wakes the same task again while it is still running.

## Heap traffic

The diagnostic builds use the [calibrated global allocator](../../../../../docs/effect-design/evidence/composable/allocator.rt).
The `total` bucket covers runtime construction through shutdown. The
`poll` bucket counts the subset made on the worker thread between task
poll entry and its Pending or Ready result. The allocator records calls,
including zeroed allocations and reallocations. Deallocation can occur
outside the poll that requested the memory.

The JSON retains a histogram of joint counts. Thread scheduling can change
the total, so comparisons flag higher medians for total and in-poll
allocation requests and a higher maximum for any in-poll request kind.
These are regression checks on this sample. Neither a stable median nor
a finite set of traces proves a bound for arbitrary schedules.

All builds use `--unproved --baseline` to isolate the native behavior.
The [MIR and typed frame comparison](../library_frames.py) and the proof
checks are separate. The executable hashes and lengths are recorded for
inspection. They are independent of the pass criteria.

## Baseline

The [baseline record](baseline.json) uses the same development compiler
as the C4 MIR control. All four unchanged clients passed. Each diagnostic
ran 31 times on CPU 4. The context suite submitted futures of 472, 64,
208, 152 and 32 bytes, respectively, for nested scopes, an outliving
child's parent, scoped cancellation, interleaving and the final context
read. The two worker configurations agreed.

| Diagnostic | Root bytes | Polls | Pending | Ready | Wake callbacks | Allocations in polls | Total allocations, median (range) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Context example | 136 | 4 | 2 | 2 | 2 | 4 | 21 (20–22) |
| Service workload | 416 | 2 | 1 | 1 | 2 | 4 | 22 (21–23) |

The service trace contains four submissions and two worker starts. The
first worker returns its permit and slot before the retry. The second
returns both before the successful reply. The third slot release comes
from checking that the caller can take the slot again.

The [C4 candidate](candidate.json) passed the same checks on CPU 4.
The compiler binaries differ. The four ordinary executables and the two
diagnostic executables were byte-identical in each pair. The layout-only
builds agreed on all measured sizes and alignments. All 31 diagnostic runs
agreed on each trace, and the allocation medians were unchanged.
