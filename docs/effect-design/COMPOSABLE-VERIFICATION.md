# Checking composable effects

The [project tracker](../../EFFECTS.md) separates examples, model theorems
and release requirements. This page records what a passing check covers.

## Boundaries

| Stage | Checked evidence | Remaining trust or limitation |
|---|---|---|
| Reference machine | Fixed workloads compare traces and answers. Native probes compare answers and a bounded suspension trace. | The Python interpreter and workload mapping are handwritten. Matching answers cannot distinguish silent requests. |
| AnTT | The [semantics suite](../../rattle/tests/native_effects/semantics/README.md) checks trees, costs and binding selection, including deliberately false statements. | The mathematical models have restricted control flow. The checker uses the standard natural-number extension. |
| Source | The scoped driver checks lexical lookup for each projected direct use in a native verdict. A separate source auditor covers a subset of examples. | Tokenization, identification of scope boundaries and extraction of proof inputs are trusted. No full correspondence proof covers the translation, suspension, or generated source locations. |
| Elaboration | The [driver](../../rattle/compiler/cli/scoped/check.py) checks dependencies in order and generates summaries from the supplied sources in a fresh directory. | The receiver audit compares lexical bindings and captures before coroutine transformation. The direct driver checks operation and forwarding counts against a MIR projection. The driver and source CLIs recompute imported exports before use. An in-process caller must supply trusted inputs. The Python passes do not use Rattle's full name resolver. |
| Rattle | Theorem and typing check contracts, permissions and ownership on emitted programs. Negative cases check the reported obligation. | They cannot detect a mistranslation to a different valid program. Automatic tactics may fail to discharge true statements. |
| Suspension | Native examples exercise cancellation, transfer, wakeups and closure reuse through pinned futures. The [packed comparison](../../rattle/tests/native_effects/correspondence/README.md) pairs a three-site generated coroutine with a hand-written implementation and checks eight captured fields. | The [frame audit](../../rattle/compiler/cli/scoped/frames.py) checks static constructor, poll and finish sites per enclosing function. It cannot distinguish permutations of ports of the same type or prove frame layout, lifetime correspondence or scheduler progress. |
| Accounting | A native request policy checks a cross-crate Tap client, including a second silent request. The deterministic checkout checks four operation budgets on a linked binary. An extra silent audit request raises one bound while leaving the executable identical. | This does not give a whole-executable cost theorem for arbitrary suspended tasks. |
| Native execution | The scoped driver requires a successful executable verdict and rejects a conditional artifact. The harness also checks observed results. | The development compiler and installed logic inputs are prebuilt. A sample execution is finite. |
| Measurements | The [pinned comparisons](evidence/composable/README.md) distinguish checked consumers from timing builds and upstream smoke tests. | Process timings include startup. OS mappings omit allocator activity within a mapping. A separate calibrated allocator probe counts user-space calls on both variants. |

## From the model to applications

The [nested proof](../../rattle/tests/native_effects/correspondence/README.md)
reads eight captured fields and three suspension points from quoted MIR.
It checks a typed control tree and applies the abstract prefix theorem.
The [reservation proof](../../rattle/tests/native_effects/refinement/README.md)
uses the actual Scope and Drop contracts and relates an observed answer,
loan and publication counter to a path in the suspension model.
The generated request increments the counter in the poll that publishes
the payload. A second silent request fails the producer proof. The
frame audit distinguishes counted and ordinary constructors.
`Scope.reaches` also supplies a sequence of successful `FnMut.post`
transitions and, on refusal, one terminal `None` transition.
`Relay.reaches` distinguishes local replies, forwarded payloads
and terminal cancellation. These witnesses need not be unique.
Relating them to each other across a channel or to the publication
counter still requires a channel invariant. The source translation
remains trusted. The generic
[endpoint rule](../../rattle/tests/native_effects/refinement/proofs/Endpoint.antt)
recovers evidence from the inner future across request, reply and output
types. Each producer still has to establish a path through the machine
and justify its request budget. Scheduling remains external.

### Which receiver reaches the executable?

The [direct translation audit](../../rattle/compiler/cli/scoped/bodycheck.py)
checks module declarations, handler bodies, generic bounds, written
contracts, inferred clauses and free function bodies. It checks the
placement and order of hidden arguments. It reads each direct operation
name and argument group from the source again and checks the selected
method and instance. It shares the lexer, name resolver, callback analysis,
direct row inference and permission candidate selection. For each direct use the driver projects a stack of bindings from source
and reads the actual argument from emitted Rattle. The AnTT lookup starts
at the innermost frame. A forwarding alias searches outside its own frame.
The checker verifies the result even when two aliases exchange receivers.

