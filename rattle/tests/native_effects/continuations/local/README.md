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

## From typed functions to linked code

The [protocol sweep](sweep/README.md) uses separate diagnostic and timing
builds. To check what the application proof actually covers, use the
prebuilt core and proof tools from the [coroutine tests](../erasure/README.md)
and rebuild the quotation reader with `--stack` support. Keep the output
of `compare.py` from the preceding example. From the current checkout run

```sh
dir=tests/native_effects/continuations/local
python3 -B "$dir/storage.py" "$out/5-local.rt" --kernels
python3 -B "$dir/link.py" "$out/5-local" --kernels
python3 -B "$dir/reject.py" "$out/5-local"
```

The storage test takes `--headers DIR` for a matching flat directory of
compiler headers. It reconstructs the type, place, lifetime, operand and
statement tables from the compiler's ordinary typed bodies. For each body,
two equations compare the compiler's own functions for numbering types
and lowering to MIR against the independently rendered terms.
[Both kernels](results/71db8125d/storage-kernels.txt) checked 543,983 items.
All 64 selected equations were axiom-free.

The link test compares the complete ordered list of function and static
IDs for the application with the quoted crate. It looks up each function
in the program from the native verdict and equates its full definition to
the result of declarative lowering. It checks both promoted payment
providers separately. Each has an initializer constructing a fieldless
value and a matching read-only static. The test requires identical executable
bytes after adding these proofs. The negative control inverts the handler's
refusal condition and keeps the original theorem. The proof must fail on
the changed comparison in that closure.

For a nested handler and a cross-crate read, run

```sh
fixtures=$(mktemp -d)/stack
src=tests/native_effects/resumable
bash "$dir/fixtures.sh" "$fixtures"
python3 -B "$dir/link.py" "$fixtures/nested" --kernels
python3 -B "$dir/link.py" "$fixtures/handled" --provider "$fixtures/input" \
    --source "$src/input.rt" "$src/handled.rt" --storage --kernels
python3 -B "$dir/reader.py"
```

The cross-crate check reconstructs both source and generated units in
the [supported grammar](../source/README.md). It matches the three call
spans, each capture and the method dictionaries to the source scopes.
The [typed site check](../source/TypedSites.md) also checks all relevant
borrows, writes, calls and returned literals in their owning closures.
It decodes a static read history from the very same typed bodies that
the verdict lowers and compares to the linked functions. The source
semantics must predict that history, result and exit status.
With `--storage`, the compiler and application checks use one quotation
in separate proof contexts. The compiler stores names as character codes.
[Roundtrip](Roundtrip.antt.in) proves that decoding those codes yields
the original name used in the receiver check.

For this uncharged example the linked method table resolves the reader's
`FnMut` witness to the adapter in the client. [Publication](Publication.antt)
executes the four assignments before the call in Rattle's semantics. It
proves the first call carries the same receiver pointer, operation tag and
unit payload. [Reply](Reply.antt) shows both continuations return the
original result, including the payload on cancellation. [Parse](../source/Parse.antt)
shows the parser calls that reader, widens and increments a successful byte,
and forwards a cancellation unchanged. The [reader replay](reader-evidence.txt)
checks these reader and reply equations with the method lookup as a premise
and rejects six changes to the typed body. The linked proof supplies the lookup.

The equations require a well-typed entry environment and the stated layout
and witness bindings. They do not establish these at every caller, execute
the whole client or validate the quotation reader. The storage and verdict
checks still depend on receiving the corresponding compiler inputs.

## What crosses the function boundary

Run `python3 -B tests/native_effects/continuations/local/walk.py` to replay
the uncharged example with a fresh quotation. [Bindings](Bindings.antt)
checks the wrapper's first direct call and the generic environments that
Rattle constructs for the wrapper, parser and reader. [Boundary](Boundary.antt)
uses those environments to enter the parser and reader with the original
frame and table reservations. It requires room, argument typing and result
compatibility. [Walk](Walk.antt) matches the two calls with the
[callback](../source/Callback.antt) and both replies. The adapter receives
the reader's pointer and request. Its shared method reads the captured
pointer and calls the arm. The arm supplies 41, the adapter and reader
return `Ok(41)`, and the parser returns `Ok(42)`.

This statement is conditional on valid layouts and capture memory. The
[focused replay](walk-evidence.txt) checked 9,675 items in both kernels and
rejected four changes to the dictionaries, their order or the parser
target. The [compiler storage replay](cross-storage.txt) checked 543,631
items and 16 equations. The [refund verdict replay](results/71db8125d/full-kernels.txt)
checked 801,271 items and 37 statements. The selected statements in these
three runs reported no axioms. The refund run checks definitions and
placement. It does not apply this five-function execution proof to payments.

## Checking the concrete client

With `--source`, [the verdict companion](Client.antt.in) also checks the
[installation](../source/Install.antt) and [frame layouts](../source/Frame.antt).
Given three valid allocation addresses, it constructs the two capture
layouts from the linked declarations. The field offsets, encoded bytes,
callback environments and all aggregate type checks follow from those
declarations and the installation proof. The seven entry checks include
local layouts, generic arguments and expected results. The code retains
Rattle's frame and table reservations.

The [reader lookup replay](lookup-kernels.txt) checked 799,231 items and
the [nested placement replay](nested-kernels.txt) checked 799,284. These
record the earlier checks before the full installation and entry proofs.
The latter proofs require a fresh replay. The installation trace describes
the memory requests and their expected answers. It does not prove that the
allocator succeeds or that arbitrary interference preserves those answers.

