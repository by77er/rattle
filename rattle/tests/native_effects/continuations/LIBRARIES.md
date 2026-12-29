# C0 library controls

Use these controls to catch changes in ordinary calls, futures and middleware
while developing the shared continuation backend. The
[measurement driver](../../../../docs/effect-design/evidence/composable/measure.py)
reads committed sources with `git archive`. Local edits in the library clones
do not enter the experiment.

| Clone | Commit | Packages and upstream cases |
|---|---|---|
| `rattle-service` | `789d9fb93e6ef798697026e61920ef11f444fd8e` | `service`, `examples/toy`, `tests/layers` |
| `rattle-async` | `9760a3cc0c571c3e7591f9cf216fabe855634e33` | `core`, `runtime`, `kit`, `tests/context` |

## Preflight

Start in a clean `rattle/` directory on x86-64 Linux. Set `repos` to the
parent of both clones. This checks the pins and required source trees
without building anything.

```bash
set -euo pipefail
repos=/workspace
python3 -B bootstrap/release.py --check-inputs "$repos"
```

## Repeat the six library checks

Use a prepared development compiler, checked logic, request extractor and
standard library inputs as in the [hosted workflow](../../../../.github/workflows/rattle.yml).
Install Python 3.10+, Git, tar, strace and taskset. Set `ANTT` and `ANTT_CORE`
if the proof tools are outside the [reference defaults](reference.py).
Use separate output directories for each compiler revision.

```bash
out=$(mktemp -d)
suite=../docs/effect-design/evidence/composable
export RATTLE="$PWD/build/effects" PYTHONDONTWRITEBYTECODE=1
ref=tests/native_effects/continuations/reference.py
python3 -B "$ref" "$out/inputs.json" --libraries "$repos"
for lib in core os access global alloc heap std; do
    sha256sum "bazel-bin/library/$lib/$lib".{rti,rtc,contracts,theorem}
done > "$out/libraries.sha256"

python3 -B "$suite/measure.py" "$repos" --output "$out/admissions.json" --timing
python3 -B "$suite/rewrites.py" "$repos" --output "$out/rewrites.json"
python3 -B "$suite/economy.py" "$repos" --reference "$out/rewrites.json" --output "$out/economy.json"
python3 -B "$suite/permissions.py" "$repos" --output "$out/permissions.json"
python3 -B tests/native_effects/workload/check.py "$repos" --native | tee "$out/workload.log"
python3 -B "$suite/steady.py" "$repos" --baseline "$out/admissions.json" --output "$out/steady.json"

sha256sum -c "$out/libraries.sha256"
python3 -B "$ref" "$out/inputs.json" --libraries "$repos" --check
echo "$out"
```

## What the evidence covers

- **Admissions and steady state.** The four unchanged crates and explicit
  and scoped clients undergo theorem and typing checks. The clients admit
  128 requests in sequence and drop a ready future. The separate timing
  builds use `--unproved --baseline`. They measure process startup and
  warmed batches without exercising the scheduler.
- **Rewrites, economy and permissions.** Compare original and rewritten
  crates, independent callers, ownership failures and permission violations.
  The rewritten service and async callers get native verdicts and run.
  The upstream smoke drivers run unproved and require 64 successful layer
  lines and two successful context lines for each variant.
- **[Middleware](../workload/main.rt).** The native verdict and executable
  cover a busy slot, rejected identity, cancellation of a pending worker
  and a successful retry. Exit zero requires two worker starts, the expected
  deadline, a free permit and a reusable slot. Five mutations challenge
  ownership, authorization, deadline and reply checks.

The [hosted receipt](../../../../docs/effect-design/evidence/composable/ci-d9e72e5d8.json)
at `d9e72e5d8` records all six controls with prebuilt inputs. These are
compatibility checks. The logs lack a complete ordered trace of publications,
replies, drops and wakeups. The clients use direct handlers and ordinary
futures, so they cannot establish equivalence of two resumable backends.
For that comparison capture matched traces separately and use
[paired measurements](samples.py) on identical workloads. Full compiler
bootstrap and release-wide kernel checks remain a
[separate release gate](../../../../docs/effect-design/TYPED-CONTINUATIONS.md).

## C2. Check frame extraction on library clients

After preparing the compiler and standard library above, build the request
extractor from the same revision and run this check from `rattle/`.

```bash
bazel build //compiler/cli/requests
python3 -B tests/native_effects/continuations/library_frames.py "$repos"
```

The [driver](library_frames.py) exports pinned sources and builds temporary
interfaces. It runs the extractor twice per crate, first with ordinary MIR
output and again with `--coroutines`. All rows of the two MIR projections
must match byte for byte. It also checks the typed frame inventory against
the function IDs and expected frame, await and loan counts for each crate.

| Input | Frames | Awaits | Loan origins |
|---|---:|---:|---:|
| Service, toy handler and async core | 0 | 0 | 0 |
| Service stack | 1 | 1 | 1 |
| Async runtime | 28 | 34 | 54 |
| Async kit | 11 | 14 | 32 |
| Context example | 3 | 3 | 4 |
| Echo example | 2 | 3 | 11 |
| Middleware workload | 4 | 7 | 15 |

The stack example tests a failure that the service crate alone misses.
Its generic `answer` function awaits a service call. The loan solver needs
the underlying types behind opaque futures in dependent declarations,
including declarations that contribute no function body. Restricting that
step to functions listed in MIR caused the solver to reject this example.

These are static counts. The check does not run the servers, prove that
each await is reachable or establish equivalence of compiled executables.

### Compare compiler revisions

Use the compiler and request extractor built from each revision. Keep the
standard library interfaces fixed. The baseline and candidate can use
different compiler and extractor executables. The driver records their
hashes for attribution and requires the same pinned library inputs.

```sh
python3 -B tests/native_effects/continuations/library_frames.py "$repos" \
  --compiler "$old_compiler" --extractor "$old_extractor" --record old.json
python3 -B tests/native_effects/continuations/library_frames.py "$repos" \
  --compiler "$new_compiler" --extractor "$new_extractor" --baseline old.json --record new.json
```

The [development control](results/b165f7c70/library-frames.json) matched
on two independent runs with the same tools. Each crate has three hashes.
The compiler writes the complete serialized MIR, the request extractor
writes a projection, and its typed reader records the frame inventory.
An exact match catches changes outside the projection as well as altered
saved fields, flags and loan sets. It does not measure heap traffic,
wakeups or executable behavior.