For direct uses, the driver also matches a distinct call operand
to each use. A second equation evaluates its origin on the linked function
and compares it with lexical lookup using MIR argument and local numbers.
For a local receiver the extractor reads the binding offset and index
from the corresponding typed body. Both its identifier and byte offset
must match the emitted binding. The static trace must contain one
definition before the call and no further definition. This is a property
of the traversal, with path-sensitive initialization checked by Rattle. The
[negative tests](../../rattle/tests/native_effects/scoped/reject_route.py)
change the lookup, the operand and the incoming assignments separately.
Plain copies, loads and reborrows expose a common local edge. A load
does not establish that two memory locations have the same contents.

Python still identifies the source sites, argument names, call matching
and projections. Direct calls are matched in evaluation order, with the hidden
arguments of one call kept together. Disjoint Boolean alternatives
can exchange order as complete arms. The correspondence between the
source condition and the MIR branch predicate remains trusted. The extractor assumes ordinary variable numbering for unexpanded
bodies. Only variables held in locals qualify. In mixed code the driver
relocates unchanged ordinary arguments through the recorded text edits.
For generated single-call adapters in direct code the [capture check](../../rattle/compiler/cli/requests/Captures.antt.in)
resolves the named closure type at its constructor and in the adapter,
then compares the field read at the target call with the captured
receiver. It distinguishes borrowed closure environments from consuming
`FnOnce` adapters. This does not establish which calls a higher-order client makes.

The [suspension translation check](../../rattle/compiler/cli/scoped/suspendcheck.py)
walks the source token trees independently of the emitter's text edits.
It checks the complete output, including payloads, declarations, body
contracts, mandatory reply guarantees and the return and cancel arms.
It also reconstructs the free functions, request and call targets, handler
boundaries and exit clauses from source. A reverse traversal propagates
operations to callers, stopping at handlers that consume them. This checks
the least set of requirements even for recursive cycles. Exit clauses run
outside their own handler. The validator reconstructs operation signatures
and charges from declarations, including charges inherited by instances.
It checks the slot order against a snapshot of the supplied dependency
summaries. This catches a missing charge even when the emitter and its
lowering plan agree. The traversal starts after direct elaboration and
trusts the lexer, signature parser, dependency summaries and frame decisions. These Python checks do not prove the resolver correct.

The [port audit](../../rattle/compiler/cli/scoped/ports.py) reconstructs
each request, forwarding port and handler connection before coroutine
conversion. For incoming parameters used outside nested handlers,
[linked equations](../../rattle/compiler/cli/requests/Ports.antt.in)
follow the operand through the initial poll's restore sequence and the
constructor's field list. An elided forwarder has no frame. The driver groups
the operands at each site before matching the call.

For a handler installed by `handle`, the [channel equations](../../rattle/compiler/cli/requests/Channels.antt.in)
identify a split by its enclosing function and result local. A request
or forwarded argument must use the sending endpoint. The corresponding
handler must consume the other endpoint from that split. The traversal
tracks copies, local stores, closure construction and extraction through
nested async blocks. A relay can also borrow an incoming port. Its
receiver, child and parent occupy three different argument slots.
[Two negative tests](../../rattle/tests/native_effects/scoped/reject_port.py)
exchange same-typed operands at the producer and a nested caller.

These equations describe a static projection. They rely on the driver's
association of source sites with split and handler calls, the compiler's
numbering of locals and correspondence of named constructors with polls.
They do not establish alias freedom, prove a store reaches a load on every
execution path or identify values behind references on later polls.
Rattle checks the borrow, pinning and lifetime obligations independently.

## Changes to trusted components

The audit through `7d2840f00` compares against `49d9e3b59`. The kernels,
program logic, standard library and core compiler sources are unchanged.
The native request tooling has the following changes.

* The MIR extractor emits a child body for a loop. The static trace
  traverses it once. Request estimation treats the loop as opaque.
  Rebuild `//compiler/cli/requests` when updating from an earlier revision.
* `compiler/cli/requests/Tree.antt.in` extends the checked evaluator and
  its proofs for stack slots, arithmetic, comparisons and control flow.
  The generator now needs to discharge those cases on the selected MIR.
* `compiler/cli/requests/enforce.py` optionally retains the projections used
  to generate a policy in the result bundle. When requested, the driver now
  requires equality of static call projections against linked MIR.
* `Calls.antt.in` checks the ordered projection. `Linked.antt.in` attaches
  it to a verdict without a cost policy. For generated poll methods, it
  also checks that every resume arm matches the suffix of the initial body
  selected by the corresponding label. It checks state tags, child operands,
  matching saves and restores, and distinct live fields within an await.
  These checks rely on the existing
  Rattle coroutine denotation and the identification of poll methods.

