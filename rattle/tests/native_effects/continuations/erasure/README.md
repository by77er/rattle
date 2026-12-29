# From a stored coroutine to a linked program

A caller can borrow a port, pass it to another crate and wait for a reply.
After lowering, two references with different lifetimes can have identical
machine types. Checking the generated executable cannot distinguish those
lifetimes. Checking the source alone cannot tell us which method the
executable selects. This test compares the same typed body with both sides.

## Run the cross-crate example

Run from `rattle/` with the compiler and checked core available. The
compiler contract check also uses the front-end logic and contracts for
the compiler's body and MIR dependencies. The compiler interfaces must
match `build/effects`. Pass `--headers DIR` to use a flat directory of
matching `base`, `types` and `mir` interfaces and code generation interfaces.
Set `TYPED_QUOTE` to select an already built quotation reader.

```sh
bazel build //tests/native_effects/continuations/erasure/quote:typed_body_quote
b=$(mktemp -d)/program
python3 -B compiler/cli/scoped/check.py --core --suspend --native -o "$b" \
    input=tests/native_effects/resumable/input.rt \
    app=tests/native_effects/resumable/handled.rt
python3 -B tests/native_effects/continuations/erasure/bundle.py "$b" --kernels
"$b/checked/app"
```

The client handles a byte read with 41. The provider adds one. The client
exits successfully only for `Some(42)`. The bundle includes two generic
requests in the runtime, the provider's `parse` and the caller's handler
block. The test requires the new verdict to produce exactly the original
executable bytes. It does not execute arbitrary bundles.

## What is checked

1. [The bundle reader](bundle.py) checks the emitted source digest and
   preceding import summaries. It collects fresh compiler facts for each
   crate, including the runtime. The creator census, parameter and cleanup
   ranges, variables, fields, shared slots, flags and complete await rows
   must agree with the recorded frame projections.
2. [The compiler check](quote/lang_link.py) reconstructs the stored bodies
   and the compiler environment. It checks typed equality before erasure,
   method slots and full lowering, including the labels used by dispatch.
   [Capture](Capture.antt) proves that a successful constructor evaluation
   stores argument i in the field used to restore i. It assumes that the
   frame type resolves and the operands can be read. [Packing](Packing.antt)
   checks every simultaneous set of live variables and flags against the
   compiler’s physical slots. A slot can be reused at another suspension.
3. [The linked check](correspondence.py) uses the same quotation with
   module paths adjusted for the application verdict. It locates the
   frame and the entire method sequence, verifies poll local types and
   checks entry, restoration, dispatch and cancellation. The two checks
   share the compiler's definitions of source names.
4. [FromStored](FromStored.antt) proves how a successful placement and
   verified program combine with the compiler equalities. Each generated
   `checked_` statement specializes this implication to one stored body.
   [StorageLink](StorageLink.antt) also derives method placement from the
   compiler's lowering contract when subsequent output only grows and
   the producing crate is in the verified program.

`--kernels` rechecks both sets of statements. The compiler and application
are separate AnTT projects. They check the two sides of the implication
separately. The Python driver supplies the matching quotation and module
renaming. The proof still relies on the front end, extraction of bodies
and headers, reconstruction of backing arrays and the finite item
environment. This test starts from scoped output and does not prove the
scoped source transformation or execution of the selected arms. A form
outside the reader's [supported fragment](quote/README.md) fails the test.
An ordinary native verdict alone does not imply that this test ran.

## Following a coroutine through the compiler driver

An elaborated body can be a promoted static or a thread local. Such a body
may have no corresponding call to the coroutine lowerer. [DriverLink](DriverLink.antt)
starts with a body that the driver's `for_body` actually selects for code
generation. Given a successful `Follows` trace for `Plan.code`, it finds the
intermediate output on either side of that call and obtains its
`LowersCoroutine` evidence. [Growth](Growth.antt) proves from each kind of
driver call that later calls preserve the functions emitted so far.

```sh
python3 -B tests/native_effects/continuations/erasure/driver_link.py \
    --headers "$HEADERS" --kernels --negative
```

