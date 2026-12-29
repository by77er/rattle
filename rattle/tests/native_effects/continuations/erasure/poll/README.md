# Executing an emitted await

`Poll.antt` evaluates the MIR that `C.lower_await` emits. Its statements
use the compiler's `C.StateMachine` and the denotation's `run_body`.
The child calls remain visible operations in the denotation tree.
This lets us check both replies without inventing a child implementation.

* `shape` identifies the emitted block using the same storage binding for
  both paths. `first` proves that ordinary execution skips the reloads.
  `landing` and `resumed` identify the resume label and execute its reloads.
* `poll` starts at the machine's actual poll body. It reads the frame tag,
  dispatches to the label, and restores the retained locals and flags.
  It counts one physical read for the tag plus the loads in the restore
  plan. Pinned slots need their address, so they add no load.
* `request` exposes a call with the child and context, followed by the
  exact reply continuation `respond`. `early_method` proves that both
  method references avoid a late table reservation.
* `pending` takes that continuation at Pending, runs the switch, drains
  the planned stores and one tag store, and returns the parent's Pending
  value. Even with an arbitrary suffix, it cannot execute the Ready path.
* `ready` takes the same continuation at Ready, extracts field zero into
  the destination and emits the finish call on the original child.
  `Call.accept` advances a well-typed finish reply into the original suffix.
* `cycle` connects a Pending reply to a fresh invocation. The last
  store publishes the tag in the same snapshot the next poll reads.
  The save plan supplies readability of the retained slots. After as
  many reads as writes, the machine reaches the same child call with
  the original child, every saved value and all retained flags.

## Dispatch inside nested control flow

`Nested.scan` enumerates every accessible label declaration, including
duplicates, and computes its residual code. Both conditional branches,
every switch arm and the default are visited. Resuming inside a block
retains its exit boundary. Resuming inside a loop finishes the interrupted
iteration inside a block and then reinstalls the original loop. MIR does
not allow jumping inside a `with_storage` or `with_witness` statement.

`Nested.equivalent` relates this traversal to the denotation's
`from_label`. Given agreement with the source label inventory,
`Nested.unique` derives the ordinal, range and absence of shadowing
from the compiler's coroutine well-formedness check. `Nested.locate`
ties an indexed declaration to an isolated lowered await. `Nested.poll`
then starts at the actual poll method and reaches the child call with
the enclosing continuations installed. `Nested.propagate` preserves
those continuations across the child and finish calls. `Nested.suspend`
proves that Pending returns to the caller without executing an enclosing
suffix or restarting the loop. `Nested.cycle` connects this return to
the next poll of the same child. After fresh dispatch, it restores the
saved values and reinstalls those same enclosing continuations.

The await checker requires the child to have an address, the result
locals to have none and every addressable in-scope local to be kept.
`Eligible.retained` uses those requirements to show that the child
uses a retained local distinct from both result locals. After restoration,
the child's local index is below the scratch tag.

`nested.rt` has one await in the true branch and two inside a nested
conditional in the false branch. `Sites.antt` checks the quoted
coroutine's well-formedness, exact label inventory, all three
indexed await fragments and their statement checks. `Sites.covered`
also applies the general proof below to this quotation. Producing the
quotation in the frontend is outside the proof. A separate MIR traversal test
checks loop reinstatement under a block and a switch.

## From a source await to a poll arm

For any well-formed typed coroutine with a successful
`C.lower_coroutine`, `Coverage.lowered` proves exact agreement between
the emitted label inventory and source ordinals. For every source await,
it constructs the enclosing suffixes, reload body and storage binding,
and proves the corresponding MIR row is the isolated await fragment
inside that context. `Coverage.poll` uses this result to dispatch to the
child call at the chosen source index. The first await gets state one
because the machine reserves zero for the initial poll.

The proof follows the lowering rules.

* `Clear.simple` proves ordinary statements cannot introduce labels.
  This includes address calculations, intrinsic expansion and calls.
* `CheckedSites.eligible` recovers the scope, target depth and passing
  statement check at any source index, including inside loops and
  switch arms. `Allocated.cycle` uses this to derive child retention.