## A complete execution of the cross-crate read

The [machine verdict](Machine.antt.in) proves `MayEnd` for the linked
Rattle `main`. This is an existence result on the specified input and
target. It does not quantify over every allocation, all executions,
or Linux process startup.

1. [The thread proof](Thread.antt.in) follows the actual function table,
   frame and table reservations, calls, and returns. Each return resumes
   the caller on the top of Rattle's thread stack. The handler supplies
   41, the parser returns 42 and the client returns zero.
2. [The call projection](Observation.antt) reconstructs completed calls
   from that stack. It checks all seven invocations, type arguments,
   payloads and results against the literal in the two-unit source proof.
   A leftover caller or an unmatched reply fails the check.
   [SourceRun](SourceRun.antt) interprets the reader and parser in the
   C1 semantics. At any valid nesting depth each scope publishes once,
   even when its caller discards the result. The outer parser returns
   a value from 1 through 256. For the single uncharged scope checked
   here, the adapter replies in the machine trace agree with the source
   replies, and the adapter call count equals the source charge. The
   forwarding shim adds no charge.
3. [The memory replay](../source/World.antt) starts with empty memory.
   The closure for the arm occupies a zero-sized block at 4096. The action
   and wrapper occupy eight bytes each at 8192 and 12288. Both loads
   read the bytes written by installation. All three blocks are dead
   after the eleventh memory operation.
4. [The scheduler proof](Execution.antt) turns the same thread events
   and memory responses into Rattle machine steps, from the initial call
   through termination with no external platform events.

Retain the proof directory to exercise the negative controls. With the
fixtures and tools above, run

```sh
python3 -B "$dir/link.py" "$fixtures/handled" --provider "$fixtures/input" \
    --source "$src/input.rt" "$src/handled.rt" --work "$fixtures/proof" --kernels
python3 -B "$dir/controls.py" "$fixtures/proof" "$fixtures/input" "$fixtures/handled"
```

The combined verdict passed and the executable was byte-identical to the
original. The compiler rejected five additional claims against the same
program. These substitute 40 for 41 in the source, duplicate the entire
event trace in both the call and budget checks, exchange the two pointer encodings, or identify two distinct
addresses.

[Both kernels](machine-kernels.txt) checked the concrete execution at
`bcc93b0ec` with 800,047 items and 47 selected statements free of axioms.
That replay predates the source accounting and general placement proofs.

The linked `placement` theorem checks the seven calls, responses and
source charge for any three pointers satisfying the address bounds.
The `replayed` theorem also requires that the memory operations succeed
with those pointers. It derives the absence of sleepers and external
events and constructs a terminating run. The `allocated` theorem discharges
that premise for every placement meeting the allocator checks. Each
address must be positive and aligned, each end must lie below the address
space limit and each new block must be clear of earlier live blocks.
The zero-sized arm still has its own provenance and cleanup. For each
such placement the theorem constructs a successful execution. Other
execution paths remain outside this theorem. [Both kernels](allocated-kernels.txt)
checked 800,313 items at `bd1d8a2cd`. All 51 selected statements,
including `allocated`, reported no axioms.

The [scheduler](Execution.antt) computes the external trace for any
finite thread proof using plain memory operations. A refused page
mapping is visible. Allocating, reading, writing and freeing a stack
object are silent. The [focused check](../source/world-evidence.txt)
covers the scheduler and memory replay independently of the client.

### Every returning schedule of the cross-crate read

The machine chooses an address when it allocates a stack block. A
successful run at a convenient address cannot exclude a fault elsewhere.
[Forced](Forced.antt) reads the allocation choices from an arbitrary
finite sequence of machine steps. This includes an attempted allocation
that faults. [Legal](../source/Legal.antt) proves that each of the three
addresses either passes the allocator checks or produces `impossible`,
which cannot be a machine transition. A finite prefix may end before
an allocation. In that case we can fill in the missing address to build
a reference execution without changing the observed prefix.

[Choices](../source/Choices.antt) checks that the memory replay consumes
these choices in order. The linked `safety` theorem allows a normal exit,
stack exhaustion or table exhaustion, with no platform events.
`every_return` collects calls and replies from the scheduled thread
and checks their projection against the source response and charge.
The native verdict covers one uncharged read. The [uniform bound](../source/Limit.antt)
uses the finite target address space to bound the number of non-pause
steps independently of the three choices. A choice outside this space
has no machine transition. The bound is an existence result and makes
no prediction about execution time. The scheduler can pause forever.

The [meter](Meter.antt) charges the adapter at entry. Even if the
machine stops inside the adapter, the prefix has spent one unit.
`budget` bounds this quantity on every finite path. `released` inspects
the actual world when the main thread reaches its final return node.
Every stack block is dead and there is no pending thread-local cleanup.
The machine discards the world on halt, so the observation is made one
step earlier. We make no cleanup claim on resource exhaustion.

### Composition

`family` supplies the [shared read proof](../source/Preservation.md)
with the complete memory and call history for each allocator tape.
`preservation` applies it to every legal start. It uses the actual
machine execution above to witness a normal return and the uniform
bound to account for internal steps. The handler projection selects the
single reader adapter. The same composition theorem also accepts a
charged caller and a nested handler table.