Use the same compiler interfaces as above. The negative control substitutes
a different creator in the linked lookup. The focused project imports the
driver plan and lowerer specifications under a common module name. It
projects `Elaborated` to the three lists the plan reads, namely local items,
strings and typed bodies.

The driver theorem requires a successful trace and a verified program whose
producing crate contains the final functions in order. `from_code` covers
one output and `from_batches` covers a sequence of outputs concatenated
by the emitter. The theorem then gives the linked lookup of every emitted
method. The driver's `lower_code` contract supplies a trace on success under
its admission and promotion conditions. The checker does not establish
those conditions for a particular run or recover a trace from an executable.

This leaves the source question separate. The driver proof starts with
elaborated bodies. It cannot establish which scoped source produced them
or certify the extraction of a stored body used in a bundle check.

## Which loans survive a suspension?

Run `python3 -B tests/native_effects/continuations/erasure/loans.py --kernels`
from `rattle/`. This checks the async checker's own `await_rule`, including
the table updates performed before checking the cancellation arm.

[Loans](Loans.antt) proves that region liveness is unchanged and every kept
local retains its entire binding. A binding includes the initialization flags,
ties and loans for each case. The await test rules out three ways to overwrite
that binding when restoring a frame. The saved local cannot be the frame
argument, the context argument or the temporary ghost account for the poll.
When a drop certificate passes, the checker has checked both cancellation
before first poll and every listed suspension's cleanup in the corresponding
restored environment. These results concern the input to each arm. The arm
must still prove that it discharges its obligations before it returns.

## What actually reaches memory?

`restore.py --kernels` checks the generated MIR against a memory interface.
For example, when a poll returns Pending, the frame must already contain
the kept locals and their drop flags. [Save](Save.antt) follows each store
at its field offset, size and alignment. [Tag](Tag.antt) proves the next
store publishes the suspension number as a four-byte integer. A source
return instead writes the terminal number before constructing Ready.
Reading that number makes another poll abort. For a non-linear coroutine
it makes Drop return unit without entering a cleanup arm.

[Restore](Restore.antt) follows the corresponding loads into fresh locals.
The remaining execution tree starts at the body after those loads. Every
restored local, including each flag, has its pre-save value. A pinned
local keeps its address instead of copying the object. [Pin](Pin.antt)
proves address stability across two restores of the same allocation even
when the local tables and memory contents differ.

These results require a valid frame layout, a tag that fits in `u32`
and local types that accept the values. The memory interface must accept
the writes and return the saved bytes at the relevant fields. Other bytes
can change. Each spilled value must round-trip through its layout without
a nondeterministic NaN choice. The proof does not construct the allocation
or derive these memory conditions from the borrow checker.

## Cancellation order

`order.py --kernels` reads the typed bodies of `ownership/partial.rt` and
compares each parked cleanup with a separately written list of live places
and drop witnesses. The child goes first. A live extra goes next. Only
the retained half of the pair remains. Both suspension points are checked
with each value of the flag. Unpolled cancellation instead transfers the
original argument to a temporary for destruction.

[Order](Order.antt) checks that the live places are disjoint, each guard
consumes the correct prefix and the end of the arm leaves nothing due.
Its MIR statement theorem selects the call or skips it given the actual
flag value. The inventory check accepts notes and drops in parked arms.
It rejects unsupported statements and missing or surplus flag snapshots.
It assumes each invoked destructor fulfills its contract. The order check
does not infer the set of owned places or prove that a destructor returns.

[Cancel](Cancel.antt) starts at the generated Drop method. It reads
the physical tag and restores the locals for the selected cleanup.
Tag zero selects the unpolled arm. Each later live tag selects its own
suspension. If the first typed statement drops a place whose root was
kept, [Guard](Guard.antt) shows that the guard reads the corresponding
restored flag, if any. Under the given initialization bit, the remaining
tree either runs the destructor or skips to the same flag updates and
remaining statements. This link covers the first drop. Later decisions
in the inventory check still need a flag snapshot at each statement.

The checker also uses the same consuming transition for finishing a pinned
value and dropping it. `Loans.consumed` recovers the newly stored binding
from the checker's keyed tree. It has a move mark in every branch. On a
reachable branch the same local cannot immediately be dropped again or
borrowed as pinned. A later initialization creates a new obligation.