* `Scope.hidden` rules out a checked await inside a stack allocation.
  Such a local would have to be kept, which the checker disallows.
* `Align.await` proves that lowering one await contributes exactly one
  row. `Align.compose` passes later statements into its continuation.
* `Coverage.body` combines statements, scopes, both branches and all
  switch arms. Cleanup bodies cannot add spurious source awaits.

## A full save and reload in the machine's memory

`Physical.cycle` starts when a child replies Pending. It evaluates the
stores in the enclosing poll, including publication of the state tag.
The parent returns Pending. A fresh poll reads the tag and restores the
saved locals and flags. It reaches the same child with the enclosing
continuations installed. Both prefixes execute exactly one tag access
plus one access per spilled local. Neither changes the world's event
trace. Both update its memory-access history.

* `FrameWorld` maps a frame region to one live, writable block with no
  unmapped holes. Every key checks block provenance, bounds and
  alignment. A store invalidates earlier overlapping keys. The thread
  must have seen previous accesses conflicting with the frame.
  `logged` proves this remains true after each access.
* `Cells.plan` constructs the symbolic writes from the supplied frame
  layout, typed values and disjoint slots. `Cells.ready` derives
  readability using the language's `layout_sound` theorem.
* `Replay.stores` and `Replay.loads` execute the tree's actual requests
  via `RattleMachine.World.perform_plain`. An invalid access, a race,
  or an unexpected operation cannot produce a successful replay.
* `WorldTest.preserved` executes two stores and two loads in a concrete
  stack allocation, including distinct tag and value cells. The other
  tests cover overlap, wrong provenance, misalignment and bounds.

The symbolic and physical bytes differ in one important respect.
`Bytes` is a function on every natural index. For example,
`number_bytes` may produce further digits after byte four of a tag.
A physical four-byte load returns `uninit` at those indices.
`Physical.decode` proves that the padded tag still selects the same
state. The physical theorem never assumes equality outside the
requested byte range.

## Where the poll stores its state

`Allocated.cycle` connects the layout proof to the running poll.
The checked await keeps the child, so `Allocated.layout` can recover
the concrete frame layout from that child's typed location. Given a
suitably aligned allocation for that layout, the proof constructs the
tag address and invokes `Physical.cycle` for the exact frame region.
It reaches the same child on the next poll without an independent
layout witness, tag location or disjointness proof from the caller.

`Slots.physical` supplies two inputs of `Physical.cycle`. It constructs
the tag address and proves every scheduled access is valid and separate
from all later accesses, including the final store to that tag.

* `Placement.placed` identifies field zero as the compiler's `u32` state
  in the single frame variant. It uses the offset that the target layout
  actually chose. Field zero need not start at byte zero.
* `Placement.resolved` recovers the shape from the concrete frame layout.
  The frame hides its niche and retains the aggregate's size and alignment.
* `Geometry.valid` derives alignment and bounds from the usable shape and
  an aligned base in the given block. `Geometry.apart` proves two distinct
  positive-sized fields share no byte and have distinct snapshot keys.
* `Slots.nonzero` shows that `field_for` reserves index zero for the tag.
  `Slots.locate` ties the locations supplied by `Cells.fields` to the same
  shape. `Slots.legal` applies the geometry proof to the whole schedule.
* `WorldTest.narrow` exercises a four-byte access at the start of an
  eight-byte slot at offset eight. Its required alignment divides the
  field alignment.

## Which locals the poll uses

`Allocated.cycle` runs with the same table as the MIR denotation,
`M.local_types m.poll`. `PollTypes.types` recovers it from the
successful lowering. The first two entries are pointers to the frame
and context. Variables, flags, scratch slots and the parent result
follow them. `PollTypes.variable` uses the statement check to find
the child result declaration and prove its local has the erased
source type. `PollTypes.tagged` uses the exact scratch index and the
state's 32-bit bound to prove that both tag writes fit. The parent
result lookup follows from `PollTypes.result`.

## Cancelling instead of polling

