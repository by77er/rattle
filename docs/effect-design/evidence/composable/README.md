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

## Source and build inputs

The [run manifest](run-55d488331.json) pins the two commands and their
reports to a clean detached checkout. It lists the sparse checkout paths,
the compiler and logic manifest hashes, and the digest of each output.
The checkout used these Git revisions.

| Repository | Revision |
| --- | --- |
| Rattle | `55d4883318e89ea546a2c2c523c212a301c8cfe4` |
| rattle-service | `789d9fb93e6ef798697026e61920ef11f444fd8e` |
| rattle-async | `9760a3cc0c571c3e7591f9cf216fabe855634e33` |

To repeat the pair from this checkout with the same prepared build inputs,
start at the repository root. Replace `/workspace` with the directory
containing the two library clones. Results stay outside the worktree.

```bash
set -euo pipefail
repo=$(git rev-parse --show-toplevel)
out=$(mktemp -d)
suite=docs/effect-design/evidence/composable
manifest="$repo/$suite/run-55d488331.json"
git worktree add --detach --no-checkout "$out/repo" 55d488331
(
    cd "$out/repo"
    python3 -c 'import json,sys; print(*json.load(open(sys.argv[1]))["sparse_checkout_patterns"], sep="\n")' "$manifest" |
        git sparse-checkout set --no-cone --stdin
    git checkout --detach 55d488331
    for input in build bazel-bin bazel-rattle; do
        ln -s "$repo/rattle/$input" "rattle/$input"
    done
    test -z "$(git status --porcelain)"
    sha256sum rattle/build/effects rattle/bazel-bin/bazel/{logic,linux_logic}.hashes >"$out/checksums"
    python3 -B "$suite/measure.py" /workspace --output "$out/measure.json" --timing
    test -z "$(git status --porcelain)"
    python3 -B "$suite/rewrites.py" /workspace --output "$out/rewrites.json"
    test -z "$(git status --porcelain)"
    sha256sum -c "$out/checksums"
)
git worktree remove "$out/repo"
echo "$out"
```

The compiler, checked logic and standard library inputs were reused from
a prepared build. These commands check the library sources, consumers and
the two rewritten executables in this report. They leave the compiler
bootstrap and independent kernel checks outside the measurement.
Timing fields vary by run, so the report digests identify the recorded
files only.

## Observed run

The checked-in `baseline.json` comes from a single end-to-end invocation
of `measure.py --timing` at `55d488331`. All four packages passed all four steps.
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
| Median process time, µs | 736 | 768 |

The files differ in their hashes. The two mappings requested 2,104 and
2,097,136 bytes in both cases. Other builds shared the machine and the
timings show substantial variance. The samples do not establish a speed
difference. At two call levels the scope costs two additional lines overall
while removing both forwarded arguments and their generic bounds.

## Counting allocator calls

The timing command also builds two separate instrumented binaries. To
repeat only the counts against the published sources, run

```sh
python3 -B docs/effect-design/evidence/composable/allocator.py /workspace
```

The probe first checks the hash of each input to the code generator.
It renames the entry point and installs a program-wide allocator that
forwards to Rattle's `Heap`. Each call makes one relaxed atomic load and
one atomic increment before forwarding. Phase changes delimit the server
setup, all 128 admissions including handler installation, and the final
permit check and server teardown. Startup calls count toward setup.
After teardown the probe exercises all four entry points through `Global`
and snapshots every counter before formatting output.

| Global allocator calls per process | Explicit | Scoped |
| --- | ---: | ---: |
| Setup allocations | 1 | 1 |
| All calls during 128 admissions | 0 | 0 |
| Final deallocations | 1 | 1 |

All three runs per variant agreed. The separate calibration saw one regular
allocation, one zeroed allocation, one reallocation and two deallocations
each time. The driver rejects a failed calibration or inconsistent results.
The full counters are in `baseline.json`.

The wrapper changes code generation and adds atomic operations. Its binaries
use the unproved baseline build path and contribute no timing or executable
size samples. The counts describe requests at the global allocator boundary
for this single-threaded workload. They exclude the allocator's internal
bookkeeping, direct page mappings and any work after the snapshot.

## Changing library implementations

`rewrites.py` starts with the same revisions and changes four library
modules in a temporary source tree. It compares each with the upstream
implementation, using the same caller source, contracts, tactics and
compiler. The previous admissions experiment above keeps both dependencies
unchanged. The two experiments answer different questions.

