# C0. Matched settlement controls

Each attempt records a pending payment. Both implementations give the caller
one opportunity to cancel before a provider returns a result. The
[channel backend](../settlement/effects/interrupt.rt) handles a request.
The [ordinary future](../settlement/matched/run.rt) returns `Pending` and
the caller either polls again or drops it. This comparison isolates the
choice of mechanism more closely than the [earlier future](../settlement/async_control/checkout.rt),
which suspended only when the caller had already selected cancellation.

## Observations

The table reports median nanoseconds per case. Ratios are medians of the
paired channel time divided by the future time.

| Workload | Future | Channel | Ratio | 95% interval |
|---|---:|---:|---:|---:|
| [Cancellation](results/a223f9ddd/samples-4.json) | 30.29 | 49.54 | 1.63× | 1.58–1.68 |
| [Refunds](results/a223f9ddd/samples-5.json) | 32.81 | 52.91 | 1.61× | 1.58–1.65 |

Each row covers three runs of ten alternating pairs on one CPU. Every process
checked nine cases 1,048,576 times, including the warmups that were excluded
from timing. No sample fell below 50 ms. The intervals use order statistics
and assume independent pairs from a stable distribution. The ordinary driver
can use the three-attempt limit to unroll its polls. The channel driver is
generic. The ratio includes both that difference and the request protocol.
These results give a baseline for a future backend. They establish no gain
from a backend that has yet to be implemented.

## After the terminal guard

A [separate rerun at d37a27ad7](results/d37a27ad7/README.md) measured the
cost of making repeat polls of completed handlers inert. The child
remained 152 bytes and the enclosing scope grew from 168 to 176 bytes.
Against the original channel binaries, the median paired cost rose 1.2%
for cancellation and 6.3% for refunds. Both intervals crossed the 5%
regression threshold, leaving that gate unresolved.

## What was checked

[Inputs](results/a223f9ddd/reference.json) were frozen before the builds and
rechecked afterward at `a223f9ddd`. Both versions passed the application and
linked native checks in both workloads, with and without instrumentation.
The [build record](results/a223f9ddd/builds.json) identifies the eight
executables and their generated answers. The development compiler and
dependencies were prebuilt. Full release checks belong to C8.

The [instrumented clients](control.py) check the ordered checkpoint decisions
against the fixture oracle. Digits 1–3 mean continue at that attempt and
5–7 mean stop at attempts 1–3. In fixture order the expected traces are
`0, 1, 12, 12, 123, 123, 5, 16, 127`, with zero for no request. The
driver also checks authorization, hold release, attempts, review, payment
and, in stage 5, refund results. The traces cover checkpoint decisions.
They do not record every internal poll, wakeup, field write or drop. The
timed clients omit the recorder and keep the result checks.

## Reproduction

Use the pinned revision and prepared [settlement inputs](../settlement/COMPARISON.md).
From `rattle/`, with both [library repositories](LIBRARIES.md) alongside
the fork and `ANTT_CORE` set if outside the default tool directory, run

```sh
dir=tests/native_effects/continuations
out=$(mktemp -d)/control
python3 -B "$dir/control.py" prepare "$out" --libraries ../..
python3 -B "$dir/control.py" measure "$out"
```

From a checkout containing the evidence, run the following to recompute
the sampled statistics and check the generated sources and hash links.

```sh
dir=tests/native_effects/continuations
python3 -B "$dir/audit.py" "$dir/results/a223f9ddd"
python3 -B -m unittest discover -s "$dir"
```

Keep this reference selectable by using the pinned source revision and
`--suspend` with the channel client. A later implementation must also
retain the channel path as a comparison mode.