`Allocated.cycle` returns two possible continuations from the same
published world. The first polls the child again. For a frame that
permits cancellation, the second enters the destructor. These are
alternative uses of one saved frame. This proof grants no permission
to execute both.

`Cancellation.row` uses checked source numbering to locate the
matching kept variables and cleanup in the destructor table. State
zero belongs to a frame that has never been polled. A suspension at
index `i` selects state `i + 1`. `PollTypes.cancellation` proves that
the destructor has the same local types as the poll. Its extra
non-null local takes the place of the context argument.

`Cancellation.replay` starts at the actual destructor body. It reads
the tag and all spilled fields from the same parked block as a fresh
poll would. It reaches the lowered cleanup for this particular await
with the saved locals and flags restored, preserving the world's
event trace through those loads. `Cancellation.linear` proves that
lowering omits the destructor for a linear frame.

## Which destructors run

`DropCycle.complete` takes the cancellation result from
`Allocated.cycle` and follows the remaining denotation through a
sequence of drops. It observes each requested callee, pointer argument
and unit result type, supplies a normal unit reply, and requires the
destructor to return unit after the last call.

Consider the two suspension points in [partial.rt](../ownership/partial.rt).
An optional mark was initialized only on one branch. The parent moved
one field of a pair into a child, retaining the other. The first child
occupies variable 12, the second variable 19. Each cancellation starts
by dropping the live child. Local 24 tells it whether the optional
mark is present.

| Suspension | Local 24 | Calls in order |
| --- | --- | --- |
| First | false | Child 12, retained field |
| First | true | Child 12, optional mark, retained field |
| Second | false | Child 19, retained field |
| Second | true | Child 19, optional mark, retained field |

`DropCases.first` and `second` check these choices against the typed
quotation. They derive the static address expressions, including the
projection of field one. The runtime conditions are the restored bit
value, address evaluation, non-null pointer fit and method resolution
for each enabled call. A skipped drop needs no such call evidence.

* `DropHead.first` isolates the initial guard when the rest of the
  cleanup is arbitrary. It takes a correspondence between the saved
  flag, if any, and the specified initialization bit.
* For a full chain, `DropReady.start` derives boolean flag values from
  the restored cells. `DropStore.clears` executes the flag stores
  whether the drop runs or is skipped. `DropRefresh.refresh` proves
  a `finds` note recomputes the same retained frame address.
* `DropChain.run` follows the actual assignments, conditionals, calls
  and reply continuations. `DropChain.ordered` relates the resulting
  calls to source order using the flag snapshot at each instruction.
* `DropOnce.once` proves that **no two emitted calls in a chain use
  the same guard slot**. The cursor and unit scratch locals cannot
  overwrite the bit. `DropCases.repeated` checks that retesting the
  optional mark after a different destructor still skips it.

## Cancelling the child

Both child slots contain `release`. This coroutine moved the original
mark from parameter 0 into variable 2. Those two names share a frame
slot. At its only suspension it retains variables 1, 2 and 5.

`Child.stored` gets the mark pointer and its non-null check from the
middle saved cell. Given a frame shape fitting the child slot and
a nonempty mark, `Child.exclusive` transfers the parent's receiver
separation to the mark stored inside its child. `Child.descend` takes
the first call in either parent trace, starts the child's emitted drop
with that receiver, replays its world reads and observes one mark call.
It checks that a unit reply returns unit from the child. The parent
then continues on its original conditional path.

The child frame sits inside the parent allocation. The parent writes
its own tag **after** the child returns Pending. Comparing the whole
allocation with the child's earlier publication would fail even if
the child stayed untouched.

* `ParkedRegion.selected` identifies the retained child cell. An
  in-frame child has no spill payload. `intact` uses the legal save
  schedule to show that every positive-width read inside that cell
  misses all stores, including the tag. Empty reads inspect no bytes.
* `Physical.publish` accepts any accurate starting snapshot.
  `Overlay.parked` starts it with the child's saved fields and tag.
  The resulting world equals the world produced by the ordinary
  Pending path because both evaluate the same MIR requests from the
  same initial world. `ParkedRegion.recover` recovers the child's
  snapshot and conflict history from that world.
