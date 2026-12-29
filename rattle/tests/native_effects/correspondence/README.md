# Which values survive a request?

In [the nested effect example](../resumable/nested.rt), `combine` borrows a
slot, asks for one byte, checks a gate and asks for another byte. It must
wait for the final answer before changing the slot. If the gate cancels,
the caller gets its original value back.

[The ordinary implementation](ordinary.rt) spells out the same program with
`async`, `await`, two local channels and two handlers. The verifier checks
the generated application and its runtime against core alone. The executable
checks both the successful sum of 42 and cancellation with the slot still 7.
The test needs no allocator, boxed future or external scheduler. Both channels
and the active futures have bounded inline storage.

## Reading the frame

The constructor starts at tag 0 with the slot and two ports. Each pending
poll writes a tag before returning. On the next poll, MIR's `Entry::Resume`
dispatches to the corresponding label. The active child is already there.
The entry skips the code that constructed the child and polls it again.

| Tag | Waiting for | Saved on pending and reloaded on resume | Already in place |
| --- | --- | --- | --- |
| 1 | First byte | slot, gate, sequence | byte request |
| 2 | Gate decision | slot, sequence | first byte, boolean request |
| 3 | Second byte | slot, admitted | first byte, byte request |

The first byte has an address in the frame even before its initial assignment.
Its value becomes live when the first request finishes. At tag 3 the gate
port is gone. The boolean answer survives and decides whether to add the
bytes. The last byte goes through the original loan. A ready return stores
tag 4, which has no resume label. Cancellation dispatches by the same tag
and drops the pending child. Neither a fresh nor a completed frame has an
active child to dispose of.

[The comparator](src/main.rt) runs the compiler on both programs under
the same crate name and with identical dependencies. It checks item identity
and compares complete packed functions and declarations using MIR's
`is_same`. This includes the forwarding constructor, nested scopes, closure
environments and drop bodies. Changing which byte is committed or which
payload goes to the second request type checks but changes the poll body.
Swapping ports or supplying a byte to the boolean site fails type checking.

[The state check](states.py) inspects the matched poll and drop bodies. It
follows frame addresses, local variables, request type arguments and
resolved calls to poll, finish and drop. Its negative controls damage the
printed projection to check sensitivity to changed labels, tags, fields and
cleanup targets. These changes never enter the compiler or native verdict.

## Following the captured fields

Both `slot` and `count` are exclusive loans of bytes. Swapping their uses
can still type check. [The capture check](captures.py) distinguishes
the two storage locations by their initial values of 7 and 0, then follows
the addresses through the closure constructors. It resolves local types
and calls by the IDs emitted for this build.

| Environment | Capture fields in MIR order | Use |
| --- | --- | --- |
| Outer async block | slot, sequence port, stop | Construct the inner block and the gate action |
| Inner async block | slot, gate port, sequence port | Pass all three loans to `combine` |
| Gate action | stop | Branch on the borrowed flag |
| Sequence action | count | Load and update the caller's counter |

Each async block stores its environment in field 1. On the initial poll
the outer block creates a gate channel and port in fields 2 and 3. It
stores the scope in field 4. The inner block stores the `combine` future
in field 2. The test follows both child pointers on resumption and checks
that completion and cancellation release the outer block's child before
its port and channel.

Three well-typed changes swap the byte loans, invert the stop condition
or change the increment. For each one, the comparator rejects the altered
application against the original coroutine. The test then compares the
altered application with itself and feeds its real MIR to the capture
check. This second pass requires a specific failure even though the
packed functions match. Four further controls damage the printed loans,
child location, restored storage or cleanup target. Together with the
original nine controls, the suite covers sixteen changes.

## Checking generated polls at link time

The scoped native verdict and the scoped request policy both check the
[linked poll bodies](../../../compiler/cli/requests/Calls.antt.in).
For each projected poll they reconstruct the dispatch from its initial
arm. The proof checks every suffix against Rattle's coroutine denotation.
It also walks the initial body, including alternatives, and requires
exactly one await for every label from 1 up to the last resumable state.
The [typed inventory](../../../compiler/cli/requests/SiteInventory.antt.in)
also visits the repeated suffixes in the linked body. Each call must have a
result local and inputs with types in the current environment, including
locals introduced by witness scopes. The inventory retains the target and
operand list. Recovering an erased source loan requires additional evidence.

The [entry check](../../../compiler/cli/requests/Binding.antt.in) uses the
typed parameter count to reconstruct the constructor in the linked
program. The first field starts at zero. The next fields hold the arguments
in order. Extra slots start at zero with the types from the constructor's
generic table. The first poll and the unpolled cancellation arm must restore the
arguments and their drop flags in order. The check distinguishes taking a
field address from loading a value through that address. The completion
method takes a frame pointer and returns unit without touching storage.
Linear frames have the same entry checks even when they have no destructor.

Entry zero is reserved. The completion tag selects no resume arm.