```sh
python3 -B docs/effect-design/evidence/composable/rewrites.py /workspace \
  --output /tmp/libraries.json
```

This command also needs the standard library theorems and checked Linux
logic in `bazel-bin`. It checks each library's interface, contracts, theorem
and typing in dependency order, then checks two callers. It compares the
public and code generation interfaces byte for byte. A changed interface,
unexpectedly accepted mutation, extra axiom file, nonzero exit or missing
test output stops the run.

| Module | Existing code | Private interpretation |
| --- | --- | --- |
| Service `slots.rt` | Decide capacity inside the locked count | `Admission.room` must accept exactly when used slots are below the limit. The original code still lends and settles shares. |
| Async core `budget.rt` | Charge the task directly | `Quota.charge` must prove the original `Asked` relation. A refusal must reset the budget to 128. |
| Runtime `turns.rt` | Poll the thread-local cell and wake on refusal | `PollQuota.request` supplies a decision. A refusal transfers a linear value to the scheduling helper, which must consume it before returning pending. |
| Kit `wakes.rt` | Call wakers in both single and batch paths | Both paths perform `Wake.notify` with an owned waker after the lock is released. |

The client in `clients/service.rt` tests saturation, release, retry and
zero capacity. The async client checks all 128 permitted turns, one refusal
and the following admission. A failed semaphore acquisition loses a race to
a ready future. The caller then releases the permit and checks that the
pool recovered it. A task on a worker thread yields, sleeps and reads its
context. The driver checks both consumers against both sets of dependencies.
On the rewritten side it additionally links the checked theorems into
Linux executables and runs them. Reusing either resource is a move error.
Dropping the runtime's refusal without waking and consuming a waker twice
are also rejected in the rewritten libraries.

The separate `tests/layers` and `tests/context` programs are the pinned
upstream test drivers. Their upstream build rules set `proved = False`.
We keep those executions separate in `upstream_smoke`, using baseline
codegen and a timeout. Layers covers authorization, timeouts, retries after
a slot is released, cancellation and middleware stacks. Context covers
migration, inherited task state, nested scopes, cancellation and worker
reuse. Neither driver's test assertions are universal proof obligations.

### Reading the comparison

The edited modules grow from 289 to 391 authored lines in total. Five
requests use five installation sites, with five handler arguments generated
by the scoped front end. The public API stays fixed. No changes are made
to the external AnTT specifications or proof files. The capacity and
poll-budget helpers repeat their operation contracts to preserve the
existing postconditions.

| Edited module | Upstream lines | Scoped lines |
| --- | ---: | ---: |
| Service slots | 131 | 164 |
| Poll budget | 36 | 63 |
| Runtime turns | 101 | 119 |
| Kit wakeups | 21 | 45 |

The kit is the clearest reuse case. One notification handler implements
both wake paths. For a single private predicate the original direct code
is shorter. The public `Check<Request>` and `Service<Request>` traits
still express request-specific laws and associated responses. Preserving
those contracts made it useful to put the handler at the slot decision,
leaving the rest of the authorization stack unchanged.

These edits install local policies on each call. No handler is carried
across a scheduler suspension here. Explicit context propagation in the
runtime stays intact. The upstream context test exercises that mechanism.
The wake tests check ownership and observed progress on the chosen runs.
They cannot establish arbitrary scheduler liveness.

### Observed library run

`rewrites.json` comes from a single invocation of `rewrites.py` on the same
clean checkout as the admissions benchmark. It rebuilt the unchanged
libraries from their pinned sources before repeating the four phases with
the source rewrites. The admissions command took 255 seconds and the
library comparison took 521 seconds. Library theorems use slicing. Application
theorems and verdicts use ordinary whole-program entry points. Both
callers passed theorem and typing checks on each set of libraries.
The rewritten service and async executables exited successfully, with
84,328 and 315,960 bytes respectively. No extra axiom file was emitted.
All four public interfaces and all four code generation interfaces were
byte-identical across the changes.

| Upstream smoke executable | Original bytes | Rewritten bytes | Successful checks or groups on each |
| --- | ---: | ---: | ---: |
| Layers | 567,552 | 571,904 | 64 |
| Task context | 990,840 | 991,472 | 2 |

The context driver reports one group per worker count, one and four.
Other builds ran during the measurements. The recorded phase times are
useful for planning a rerun, with no speedup claim.
