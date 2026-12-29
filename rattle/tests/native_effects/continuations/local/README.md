# Local one-shot transfers

From `rattle/`, generate ordinary Rattle for a synchronous program with

```sh
python3 -B compiler/cli/scoped/suspend.py --backend local \
    tests/native_effects/resumable/forward.rt -o /tmp/forward.rt
```

The default backend still emits futures. The local choice is experimental.
The command above only generates source. To check the generated contracts,
run the linked executables and exercise a second crate, use

```sh
bash tests/native_effects/resumable/check.sh --local-only
```

A helper borrows one action per operation. Its caller's stack holds the
remainder of the computation. A reply returns along the call edge. Refusal
takes the error exit and runs ordinary Rattle cleanup. Each partial handler
wraps an outer error in `Some` so refusal by an outer handler bypasses the
inner exit clauses. A local refusal uses `None`. The outermost mandatory
handler has an uninhabited error type.

For example, in `forward.rt` the cache answers requests for key 1 itself.
For key 2 it can refuse locally or ask the parent. Local refusal leaves the
parent running with `None` as its child result. Parent refusal cancels the
whole computation. The test checks both results and the number of cache
hits and parent calls.

The local path supports immediate decisions. Use the coroutine path for
external waits, moved futures or boxed recursion. The frontend rejects
unsupported exits from open helpers. A bare `return;` in a simple helper
means successful completion. The local and coroutine dependency summaries
have separate formats. Source generation, application proofs and a
successful native verdict alone do not establish preservation of the
source transformation.

## What changed in the settlement application?

With the same provider decisions and the same postconditions, replacing
the local request channel reduced time and executable size in both workloads.
The verifier generated **21 more named answers** in each timed client.
The additional answers include the new error exits. These counts measure
generated proof work, not handwritten proof edits or verification time.

| Workload | Channel ns/case | Local ns/case | Median local/channel (95% interval) | Executable bytes, channel → local | Named answers, channel → local |
|---|---:|---:|---:|---:|---:|
| [Cancellation](results/71db8125d/samples-4.json) | 96.55 | 33.57 | 0.346 (0.323–0.376) | 102,208 → 83,528 | 73 → 94 |
| [Refunds](results/71db8125d/samples-5.json) | 92.64 | 42.21 | 0.463 (0.420–0.525) | 102,208 → 83,560 | 90 → 111 |

The [local builds](results/71db8125d/builds.json) and
[channel builds](../results/d37a27ad7/builds.json) passed their application
theorems, linked native verdicts and executable checks. Both trace variants
independently checked the same nine expected decision sequences. The local
verdict covers the generated program. It has no linked source preservation
theorem yet. The channel runtime also includes general-purpose machinery
that the local application can omit.

Each row uses three runs of ten alternating pairs on CPU 0, excluding a
warmup pair per run. Each invocation checks 9,437,184 cases. All samples
exceeded 50 ms. Other compiler work shared the host. Compare paired times
within this run. The interval assumes independent pairs, and the refund
run medians drifted from 0.412 to 0.501. The experiment covers immediate
decisions on these inputs. It says nothing about waiting for a network.

Reproduce with the [post-guard channel controls](../results/d37a27ad7/README.md)
in `$channels`. At `71db8125d`, run from `rattle/` with the same prebuilt
compiler and core.

```sh
dir=tests/native_effects/continuations/local
out=$(mktemp -d)/local
python3 -B "$dir/compare.py" "$out"
python3 -B "$dir/compare.py" "$out" --measure-against "$channels"
```

## Inspecting typed transfers

Build the [quotation reader](../erasure/quote/README.md) and the requests
extractor, then run `python3 -B tests/native_effects/continuations/local/sites.py`.
Set `TYPED_QUOTE` and `REQUEST_EXTRACTOR` to use private builds.
The reader's `--stack` mode retains typed statements for ordinary functions
and closures. The check joins the actual call span, trait method, nominal
operation argument, payload tuple and decision arms to a generated site.
Each of the two branch ranges uses the original compiler point indices.

Six clients cover 17 typed sites, including four forwarding calls. The
test mutates receiver access, tuple construction, decision operand, refusal
range and source span. For calls through a closure, the checker follows the nominal
constructor, field index and borrowed argument back to the installed
action or helper parameter. Swapping two same-signature helper operands
in the quoted body fails this check. The checker compares static
inventories per function. It does not prove their order or the runtime
behavior of the linked implementation.