* `Replay.reload` and `DropCycle.complete` prove that restoration
  leaves memory unchanged even as the history grows. `Overlay.handoff`
  restricts the parent's history guarantee to the child's range.
  `Child.cancel` uses that snapshot to select and execute the child's
  cancellation arm.

## What a mark does

The marks all point to one log. Their own storage must stay separate
even though each destructor updates that same log.

* `DropBounds.protected` proves disjoint byte ranges and unequal
  addresses for the child, the retained tuple field and, when present,
  the optional mark. `DropSlots.pair` gets separation of the containing
  slots from the legal physical schedule. `subfield` uses the actual
  tuple layout to bound the retained field. The proof requires the
  restored frame pointers, the address evaluations from `DropCases`,
  a tuple shape fitting its slot and a nonempty second field.
* `Mark.execute` runs the lowered `Mark::drop` body with a readable
  receiver. It loads the log pointer twice, calls `get`, multiplies
  the reply by ten, reads the digit and adds it, then calls `set` on
  the same pointer with that sum. It returns unit on a unit reply.
  The proof requires typed replies and a stable receiver snapshot.
* `Cell.get` and `Cell.replace` run the helpers at a typed cell
  location. Both read the old value. Given a valid write, `replace`
  stores the new value and returns the old one. `Digits.result` runs
  the binary helper, and `Digits.paths` checks every decimal step
  used by the fixture against saturating u32 arithmetic.
* `Setter.sequence` follows `Cell::set` through a stack allocation,
  the `replace` call, a store of its old-value reply, a drop of that
  slot and the matching free. A unit reply and successful free produce
  unit. The same layout determines allocation, store and free.
  `Cell.again` derives the next getter's result from the replacement
  bytes if cleanup leaves that location intact.
* The application verdict checks in `MarkLookup.antt` tie the poll
  and destructor quotations to linked functions. They resolve
  witness 8 in the parent drop to the child's drop, and witnesses 9
  in the parent and 6 in the child to the same `Mark::drop`. They
  check the linked bodies of both arithmetic functions and all three
  cell helpers, including the `set` wrapper. In that wrapper's context
  the old value is a u32. Its drop resolves within the depth limit
  to the unit-return body executed by `Setter.trivial`.

## Following the calls in one machine execution

On the second suspension with the optional mark present, the first
two marks append 1 and 4. The optional mark should then turn 14 into
143. `MarkRun.verified` checks this third step on the linked program.

The starting world has a mark at address 4096 with digit 3 at offset
eight, a log at 8192 containing 14 and an empty access history. Both
parent and child lookup resolve to the checked destructor. The proof
starts at entry to that destructor with the specified receiver.
It leaves the caller stack unchanged on return.

| Linked body | What the machine does |
| --- | --- |
| `Mark::drop` | Loads the shared log pointer twice. |
| `Cell::get` | Loads 14 from the cell. |
| `saturating_mul` | Returns 140. |
| `Mark::drop` | Loads digit 3 from the receiver. |
| `saturating_add` | Returns 143. |
| `Cell::set` | Allocates four bytes at 12288. |
| `Cell::replace` | Reads 14, writes 143, returns 14. |
| `Cell::set` | Stores 14 in the temporary. |
| u32 drop | Returns unit. |
| `Cell::set` | Frees the temporary and returns unit. |

`CallTree.expand` fills all six helper calls with executions of
their linked bodies. `World.replay` checks the nine memory operations
against `perform_plain`, including the access history.
`Execution.schedule` combines the two into machine steps. A final
read of the cell decodes to 143, the temporary is dead and the
external trace is empty. The theorem does not start from `main` or
show that the caller constructs these particular blocks.

## Proof boundary

The structural proof starts at a well-formed typed coroutine and
successful lowering. The physical proof still needs an allocated frame,
a base pointer with the right block provenance and alignment, and a
concrete frame type resolving to the emitted definition. The state
must fit in 32 bits. The concrete parent poll type must resolve.
The child and parent Pending values must encode at their respective
erased types. The proof derives the corresponding MIR local checks.

