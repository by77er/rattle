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