The new `compiler/cli/scoped` Python passes, input selection and interface
reconstruction are trusted for the relation to the original source.
Rattle checks the translated program. The resumable library uses existing
language constructs and its own checked contracts. No new axiom, admission
or unsafe declaration appeared in the added Rattle or AnTT lines, including
the request templates. The word `admit` names the gate constructor in the nested bridge and
an operation in the second endpoint client. This review does not independently recheck existing
axioms or the provenance of prebuilt compiler and logic inputs.

From the repository root inspect the actual change list and any new proof
assumptions when updating this record.

```sh
git diff --name-status 49d9e3b59 HEAD -- antt rattle/logic rattle/compiler
git diff -U0 49d9e3b59 HEAD -- '*.rt' '*.antt' '*.antt.in' | grep -E '^\+.*\b(axiom|admit|unsafe)\b'
```

The second command is a search aid. An empty result does not establish
soundness. Review new dependencies and generated obligations too.

## Recheck the model and three applications

The [kernel summaries](evidence/composable/kernels-f730c3ca8.txt) record
the checked revision, input tool and executable hashes, and the statement
hashes reported by `antt-core`. The standalone model and three application
checks overlap in their dependencies. Their item counts should not be added.

From `rattle/`, start with the same checked inputs as the project suite,
including `bazel-bin/bazel/checked_linux_logic` and the core contract and
theorem caches. Install the Rust toolchain specified in `../antt`.

```sh
export CARGO_TARGET_DIR="$PWD/build/cargo"
(cd ../antt && cargo build --release --locked -p antt-core)
bash tests/native_effects/semantics/recheck.sh /var/tmp/effects-kernels --all
```

Run in a clean tree with a new output directory outside the checkout.
Use `--native` for the nested coroutine and reservation, `--checkout`
for the deterministic checkout and its four linked quotas, or `--all`
for both groups. All modes recheck the model. Omitting the flag selects
only the model. The checkout mode retains the policy, compiles the
same emitted source again and requires an identical executable. Set `ANTT` or `ANTT_CORE`
if the tools are outside their default locations. The script retains both listings, summaries, caches, executables
and the tool hashes for inspection. The application checks use the typing
modules produced by the verdict under its final limits. The standalone
typing modules can have different limits and are checked separately by
the driver.

For the model the only native extension is natural numbers. The Rattle
application checks also enable characters and strings and allow the two
standard library declarations of choice and excluded middle. The script
rejects a selected statement that relies on an axiom. This check replays
the proofs in both kernels, including each application's `Program.theorem`.
It trusts the relation of the quoted input to the supplied source and binary.
It does not assemble a new binary from an independent listing or bootstrap
the compiler.

## Running a release candidate

Run from `rattle/` on a Linux worker provisioned for the
[bootstrap](../../rattle/bootstrap/verify-fork.sh) and
[both kernel checks](../../rattle/bootstrap/recheck/README.md).
The independent recheck alone needs about 41 GB of memory. Use an empty
output location outside the repository and a parent directory containing
the pinned service and async repositories. The comparison also uses strace.

```sh
bash bootstrap/check-composable.sh /var/tmp/rattle-candidate /workspace
```

The wrapper takes a detached copy of the committed revision, runs the
existing compiler verification procedure, builds the development compiler
and matching inputs there, and runs the project and library checks.
Compare `revision`, `compiler/passed`, `project/complete` and `checks-passed`
in the output directory. Look at `project/start` for binary hashes and
`project/passed` for the actual suites. Keep the directory for investigation
if a command fails. A successful run of this wrapper would still leave
the formal source correspondence work in E24 open. No complete release
run is recorded on this branch.

## Checking a downloaded CI report

For the workflow at `918105466`, download the report and check its archive
digest against the GitHub artifact before extracting it. From `rattle/`,
pass the extracted report directory, the full commit SHA of the run and
the local `recheck.sh --all` output directory.

```sh
python3 -B bootstrap/hosted.py "$report" "$revision" --local "$out"
```

The command regenerates the project receipt, checks all suite commands,
validates the five library reports and checks both kernel listings for
each of the four groups. It requires the generic endpoint theorem and
the reservation and admission statements, the proof excluding refusal
for the mandatory handler, the publication counter operand, and one port
and channel equation each for the nested coroutine and reservation. Use the validator at the dispatched
revision for historical reports with a different set of statements.
The local comparison checks the full summaries, including the statement
hashes and axiom reports. Omit `--local` to check only the downloaded
report. This verifies consistency of retained evidence. A clean compiler
release still uses `bootstrap/check-composable.sh`.
