# Admissions through a shared handler

A server limits open connections with an async kit semaphore. Each admission
also takes a service slot, computes a deadline using async core, and wraps a
ready future with the runtime's detached context. The future is dropped here.
There is no scheduler or network traffic in this workload. Each executable
admits 128 requests in sequence with a single permit and a single slot. It
exits unsuccessfully on any rejection or a missing permit at the end.

`common.rt` holds the shared state and adapter. In `explicit.rt`, both
`serve` and `accept` take `gate: &G` with a `G: Gate` bound. In `scoped.rt`,
`accept` requests the operation directly and `serve` calls `accept` with
just the tick. A single installation in `main` supplies the shared borrow.
The elaborator generates the bounds and references. The three existing
`#[unconfined]` annotations remain in both clients. In each client we also
try to move one acquired permit twice and require a move error.

The four library crates remain unchanged. This isolates the cost of
introducing an effect in the consumer. It does not measure rewriting the
scheduler, authorization middleware or library interfaces. Explicit parameters
are still useful when the callee needs a particular resource by identity or
when passing a value one step already expresses the intended API.

## Reproduce

Run on x86-64 Linux with Python 3.10+, Git, tar and strace. The directory
argument must contain Git repositories named `rattle-service` and
`rattle-async` with the revisions pinned in `measure.py`. Local edits are
ignored. Use a native effects build in `rattle/build/effects`, checked logic
and the standard library interfaces and contracts in `rattle/bazel-bin`.
From this repository's root run

```sh
python3 -B docs/effect-design/evidence/composable/measure.py /workspace \
  --output /tmp/admissions.json --timing
```

The driver starts in a fresh temporary directory and checks each package in
dependency order. It records elapsed seconds for each phase, including
process startup. Library proofs use sliced theorems and a separate typing
check. Each client uses all four freshly checked interfaces and contracts.
Source, proof and specification lines include comments and blanks. Attribute
and clause counts are lexical estimates after removing line comments.
`complete` becomes true after all requested checks pass.

With `--timing`, the driver separately invokes the baseline code generator
with `--unproved` on the same sources. These samples have no executable
verdict. This avoids mixing compiler timing with proof timing. The measured
build includes the standard library. The driver traces one execution for
OS mapping and heap extension requests, warms each binary three times, then
times twenty process launches per binary, alternating which goes first.
Throughput is 128 divided by median process time, including startup and exit.
User-space allocator calls within a mapping are invisible to strace.

## Observed run

The checked-in `baseline.json` combines measurements from separate passes
over the same pinned snapshots. All four packages passed all four steps.
Both consumer theorems and typing checks passed without handwritten AnTT
beyond the default tactic import.

| Metric | Explicit | Scoped |
| --- | ---: | ---: |
| Authored lines including shared adapter | 50 | 52 |
| Handwritten gate bounds | 2 | 0 |
| Gate parameters on helpers | 2 | 0 |
| Handler installations | 0 | 1 |
| Unconfined attributes | 3 | 3 |
| Baseline ELF bytes | 396,264 | 396,264 |
| OS mapping requests per process | 2 | 2 |
| Median process time, µs | 1,097.5 | 1,095.5 |

The files differ in their hashes. The two mappings requested 2,104 and
2,097,136 bytes in both cases. Other builds shared the machine and the
timings show substantial variance. The samples do not establish a speed
difference. At two call levels the scope costs two additional lines overall
while removing both forwarded arguments and their generic bounds.