At each await the poll result must supply the discriminant and the ready
payload, and finish must consume the polled child. On pending, each spilled
local must move to the field from which resumption restores it. Values
already resident in the frame need only their addresses restored. The
pending tag must select that await's label. All spill and resident fields
at one await must be distinct. The same field can be reused at other awaits.

[The negative test](transitions.py) edits a linked poll inside AnTT and
rebuilds the entire switch from the altered initial arm. That preserves
call sites and keeps the suffixes consistent. The transition proof must
still reject a changed label, source field or local. One mutation gives
all live values the same field. Another directs all loads into one local.
Both also modify the saves so pairwise matches still hold. Two more controls
check duplicate and absent labels. Changing only the expected constructor
arity, storage mode, reply local or resident field also invalidates the proof.
These checks depend on the emitter's
await shape. They do not infer which locals should be live, or check that
a resident address identifies the intended source variable.

## Checking the request tree with AnTT

[Bridge.antt](proofs/Bridge.antt) runs inside the application theorem used
for the executable verdict. It reads the compiler's quoted bodies in
`Rattle.app.crate.src` directly. The packed comparison and its Python
readers can fail independently of this proof.

The first equations follow all eight captured fields through construction
and the initial poll. They check the three arguments of `combine` and
their movement into the initial frame. A second pass follows the ready
path. It checks that both later requests receive the first reply, that
the last reply reaches the slot and that the gate reply controls the
branch. Other equations check the stop flag read and the counter update.

For each suspension the proof reads the poll and finish calls, the reply
type, the tag written on pending and the local variables spilled to the
frame. Reentering by that tag must restore the same spills and expose the
corresponding suffix of requests. The destructor at that tag must restore
the same spills and drop a request of the matching response type in field 6.

`match_tree` proves that the resulting request sequence, destinations,
saved frames and typed reply transcript agree with the lowering of a
three-request expression in the [single-shot model](../semantics/src/Suspension.antt).
The model represents byte replies by natural numbers and gate replies by
booleans. The test imports the shared model into the application, changing
only its module path for the tree definitions.

`bridge` applies the model's safety theorem for any contracts satisfying
the source obligations. `bounded` supplies one concrete instance. Each
request costs one unit and each answer advances the logical state by one.
Waiting costs nothing. Canceling releases the parked frame for one more
unit. Every finite path in the projected model costs at most four units.
Normal completion costs three. These units count abstract events.

The test reruns AnTT on three altered programs. Swapping the byte loans
must fail at `outer_fields`, sending the initial byte again must fail at
`requests`, and skipping the final request must fail at `match_tree`.

## Limits

The correspondence check covers this particular program. The source roles
and live sets are expectations written for this fixture. The capture
reader follows the straight-line construction prefixes and selected
uses in these wrappers. It does not infer arbitrary closure environments,
prove alias freedom or validate all control flow.

The packed comparator uses a separate
compiler run from the native verdict. Its state check depends on MIR
formatting. The AnTT projection depends on the selected compiler's item
IDs and frame layout. It checks the control structure and selected operand
origins. It omits payload arithmetic and does not prove that arbitrary
machine executions follow the projected model. There is no general
refinement proof for the elaborator.

## Run

From `rattle/`, build the compiler tools before the development library
inputs. With `build/effects` and matching logic as in the native suite, run

```sh
bazel build --output_groups=default //compiler/cli/requests //tests/native_effects/correspondence
bazel build --//bazel:rattle=//:native_effects //tests/native_effects/bench:inputs
bash tests/native_effects/correspondence/check.sh
```

Set `CORRESPONDENCE_TOOL` to use a separately built comparator. To inspect
an existing checked build of `app=tests/native_effects/resumable/nested.rt`,
pass the comparator and build directory to `compare.py`.

[ResumeInventory](../../../compiler/cli/requests/ResumeInventory.antt.in)
reads the initial arm once per poll. Each await records the child, poll
result and reply destination with their linked types, both method targets,
the state tag and every storage transfer. The label sequence must agree
with the independent transition check. This finds a missing type or a
changed tag without relying on the source inventory to pick the sites.
It still assumes that every generated poll was selected for checking.

## Following a source await

For a scoped build with `--suspend --native`, look up the source expression
under `awaits` in the crate's `frames.json`. Its two spans identify the
expression in the suspension input and the exact generated await in the
file passed to Rattle. Use its poll ID and recovery label together. In the
[cross-crate example](cross_crate.py), the producer and caller both have
label 1. The poll IDs distinguish them.

The driver matches the emitted token stream against a reconstruction from
the source, then consumes the corresponding typed spans exactly once.
It rejects missing or ambiguous spans, mismatched enclosing items and
expansion coordinates it cannot trace. A transparent forwarder has no
suspension of its own. The consumer of its future owns the await.

The [ordinary async test](layout.py) checks both a linear future and a
conditional destructor. It changes the reserved drop method ID to ensure
the absence check cannot succeed by picking an unrelated, unused ID.
The [frame inventory](../../../compiler/cli/requests/README.md#matching-a-coroutine-to-the-linked-program)
describes what the checker reconstructs and what it still assumes.