`Cells.fields` supplies each retained local's typed location and value.
The values must be available after the child reply. Spills must encode
successfully without a NaN choice. `Slots.compatible` requires each
active access to fit within its field, require alignment dividing that
field's alignment, have positive size and use a distinct field index.
Shared slots can appear in different suspensions. Two simultaneous
occupants are excluded. The geometry argument does not cover zero-sized
fields, which can share an address. Resident slots retain addresses
without inspecting their payloads.

From the parent's publication to its next poll or cancellation, the
containing block must remain identical. Other blocks and event history
may change. The polling thread must again have seen all conflicting
accesses to this frame region. For nesting, the child's earlier
snapshot must already be accurate in the resident child slot when the
parent starts its stores. The proof admits those stores within the same
block. Other same-block activity and unsynchronized handoff remain
outside the proof.

The poll proof stops at the next child call. Child method lookup,
depth and response are supplied at call boundaries. Ready requires
distinct locals where an overwrite would destroy a needed value.

The machine replay ends at cleanup entry. The chain theorem continues
in the MIR denotation with retained roots, directly addressable drops,
inert notes and refreshes of retained frame variables. It assumes
valid addresses, resolved callees within the depth limit, and normal
unit replies. The generic setter and helper proofs require a fresh
pointer, a valid scratch write and preservation of the log across
cleanup. The linked machine proof discharges these premises for one
concrete mark invocation. The separate application replay below
executes the destructor on all eight fixture paths. Deriving the
generic setter premises for arbitrary reachable frames remains open.
The child replay requires the publication, address and argument
premises above. It does not derive them by running `release` to Pending.
The guard-slot result leaves duplicate unguarded calls, general
aliasing outside the three receiver ranges, arbitrary cleanup control flow,
exclusive consumption of the frame and exactly-once destruction
across callers as separate obligations. A proof that all reachable
states satisfy the premises remains open.

## Where the release requests go

The linked program in [partial.rt](../ownership/partial.rt) exercises
the same two awaits with and without an optional guard. It starts
with two marks, 1 and 2. The first release takes mark 1. If it finishes,
the parent installs mark 4 and asks for a second release. Every drop
appends its digit to a shared decimal log.

[C1Release](C1Release.antt) models each release as a typed C1 operation
with a unit reply. Resumption increments the caller's scratch byte.
The handler writes the child's mark before replying. On refusal C1
drains the child and then the enclosing guards. Before any poll, only
the original pair exists and no operation has been published.

| Parent polls | Result | Release entries | Replies | Log without mark 3 | Log with mark 3 |
| --- | --- | --- | --- | --- | --- |
| 0 | Cancel before polling | 0 | 0 | 12 | 12 |
| 1 | Cancel during first release | 1 | 0 | 12 | 132 |
| 2 | Cancel during second release | 2 | 1 | 142 | 1432 |
| 3 | Return 2 | 2 | 2 | 142 | 1432 |

The last two rows leave identical logs. [Agreement](Agreement.antt)
checks which child replied, when the driver read the log and whether
the scratch byte returned. It compares the actual arguments and results
of all eight calls to `run` in one linked execution. Its charge counts
the ten releases entered, including the four that never returned.
`Agreement.preserves` checks the publication count for every C1 prefix
under this projection.

[InputSchedule](InputSchedule.antt) reads the launch arguments from
the typed body of `main`, the initial `YieldOnce` bit from `release`
and the updated bit from `YieldOnce::poll`. Stepping the resulting
scheduler determines which operation can reply at each budget.
[InputLink](InputLink.antt) checks these lowerings, the bodies of
`Mark::drop`, `YieldOnce::finish`, `run` and `drive` against the linked
functions. It compares each derived C1 result, including its entire
event list, with the result used by the driver proof.

