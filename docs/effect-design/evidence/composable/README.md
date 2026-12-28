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

## Admission throughput and latency after warmup

The process timing above includes launch and shutdown. To time admissions
on a reusable server, run the following from the repository root with the
same compiler and libraries as the baseline.

```sh
python3 -B docs/effect-design/evidence/composable/steady.py /workspace \
  --output /tmp/steady.json
```

The driver checks the compiler digest, library revisions and both client
source hashes against `baseline.json`. It then replaces the entry point in
each temporary copy with the same timing harness. The harness reuses each
client's entire 128-tick admission loop. Every call must succeed and the
connection permit must be available at the end. These instrumented builds
use baseline code generation without a proof verdict. They include no
allocator probe.

Each process creates one server, warms it with 8,192 admissions and times
1,024 batches of 128 more. Bulk timing includes one scope installation per
batch on the scoped side. A separate pass brackets 512 individual calls
to `serve` with `Instant`. These intervals include the success check and
clock overhead. They exclude scope installation. The harness also measures
512 empty clock intervals. No overhead estimate is subtracted. All output
is formatted after measurement.

The [recorded run](steady.json) alternated which binary ran first in each
of 20 pairs on logical CPU 4 of a Xeon Platinum 8573C. Use `--cpu` to
choose another allowed CPU. By default the highest allowed CPU is used.
Each row reports the median across the 20 processes. Each process computes
its own latency percentiles by nearest rank.

| Steady-state measurement | Explicit | Scoped |
| --- | ---: | ---: |
| Admissions per second | 1,426,661 | 1,416,875 |
| Individual call p50, ns | 813.5 | 794.5 |
| Individual call p95, ns | 920 | 889.5 |
| Individual call p99, ns | 1,010.5 | 1,016.5 |
| Empty interval p50, ns | 108 | 106 |

The explicit version had higher throughput in nine pairs and the scoped
version in eleven. Rates ranged from 0.75 to 2.33 million admissions per
second for the explicit client and 1.16 to 2.36 million for the scoped
client. CPU affinity does not reserve a core. Other workloads were active,
and these samples support no speed ranking. This loop measures uncontended
successful admission. It constructs a detached task and drops it. It never
schedules that task or measures queueing, retries or network response time.

### Reading the costs together

The shared server and admission logic occupies 23 lines of `common.rt`,
including imports and blanks. Each variant adds the gate declaration and
implementation, two forwarding functions and an entry point. One blank
line joins the files. The scoped version trades two handwritten bounds
and two parameters for one binding. Lowering restores both bounds and
parameters. The three unconfined annotations stay in both versions.

The following costs come from the original baseline. The proof timings,
code generation, executable sizes and calibrated allocation counts come
from separate phases. None includes the steady-state timing harness.

| Cost | Explicit | Scoped |
| --- | ---: | ---: |
| Variant source lines | 26 | 28 |
| Handwritten client proof bodies | 0 | 0 |
| Client theorem, s | 5.458 | 5.868 |
| Client typing, s | 1.731 | 2.413 |
| Baseline build including libraries, s | 4.715 | 3.104 |
| Executable bytes | 396,264 | 396,264 |
| Global allocator calls during 128 admissions | 0 | 0 |

Both clients use the same default tactic import. These phase times are
single observations with no correction for cache state. They do not time
scoped translation or tell us how long a person took to write the proofs.
For this short forwarding chain the main measurable benefit is keeping
the choice of gate out of two helper signatures. The ordinary trait needs
less source overall.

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

## Which annotations can go?

A smaller comparison starts with the same four private interpretations.
The public library entry points, their contracts, the AnTT proof files and
the two independent application sources are fixed. Run it with

```sh
python3 -B docs/effect-design/evidence/composable/economy.py /workspace \
  --output /tmp/economy.json
```

Two kinds of saving matter here. A forwarding helper that only performs
one operation must repeat enough of the operation's postcondition for its
own callers. In the slot and poll-budget modules we can install the handler
directly around that operation. Removing the two helpers deletes three
copies of postconditions and one termination mark. It also removes two
opportunities to test propagation through calls. In a larger helper doing
more than forwarding, the intermediate contract can still be valuable.

The runtime and kit keep the calls through helpers. In these two crates
a function without a termination mark can already be partial. Removing
five private `#[partial]` marks relies on that crate default. No fact about
the absence of effects implies termination. The driver refuses this edit
if the crate switches to `#![total]`. We also remove the kit's added
`#[unconfined]` from the private batch helper. The independent checks
still use the upstream `call_all` signature and its original marks.

