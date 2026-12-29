# How much work does a local reply remove?

The same program requests the predecessor of each integer down to one.
It runs under 1, 4 or 16 lexical handlers. The handler nearest the request
can reply immediately, refuse the **last** request, or forward every request
to the outermost handler. At depth 1 forwarding has zero hops. Both builds
check the returned value on the normal path. A refusal discards the remaining
computation, including its accumulated result.

The external case adds one real wait **before** each forwarded burst. An
ordinary future stores a cloned waker and returns Pending. After the driver
observes Pending a second thread takes that waker and wakes the task. The
driver checks the signal before polling again. Both variants run the same
async wrapper and barriers. Only the synchronous computation after the wake
changes. This measures coexistence with async code. The local handler itself
cannot suspend waiting for a peer.

## Protocol work

[Raw observations](results/counts.json) cover every path at each depth and
burst length (1, 10 and 1,000). The two instrumented builds produced the same
ordered application events in all 36 bursts. The checker compares each log
with the expected sequence. Digits 0 through 7 denote publication at the
request site, reply decision, refusal decision, forwarding decision,
resumption, outer poll, peer future poll and external wake.

For one burst of 1,000 requests at depth 16, the channel path recorded

| Path | Cell.set | Cell.replace | Protocol polls | Internal wakes | External wakes | Allocations |
|---|---:|---:|---:|---:|---:|---:|
| Reply | 19,031 | 18,000 | 19,017 | 1,000 | 0 | 0 |
| Final refusal | 19,015 | 17,984 | 18,999 | 999 | 0 | 0 |
| Forward | 34,031 | 33,000 | 19,017 | 1,000 | 0 | 0 |
| External | 34,031 | 33,000 | 19,017 | 1,000 | 1 | 3 |

The local path had zeroes in the first four columns throughout the sweep.
Both builds retained the last two columns. The channel build created one
channel per handler. A local build created none. The external path retained
two outer polls and two peer future polls in each build.

The counters measure source calls. Protocol polls count entries to Wait,
Scope and Relay polling and the top-level polls from the synchronous runner.
An internal wake calls a no-op waker. A Cell replacement counts once. These
counts cannot establish hardware traffic or scheduler round trips. The
application log records event order without payloads. The allocator arrays
cover setup, the measured region, teardown and calibration. Each array lists
allocation, zeroed allocation, reallocation and deallocation calls in order.
The external region includes thread setup and teardown.

## Reproduce

Run from `rattle/` with a working `build/effects` and its standard library
artifacts under `bazel-bin/library`. Both strategies use the same development
compiler and `build --unproved --baseline`. This experiment checks execution
and protocol costs. It does not verify a compiler or an application proof.

```sh
s=tests/native_effects/continuations/local/sweep
d=$(mktemp -d)
python3 -B "$s/build.py" "$d"
python3 -B "$s/counts.py" "$d" "$d/counts.json"
python3 -B "$s/timing.py" "$d" "$d/raw" --cpu 4
python3 -B "$s/report.py" "$d"
```

Choose an available CPU. Use a fresh directory for new builds.
`build.py` generates each layer once and runs `suspend.py` with its default
backend and with `--backend local`. The separate `.counts` executables add a
fixed event buffer, runtime probes and the calibrated allocator. The timing
executables omit these probes.

## Timing

The [paired trials](results/raw) ran on CPU 4 of a shared Xeon Platinum
8573C host under Linux 6.18.64. Each process ran an identical mixture for
both builds. A group runs 1,000 singletons, 100 ten-request bursts and
one 1,000-request burst, in three blocks. Each burst length contributes
a third of all requests. The refusal row therefore includes 1,101 refusals
per 3,000 requests. The external row includes 1,101 wakes per 3,000 requests.
Protocol logs distinguish burst lengths. The timings only compare the mix.

Each row pools three runs of ten pairs. Each run starts with a warmup pair,
then alternates execution order. If any sample takes less than 50 ms the
entire trial repeats at twice the size. Raw files retain all attempts,
numbered from zero. The table uses the first trial that meets the duration
rule. Requests are per process. Times are median elapsed nanoseconds per
request including process startup, and the ratio is the median of paired
local/channel times. The upper bound of the two-sided median interval must
be at most 0.90 for the synchronous paths or 1.05 for the external path.

These are end-to-end costs under a development compiler. Both variants share
one CPU even when the external path starts a thread. The interval assumes
independent pairs with a stable distribution. Concurrent jobs and scheduling
noise can violate that assumption, especially for the external case. The raw
results include per-run medians. Use `python3 -B "$s/report.py"` without a
directory to check the saved observations and recompute the table.
`python3 -B "$s/test_sweep.py"` exercises the checker against altered data.

| Path | Depth | Requests | Channel ns | Local ns | Paired ratio | 95% interval | Gate |
|---|---:|---:|---:|---:|---:|---:|---|
| reply | 1 | 1,200,000 | 1,163.8 | 136.4 | 0.109 | 0.097–0.139 | pass |
| reply | 4 | 360,000 | 2,607.4 | 336.8 | 0.138 | 0.126–0.147 | pass |
| reply | 16 | 45,000 | 18,149.4 | 2,867.5 | 0.151 | 0.140–0.159 | pass |
| refusal | 1 | 660,000 | 1,417.4 | 145.0 | 0.111 | 0.098–0.118 | pass |
| refusal | 4 | 225,000 | 2,755.0 | 487.5 | 0.177 | 0.151–0.202 | pass |
| refusal | 16 | 60,000 | 9,857.1 | 1,883.1 | 0.179 | 0.164–0.211 | pass |
| forward | 1 | 1,200,000 | 1,027.5 | 117.2 | 0.107 | 0.092–0.117 | pass |
| forward | 4 | 240,000 | 7,291.6 | 1,318.6 | 0.188 | 0.175–0.257 | pass |
| forward | 16 | 24,000 | 32,900.4 | 7,267.9 | 0.224 | 0.211–0.232 | pass |
| external | 1 | 30,000 | 9,479.5 | 8,109.3 | 0.736 | 0.712–0.785 | pass |
| external | 4 | 24,000 | 12,556.2 | 7,315.5 | 0.591 | 0.571–0.625 | pass |
| external | 16 | 12,000 | 31,888.5 | 12,653.8 | 0.379 | 0.342–0.404 | pass |

All twelve mixtures met their respective thresholds. The immediate reply
took 11–15% of the channel time. The external rows also benefited from a
cheaper synchronous burst after the wake. Nothing here shows a reduction
in the cost of delivering the wake itself. Four initial trials (reply
and forward at depths 1 and 4) required doubling the batch size. The
depth-4 forwarding pair in particular ran under variable load. Compare
paired results within each row. Absolute times across rows mix dispatch
costs with changes in machine load.