[InputBindings](InputBindings.antt) checks all eight user-defined
bodies, including `exchange`. It walks both branches, all switch arms,
loops and cancellation subtrees. It compares the source positions and
arguments of 27 calls, three awaits and 14 drops. Each await's
cancellation drops must appear inside its own subtree. The inventory
also checks the source locations, type indices, pin bits and storage
of 39 named variables or stack and frame slots. This catches changes
that leave the executable alone, such as pointing the last launch at
an earlier call with an equally long spelling. The walk checks this
inventory in written order. Execution order comes from the linked
thread and memory proofs.

[InputGrammar](InputGrammar.antt) regenerates the source from the bits,
arguments and predicted results. It uses fixed fragments for the rest
of the program and requires byte equality, so even a change to a comment
requires updating the grammar. The schedule assumes the closed
two-await grammar. This check leaves general frontend correctness and
the mapping of arbitrary functions to C1 operations open.
The driver immediately polls again when its budget permits. A refusal
corresponds to an outstanding operation
followed by unwinding without a reply. There is no separate cancellation
instruction. The projection rejects external wakes and relays, which
do not occur here. The machine proof covers one legal placement, finite
schedules through completion or cancellation, and these initialized
guards. It leaves other schedulers, divergent paths and arbitrary
source transformations open.

## Recheck

From the Rattle project root, run the application comparison with
`python3 -B tests/native_effects/continuations/erasure/ownership/linked.py --agreement`.
Add `--kernels` for independent replay. The command requires the same
compiler and standard library artifacts as the linked driver test.

For a quicker check of the schedule and exact source without linking, run
`python3 -B tests/native_effects/continuations/erasure/ownership/source_schedule.py`
with the typed quotation tool available. This rejects twelve source
changes and fourteen independent changes to the typed input. They
include skipping a poll, releasing the wrong mark, starting with a
ready child, reusing a stale call location and changing the receiver
of a cancellation drop. The final check
restores the original inputs.

From this directory run `python3 -B check_poll.py --kernels --fixture`.
Set `ANTT`, `ANTT_CORE` and `TYPED_QUOTE` to override the local binaries.
The fixtures use the typed body quotation tool with `--stack` support
and the core interfaces.
Omit `--fixture` to check just the general proofs and MIR controls.

The script uses the parent erasure project's compiler specification
slice, an empty temporary cache and both independent kernels. Seventy-two
negative controls include dropping reloads, passing the frame as
context, losing an enclosing continuation, omitting loop reinstatement,
forgetting the initial label, hiding a stack local, accepting a duplicate
label, substituting a different child and dropping a physical reload.
The layout controls change the tag type, expose the niche, reuse a
field index, remove the reserved slot or substitute alignment for size.
The allocation controls select the destination instead of the retained
child, shrink the frame region, move the base or weaken slot alignment.
Other controls forget scope locals, the loop's new target or a pointer
parameter, shift scratch or result indices, or swap the child reply
with the destination. Cancellation controls reverse the linear
condition, select state zero, substitute the initial cleanup, skip physical
loads or reuse the pre-publication world. Chain controls change the
guard decision, clear value, reply environment, reloaded state,
protected slot or observed calls. The fixture controls select the wrong
child, ignore the optional mark, permit a repeated drop or select
the wrong slot. They also substitute the log for the digit, write
the old value, miscompute the last digit or return the new value
from `replace`. Setter controls skip the old-value write, substitute
the cell as drop or free target, or read the pre-write snapshot.
Child controls retain the moved parameter, pass the whole child
instead of its mark or resume the parent in place of the child's
continuation. The shared-block controls give a resident slot a spill
payload, skip the byte-preservation proof, discard the child snapshot
or use the tag address as the frame base. Each must fail in the named
theorem.

For linked lookup run the following from the Rattle project directory.

```sh
python3 -B tests/native_effects/continuations/erasure/poll/check_mark.py
```

This uses the same native compiler, core caches and Linux logic as
`ownership/linked.py`. Pass an existing `partial.rt` application
theorem as a positional argument to reuse it. The command checks
the linked lookup and machine proofs, runs all eight cases in the
executable, then rejects four altered claims about the receiver,
replacement reply, old-value drop pointer and final log.
The poll evidence covers the standalone proofs. Replaying the
native verdict in both kernels requires a separate
`check_mark.py --kernels` run.