| Cost across the four modules | Forwarding | Compact |
| --- | ---: | ---: |
| Authored module lines | 391 | 371 |
| Added free functions | 7 | 5 |
| Added postconditions | 9 | 6 |
| Added total marks | 3 | 2 |
| Added partial marks | 5 | 0 |
| Added unconfined marks | 1 | 0 |
| Generated handler parameters | 5 | 3 |
| Requests and installations | 5 each | 5 each |

The upstream modules occupy 289 lines. Even after these changes, introducing
the four handlers costs 82 lines here. Keeping the simple operations as
direct code remains a good choice when there is only one policy. Neither
version adds a public handler argument. Neither removes a public permission
ceiling. The pinned modules have no explicit `effects` clauses to remove.

The [observed results](economy.json) use the same two independent caller
sources as the [pinned run](run-55d488331.json). The driver checks their
source hashes and compares all eight exported interfaces before verifying
the callers. The separate `clients/laws.rt` proves that the chosen service
limit survives initialization and that a fresh budget permits its first
turn. Returning a different limit or reporting a refused first turn fails
the corresponding caller proof.

The negative controls show where to stop. Removing `#[total]` from
`admits` loses the termination argument for `Count::take`. Erasing the
postcondition of `begin` leaves `Budget::ask` unable to prove `Asked`.
The driver uses focused trials for these two omissions. For all successful
library and application checks it requests theorems and typing checks.

The two functions in `clients/ceilings.fail.rt` try to call `Budget::ask`
and `Slots::new` with `effects {}`. Those proofs fail at `ask-allowed`
and `new-allowed`. Neither exported contract supports that stronger limit.
A failed permission proof here says nothing about whether that particular
run actually performs I/O.

This comparison was run in stages while testing omissions. Repeating the
lowering on fresh library snapshots reproduced all four checked module
hashes. Both independent callers passed theorem, typing and Linux verdict
checks. Both executables exited successfully and matched the SHA-256
digests of the forwarding builds. Reusing the moved slot, permit or waker,
or losing the runtime refusal, still failed the ownership check.

## Which receiver and which argument?

A service checks a request against a gate. An executor polls a pinned
future with a particular context. If the call is allowed for one gate or
one future, may a helper substitute another? The independent caller in
`clients/permissions.rt` gives each helper a second receiver and a second
argument of the right types. The permission ceiling refers only to the
first pair.

| Call | Exact permission used by the caller | What fails under substitution |
| --- | --- | --- |
| Service middleware check | `C-Check.check-allows this-call left a` | Changing the gate or the request fails `check-allowed` |
| Generic future poll | `F-Future.poll-allows this-call left ctx` | Changing the pinned future or the context fails `advance-allowed` |

These are claims about the values seen by the contracts. They do not
require distinct machine addresses or reject a substitution already
proved equivalent.

The same caller pairs these operations using `effects::rows`. Both
members implement `Invoke`. The first borrows its gate through a shared
reference, while the second holds an exclusive pinned loan of its future.
The union in `observe` keeps the original gate, request, future and
context. Removing either member's permission fails at `run-allowed`.
A positive check still implies the gate's predicate. For a future whose
initial state satisfies its pending relation, the returned poll and new
state satisfy that future's reachability relation. This pair runs two
independent observations. A failed check does not short-circuit the poll.

### Where the public contracts stop

The same source also calls the actual `Authorize` middleware and the
async kit's `Select` combinator. Both calls go through the pinned
interfaces.

* `Authorize::call` requires the inner service to accept this request
  whenever its check permits it. Changing just the request fails
  `call-requires`. That behavioral condition alone cannot justify an
  empty primitive permission ceiling. Trying it fails `call-allowed`.
* `Select::poll` can poll either child first. The public implementation
  is unconfined. A direct caller needs `#[unconfined]` and still fails
  `poll-allowed` if it claims `effects {}`.

The generic examples keep separate method permissions for the exact
operands. The packaged calls do not give this client a corresponding
decomposition into the permissions of the inner service or child futures.
The empty-ceiling failures establish a limit on what the client can
claim. They do not demonstrate that any particular invocation performs
I/O. The row adapters are explicit. This comparison does not infer a
general open row from either library implementation.

### Reproduction

From the repository root, run

```sh
python3 -B docs/effect-design/evidence/composable/permissions.py /workspace \
  --output /tmp/permissions.json
```

The driver extracts both pinned snapshots, verifies service, async core,
async kit and the local effects library, then checks a separate caller
against the resulting interfaces and contracts. It requires each of
nine single edits to fail in the expected function and proof obligation.
The [recorded results](permissions.json) were collected in stages with
those same inputs. This is a theorem and typing experiment. It has no
runtime or timing component.
