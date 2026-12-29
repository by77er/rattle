# Cancellation after a partial move

Run from the Rattle workspace with the [quotation reader](../quote/README.md),
`build/effects`, the core interfaces and theorem, and the checked Linux logic.

```sh
python3 -B tests/native_effects/continuations/erasure/ownership/exercise.py
```

In `partial.rt`, dropping a mark appends its digit to a log. The parent
transfers mark 1 from a pair into a child and retains mark 2. It initializes
mark 3 only if requested. When the first child completes, the parent reuses
its frame slot for a second child with mark 4. Each child borrows the same
parent local exclusively, suspends once, then increments it on completion.

The driver samples the log before releasing the task and again afterwards.
A poll budget of zero drops the initial pair before the parent body runs.
With one poll, the same final log of 12 can instead arise from cancelling
the child and then dropping the remaining field.

| Polls | Driver result | Without mark 3, before → after | With mark 3, before → after |
| --- | --- | --- | --- |
| 0 | None | 0 → 12 | 0 → 12 |
| 1 | None | 0 → 12 | 0 → 132 |
| 2 | None | 1 → 142 | 1 → 1432 |
| 3 | Some(2) | 142 → 142 | 1432 → 1432 |

The test checks the compiler rejects moving a pinned task, writing through
the parent while its local is lent, reusing the moved field and consuming
a possibly uninitialized mark. It also checks the typed frame layout, links
the quoted lowering to the application verdict and runs all eight cases.
Four changed cleanup bodies still lower but must fail comparison with the
original linked methods. They drop the moved field, duplicate a drop, omit
the conditional drop or reverse two drops.

The [linked machine replay](#replaying-the-complete-driver) checks
how all eight calls run in sequence, from the loaded image through
the return from `main`. It also isolates the writes to the log.

## What remains to prove

In `compiler/body/specs/Coroutines.antt`, `save` leaves an `InFrame` local
in place and `restore` recovers its address. Both resumption and cancellation
restore flags with the kept locals. `cancel_from` selects the cleanup for
the parked state. `Moves.fills` and `Moves.empties` describe flag updates.
In `Lowering.antt`, `if_full` guards the conditional drop.

The linked comparison checks the generated instructions. A proof of their
execution must relate each flag to initialization and track ownership of
individual fields through the transfer. The parent address must stay stable
while the child holds its loan. Completion or cancellation must consume that
child once and end the loan before reuse. After completion the frame must
owe no further drops. The eight traces exercise these obligations without
proving them for arbitrary executions.

## Checked drop guards

```sh
python3 -B tests/native_effects/continuations/erasure/ownership/flags.py --kernels
```

`Flags.selects` identifies the flag variable at each position in the
compiler's flag table. `kept` shows that suspension selects it exactly when
the corresponding root is kept. `row_guard` uses the declarative body
well-formedness check to identify the unique MIR guard. `execute` interprets
the emitted guard with the actual MIR denotation. A true flag runs the
drop body and sequences its control flow into the remaining code. A false
flag goes directly to the remaining code.

`partial` proves a separate rule for a flagged direct field of a local.
Writing the whole selects the field for initialization. Moving a sibling
leaves its flag alone. Moving or dropping the field selects it for clearing.
In this fixture only `extra` needs a flag. The pair's split is known at
compile time. The check establishes coroutine well-formedness for both
quoted bodies and checks that the flag for `extra` is kept at both awaits
and tested by the guard. It also rejects four altered theorem statements.

## Following a flag through suspension

```sh
python3 -B tests/native_effects/continuations/erasure/ownership/flags.py --history --kernels
```

`History.schedule` and `declare` recover the order of the flag updates from
the actual lowering. For example, an owning borrow clears the flag before
the transfer. An await clears its future's flags only after the polling
code falls through. Returning pending leaves that update for later.

`writes` interprets the emitted assignments. Starting at scope entry,
`scope` and `path` prove the bit matches the initialization state computed
from a sequence of executed flag updates. The reserved local can have any
prior value. `across` uses `Save.roundtrip` to carry the bit into a fresh
invocation when the root is kept. `cancel` evaluates a guarded drop directly
after the loads. For cleanup that first drops a child, `prefix` accommodates
intervening updates and calls before the guard.

These proofs take an executed sequence as input. Every update must match
the compiler's emitted code and be well typed. Other instructions must
preserve the reserved flag local, and the save and restore require valid
frame storage. Deriving this sequence and those premises for every execution
of a linked program remains open. The history check adds eight mutations.

## Where the live inventory comes from

```sh
python3 -B tests/native_effects/continuations/erasure/ownership/planner.py --kernels
```

The elaborator discards its drop plan before publishing a typed body.
`planner.py` builds a temporary quotation reader with a diagnostic copy of
`compiler/elaborate/src`. It requires the compiler and library objects,
interfaces, exports and image under `bazel-bin`. Set `RATTLE_BOOTSTRAP`
to override `build/rattle`. If that binary needs older library interfaces,
`--stdlib DIR` selects a flat directory of its matching library interfaces
and exports. `TYPED_QUOTE` selects the ordinary reader for comparison.
The test rejects a change in the ordinary typed listing.

The diagnostic copy records each part seen by `Flow.release` on the final
analysis pass. Empty parts are excluded. Full parts are due unconditionally.
For a part that can be either, the test checks both flag values.
`Plan.mark_drops` supplies the witness. The emitter supplies the translation
from draft places and witnesses to typed IDs and the boundaries of each
parked arm. The test checks the resulting order against the typed drops
before generating proofs. It rejects a parked live release without a witness.

`Order.exact` checks consumption and separation for each resulting list.
The two children of the pair in `partial.rt` reach one release, where the
moved field is already empty. In `correspondence/layout.rt`, the guard
may have been consumed before suspension. The linear coroutine has no
parked destructor and is excluded from the seven cancellable inventories.

This comparison does not rely on the handwritten lists in `order.py`.
The diagnostic trace and its mapping into typed IDs are test inputs. The
kernels check the resulting lists against quoted arms. They do not prove
that the elaborator classified every part correctly, or that every flag
valuation is reachable. Relating that classification to all executed
histories still requires a proof.

## From a branch decision to the parked inventory

```sh
python3 -B tests/native_effects/continuations/erasure/ownership/planner.py --histories --kernels
```

`Route.park` follows the quoted body up to a chosen pending state. Supply
one Boolean per branch on the path. Every prior await completes. The
selected await leaves its future live. The checker requires the exact
kept list and cancellation body at the corresponding compiler site.
The interpreter rejects missing or surplus choices and unsupported
control flow, including loops and switches.

For each of the seven planned inventories the checker replays the
compiler's `Moves` predicates on the selected path. It checks each
destruction decision against that place's initialization after all earlier
drops. Both possible entry bits must yield the same result. In `partial.rt`
installing the optional mark enables its drop. The first pair field stays
empty after transfer, and the first future becomes empty only when the
first await completes. In `layout.rt` choosing to skip consumes the guard
before the await. Six extra mutations change a branch, pending site, moved
field or expected future state.

`Route.flag` proves that a valid MIR flag history with this phase sequence
produces the predicted bit. `Route.declared` allows an arbitrary reserved
local at the declaring scope. The path calculation assumes successful
fall-through to the chosen await. It leaves open which choices a linked
execution takes, whether it emits this history with the required typing
and preservation facts, and how to justify the move analyzer for arbitrary
programs.

[Both kernels](route-evidence.txt) checked 9,812 items. All 22 selected
statements reported no axioms. All 16 mutations failed, including the
six path checks.

## Through the child destructor

The same `--histories` command also checks the cancellation prefix. In
`partial.rt`, a suspended child must be destroyed before the optional
mark. The caller has saved a flag saying whether that mark was installed.
The remaining question is whether the call to the child's destructor
could change the flag before the caller reads it.

`Guard.prefix` handles sequences of MIR assignments and calls whose
destination locals differ from the flag. Its statement compares two
continuations that agree on normal returns with the original flag.
Running either continuation after the prefix yields equal operation trees.
The argument preserves memory effects, faults, table reservations and
calls. It allows arbitrary answers to a call. A callee cannot assign a
local of its caller, and the proof checks where the caller places the
answer.

`Guard.specialize` checks the entire lowered arm against its decomposition
into the prefix, test, exact destructor call, flag clear and remaining
code. The three single-flag arms in these fixtures have that shape.
`Guard.cancel` connects a selected typed path to its saved and restored
flag. It then proves that running the actual arm with any suffix yields
the same tree as keeping the prefix, choosing the destructor directly
from the predicted bit and running the clear and suffix. This covers
both decisions in each arm. The child call stays in the tree even when
the optional destructor is skipped.

No preservation premise is needed between the restored flag and the
guard in these arms. The proof still needs a valid history up to Pending,
the save and restore premises, and the branch and suspension choices.
It does not establish the behavior of destructor implementations or
cover arbitrary control flow in a cleanup prefix.

[Both kernels](guard-evidence.txt) checked 9,921 items in the combined
run. All 38 selected statements reported no axioms. The run rejected 21
mutations. The five new ones remove a destination check on an assignment
or call, discard the child prefix, force the call, or force the skip.

## From input to the child's poll result

`Upstream.antt` takes a direct route through the emitted MIR. The earlier
history lemmas still apply to supplied phase sequences. For these three
arms the new proof derives the bit from execution without assuming
`History.valid`, a list of flag writes or an initial flag value.

The fresh entry starts with the body after argument setup. In `exchange`
the caller supplies the Boolean `install` in its parameter local. In
`conditional` the parameter is `skip`. The proof checks both choices.
It follows the actual branch to the last assignment of the flag, then
checks the instructions up to the switch on the selected child's poll
result. A type error on assignment faults before it can reach the switch.
An earlier child returning Pending terminates that poll invocation. Only
Ready can continue to the second site in the same invocation.

The statement is an equality of operation trees. Replacing the remainder
of the poll at the switch with any continuation that agrees on locals
with the predicted bit leaves the tree unchanged. This keeps the earlier
calls, stores, faults and possible divergence. It makes no claim that a
particular input must reach a particular suspension.

The continuation also receives a proof for saving and restoring the flag.
`Upstream.binding` derives the matching save and load fragments from the
compiler's cancellation code for that site. Given the runtime frame and
storage conditions, the saved bit reaches a fresh invocation. It can
specialize the guarded destructor after dropping the child, or start a
new poll at the resume label. The resumed cases check the compiler's
label lookup and load prefix, then preserve the restored bit through
the next child poll. The eight cases include both input values at each
of the three labels and resuming the first child before reaching the
second child.

The proof covers the quoted bodies of `partial.rt` and `layout.rt`.
Initial argument setup, selection of the entry label by the linked
machine and the runtime storage conditions remain separate obligations.
It does not infer a general rule for loops or arbitrary handler bodies.

[Both kernels](upstream-evidence.txt) checked 10,102 items. All 68
selected statements reported no axioms. The 28 rejected mutations
include wrong input locals, reversed predictions, a stale flag at
the second poll, a missing state and an incorrect resume path.

## Entering the emitted machine

`Physical.antt` extends the same `--histories` check to the constructor,
poll and drop methods returned by `lower_coroutine`. The previous proof
started at the lowered body. This check starts the poll and destructor
at the actual instruction that loads the frame tag.

For the initial poll, `Physical.launch` checks the capture against the
parameter's type and its assigned frame field. It evaluates the emitted
constructor with `run_function`. For typed arguments, successful operand
reads and a well-typed aggregate, the constructor returns the frame with
tag zero and the supplied Boolean in the expected field. The storage
premise connects that field to the value readable from the frame.
The proof derives the value of the restored parameter local from that
read. It does not take the parameter local as input.

For each resume label the checker evaluates the actual dispatcher on
its stored tag and requires that the selected row begin with the same
restore code used by cancellation. It checks the entire continuation,
including the next poll and its suffix. `Physical.resume` follows the
reads into the prior result about the restored flag. The method's own
local type table supplies the type of the tag destination.

`Physical.cancel` follows the corresponding nonzero tag through the
emitted destructor and its loads. If the frame retains the values at
the child switch, the caller's optional destructor runs exactly when
predicted. The child call, flag clear, remaining cleanup and final return
remain in the resulting operation tree.

The fixture check uses direct evaluation of these finite dispatch tables.
It covers both input values, including a resume at the first label followed
by the second suspension. It assumes the runtime frame location, readable
tag and matching stored field values. The proof concerns the MIR methods
returned by lowering. Machine-code linking and establishing the physical
storage assumptions in a concrete world require separate evidence.

[Both kernels](physical-evidence.txt) checked 11,101 items. The 101
selected statements reported no axioms. All 32 mutations failed. The
four new checks reject a non-Boolean capture, a local absent from the
restore list, a resume tag used for initial entry and a missing program
after the loads.

## Reading a parked frame in the machine world

`Parked.cycle` checks two possible next operations on the same published
frame. It starts when the child reports Pending and takes the flag fact
from `Upstream.carries` at that switch. It executes the emitted stores
in Rattle's memory model and derives the tag and field reads from them.
Reading a field pads the bytes outside its extent with uninitialized
bytes. `Cancel.drop_as` accepts the decoded tag so that the proof never
requires two byte functions to agree outside the extent of a load.

A fresh poll reaches the same child with the original future and flag.
Alternatively, the emitted destructor reaches the cleanup specialized to
that flag. Both preserve ownership of the region through these loads
and leave the external trace unchanged. These are alternative executions
from one parked world. Neither executes the remaining child or cleanup calls.

The check requires a live writable region, matching field layouts,
nonoverlapping valid cells, locals available for saving and a safe
access history. The frame block must remain unchanged while parked.
The result applies at the three guarded sites for both input values.

[Both kernels](world-evidence.txt) checked 12,973 items. All 112 selected
statements reported no axioms. The 34 rejected mutations include forcing
the restored poll flag to true and skipping all destructor loads.

## Placing the constructor result before the first poll

`Install.launch` follows the value returned by the constructor into one
aggregate store. It then runs the first poll's tag and parameter loads
on the resulting world. A caller supplies the encoded aggregate. The
proof checks the type against that encoding, derives the tag address
from the emitted frame and proves that the restored Boolean is the
original constructor argument. It requires no separate claim about
the bytes at that address.

`Slice.project_frame` extracts each field's encoding from the aggregate.
It uses layout disjointness to show why writes to other fields and
the representation tag preserve that encoding. `Slice.place` proves
that the machine store justifies reads from aligned subranges of the
frame. The first poll decodes those reads with padding outside each
field. Its resulting tree retains the entire prefix through the
guarded switch, including calls and possible faults.

The proof assumes successful constructor operand reads, matching
declarations, a concrete frame instance and encoding, and an aligned
writable allocation. The input fields in these two fixtures have
positive size and are restored by value. Each still requires the
compiler's field and local typing facts. As with the parked case, the
block must stay unchanged and the access history must be safe until the
poll. This proves a store of the constructor result at the chosen base.
Following a particular caller through allocation and movement to that
base requires a separate proof.

[Both kernels](launch-evidence.txt) checked 13,120 items with no axioms
reported for any of the 128 selected statements. The 36 rejected
mutations include a zero-byte store and forcing the first restored
Boolean to true.

## Following the caller's stack allocation

In `partial.rt`, `run` passes the value returned by `exchange` to `drive`.
`drive` puts the future on the stack before borrowing it for the first
poll. The same `--histories` check now quotes and lowers both ordinary
functions. There are four cases for the two choices at the two sites
in `exchange`. The separate `layout.rt` fixture has no such caller.

`Handoff.handoff` starts at the constructor call in the lowered `run`
body. It checks the call arguments, accepts the returned value in local
13, evaluates the intervening borrow of the log and proves that the
next call supplies the same value as argument zero of `drive`. It also
checks the concrete frame type passed to the generic function.

`Transfer.launch` uses the constructor result in that argument position.
`Caller.request` and `Caller.transfer` inspect the first two requests of
the lowered `drive` function. The machine allocates storage of the frame's
size and alignment, then stores the aggregate through the returned
pointer. `Allocate.allocate` derives the new block ID, live writable
storage and access history from the machine operation. The proof keeps
the remainder of the driver and the eventual stack free in the
continuation.

The allocation requires a legal address choice and a prior history
that names only existing block IDs. There is no guarantee that address
space will always be available. The call-site proof assumes the locals
at that site and matching types and witnesses. Placement uses a frame
without NaN choices and the same parameter layout conditions as above.
The [initial caller check](caller-evidence.txt) stopped after the store.

## From the stored frame to the first poll

The driver allocates a second stack slot for the task context. A write
to that slot must leave the original future intact. `Task.prepare`
proves that the allocation, static waker lookup and context store in
`perform_plain` preserve the frame bytes and the right to read them.
`Waker.noop` and `Waker.construct` evaluate the helpers that supply
the pointer and context value used in those operations.

`Driver.through` follows the actual operation tree of the driver from
the frame store to the first poll request. `Reach.bind` carries this
finite prefix through the enclosing blocks, loop and storage scopes.
For each positive budget in the fixture (1, 2 or 3), the loop takes
the polling branch. `First.apply` connects its two pointer arguments
and the resulting memory to the tag and parameter reads in
`Transfer.launch`. This step no longer assumes that the frame survived
context setup unchanged.

The proof starts with the locals at the constructor call in `run`.
It requires a legal second allocation, the static waker in memory,
valid pointer and layout information and matching call contexts and
types. It stops at the first poll entry. The zero-budget branch, later
iterations and whole-machine scheduling remain outside this proof.

[Both kernels](first-evidence.txt) checked 13,372 items. All 159
selected statements reported no axioms. All 43 mutations failed,
including changing the loop threshold, the context write and the
method index of the poll call.

## Looking up the callees in the linked program

Run the separate linked check with the same environment as the planner.

```sh
python3 -B tests/native_effects/continuations/erasure/ownership/linked.py --kernels
```

`Methods.antt` reads the program from the application verdict. It checks
the lowered bodies of `run`, `drive`, the `exchange` constructor and
its poll method, plus the helper instructions used in the waker proofs.
`context_of` and `read_callee` instantiate the generic call to `drive`
and resolve its method call to that same poll ID. These checks identify
the functions independently of the conditional execution proof above.
They do not construct its starting world or derive all typing premises.

[Both kernels](linked-evidence.txt) checked 799,019 items. The application
theorem and the six lookup statements reported no axioms. The executable
passed all eight completion and cancellation cases. The verdict uses
`--untracked`, so the test checks these lookup statements against the
compiled program without establishing a source-level contract for the log.

## A concrete first poll

Add `--boot` to the linked check to instantiate the previous argument
for `run(true, 1)`. The `start` theorem in `Boot.antt` supplies a legal
initial image for the linked application, including the static waker. In that image the
example calls `run` directly. Its log, frame and task context use stack
addresses 1,048,576, 2,097,152 and 3,145,728 respectively.

`Prefix.storage` evaluates the start of a function under stack storage
while keeping the rest in its continuation. `launch` checks the first
five operations of `run`, ending at the call to `drive`. `made_log`
and `made_frame` derive the two helper replies from the linked functions.
`handed` and `entered` check the real log and frame stores, the live
frame owner, the context setup and the invocation of the poll method.
`lookups` checks every concrete function and call context used here.

This is a witness for one placement at a fresh entry to `run`. It does
not derive that entry from the preceding calls in `main` or assume the
poll must return any particular value.

## Replaying the complete driver

```sh
python3 -B tests/native_effects/continuations/erasure/ownership/linked.py --driver --kernels
```

The first poll is only part of the story. A driver can drop the future
without polling it, stop after a pending reply, or poll again until it
gets an answer. The driver check includes the boot check above and
follows each of those paths through the calls and memory operations
of the linked application.

`Search.run` proposes a call tree by evaluating the linked bodies with
a depth budget of 32 and up to four trips through each loop. An exhausted
budget fails the search. These bounds belong to this test. They impose
no restriction on compiled programs.

`Turn` uses the actual loop denotation. On each back edge, it records
the singleton choice that separates two iterations. `TurnsLinked`
checks the proposed calls against the linked functions, checks the
replies recursively and turns each choice into a thread step.
`CheckedWorld` independently replays the memory operations against
the machine, checking their replies and the resulting world.

`DriverMachine.cases` starts each of the eight cases separately with a
live caller's log. It checks the schedule through the return from
`drive`, keeping the caller stack intact. `Writes` observes every
`Mark::drop` entry and every store overlapping that log.
`PhysicalCases` reads the final value from memory.

`EntryThread.execution` starts at the linked `main` instead. All eight
calls now share one execution, with the effects of each cleanup still
present when the next case begins. `MainWrites.exact` checks the order
of the polls, replies, drops and log writes. The parent polls 12 times
and gets 10 pending replies. It creates 10 release futures, polls them
16 times and sees six complete. The other four are cancelled. The
trace contains 23 mark drops and 23 corresponding log writes.

The result is a `MayEnd` proof for this linked program with return code
zero and an empty platform trace. It supplies one legal placement of
statics and stack allocations. It neither quantifies over every placement
nor proves that arbitrary transformations preserve ownership.

## Inspecting the frame at destruction

```sh
python3 -B tests/native_effects/continuations/erasure/ownership/linked.py --arms --agreement --kernels
```

`--arms` includes the driver check. For each isolated call to `drive`,
`Arms.reachable` splits the actual trace at entry to the parent's drop
method. The prefix runs from the caller's memory to a world with a live,
writable frame. The suffix starts in that same world and reaches the
original final memory and history. The proof derives `FrameWorld.Owns`
for the full 120-byte allocation, including visibility of prior accesses
and an accurate snapshot of its contents.

The state tag at that point counts visits to the parent poll method.
Zero selects unpolled cleanup and three selects the completed state.
For tags one and two the checked frame layout gives the following offsets.

| Field | Byte offset | First suspension | Second suspension |
|---|---:|---|---|
| Scratch | 49 | 0 | 1 |
| Drop flag for the extra mark | 72 | `install` | `install` |
| Child state | 80 | 1 | 1 |
| Child's saved loan | 104 | Pointer to scratch | Pointer to scratch |

`Arms.borrows` finds the unique borrows in the typed history. The saved
pointer decodes with the parent's block provenance. `Route.tracks` checks
the flag against the compiler's move rules and establishes that the
first mark has left the pair while the second is still live. The two
children use the same storage. By the second suspension the first child
has been consumed.

`Arms.accesses` checks every physical load and store overlapping scratch
or the flag, interleaved with the poll and drop receivers and the child
constructor arguments. An intervening write of the same value would
also fail this check. These facts apply to the eight isolated schedules.
They do not establish the borrow checker's abstract loan environment
for arbitrary programs or placements.

[Both kernels](driver-evidence.txt) checked 801,832 items at `ae645a000`.
All 91 selected statements reported no axioms. This combined check
includes the 24 boot claims, the complete driver, the source schedule,
the C1 comparison and the frame cuts. It supersedes the separate boot
replay because the combined project checks those same claims against
the same program. The later `--derivation` and `--visits` additions
have separate evidence below.

## Inspecting the checker's loan state

```sh
python3 -B tests/native_effects/continuations/erasure/ownership/linked.py --arms --agreement --derivation
python3 -B tests/native_effects/continuations/erasure/ownership/derivation.py --kernels
```

`--derivation` loads eight more modules while checking the application
theorem. This is where AnTT can inspect the proof generator's actual
`AsyncDerivation` records. The later linked verdict uses that theorem.

The compiler reserves locals 0 and 1 for the poll arguments. Scratch
therefore has checker local 7, corresponding to body variable 5. At the
first suspension, the sole live loan key is 2 and the checker records
`lent_to 2` on scratch. At the second, only key 3 remains and the writer
is `lent_to 3`. The children occupy locals 14 and 21 in turn. Both point
to the same slot 7, which becomes field 8 after the state tag.

The checker records the move of the pair's first field. It ties the
optional mark to flag 24, copied to slot 5. At the branch join it treats
the mark as moved until the flag establishes that it is present.
`Derivation.held` proves that every retained binding survives save,
resume and cancellation. `Derivation.cancellation` checks unpolled and
parked cleanup on both generated functions. The same suspension list
and successful poll and drop checks hold for every argument model.

### From checker cases to the branch executed in MIR

A conditional mark can be absent. How can the destructor rely on the
saved bit after the checker has merged both paths?
[TransferRules](TransferRules.antt) uses the same invariants as the
checker. `Holds` relates a binding and its possible cases to the current
loans and assigned values. `Knows` relates those assignments to the
locals of the MIR interpreter.

* `dispatch` obtains the bit from those invariants. It proves which branch
  the MIR conditional executes and that the resulting checker case still
  describes the loans. `known` handles a statically decided `under_flag`.
* `suspend` checks every retained MIR local against the saved value or the
  address of its frame slot. `saving` uses the await test to justify the
  emitted saves and establishes the checker's assertion for the copies.
* `loading` consumes that assertion through the proof of the emitted
  restores. It recovers the binding invariant and derives the decision
  for a guard immediately after restoration. `same_cases` proves agreement
  with the corresponding entry into cancellation.

What if another task runs while the future is parked?
[ParkedCopies](ParkedCopies.antt) uses the separation logic frame rule.
A scheduler that can run using only its own resources can also run while
the future retains its saved values, state tag and rights to resident
slots. It needn't prove separately that each byte survives.

* `publish_frame` opens the checker's running frame, derives placement
  and checks the saves and the write of the suspension tag.
* `resume` carries these assertions through the scheduler's code. It
  recovers slot placement and the frame address and checks the MIR reload
  and an immediate guard. The caller supplies the proof for the suffix.
* `cancel` starts from the checker's stopped state. It selects the arm
  test from the accepted drop check using membership in the poll exits,
  then applies the checker's proof to the entire cancellation arm.
  Cleanup can intervene before the guard.
* With a complete `PollCertificate` or `DropCertificate`, `poll` and
  `drop` protect the whole entry context, then check the original MIR
  function from its first instruction. The compiler's proof covers tag
  dispatch, so the caller doesn't have to name a particular stopped state.

These rules require a valid initial checker state and a separate proof
of the scheduler's code. The new call must receive the expected arguments.
The arm-level `cancel` proof also requires the call context, end-state
agreement and the arm's semantic goals. The linked replay checks which
states the example reaches. It doesn't supply a general scheduler proof.

`Derivation.permitted` uses both actual await tests to derive permission
to inspect flag 24, with slot 5 belonging to local 8. `Derivation.across`
proves that the pair's second field has no move mark in any fitting loan
tree at save, resume and cancellation. `Derivation.optional` gives the
same fact for the extra mark on the true branch. This implication runs
in one direction. A checker that records a possible move can still be
describing a present value.

The second command changes the loan key, moved field, tie, guard,
shared slot and flag owner. It also challenges the generic proofs with
an incorrect sibling, an unconditional drop and reversed MIR branches.
Three further changes try to publish tag zero, resume from vacant slots
and run the scheduler without its required resources. Two more controls swap
the poll arguments and remove the receiver from a drop call.

### Starting from the function contract

What must the caller prove before another task can run and the driver
can poll or drop the future? [FirstContext](FirstContext.antt) derives
the initial checker hypotheses from the function precondition, the
live call token and the thread's resources. It uses the same split as
Rattle's function entry proof, including the clauses for total calls.

[EntryRules](EntryRules.antt) applies this to the actual poll and drop
certificates for both `exchange` and `release`. The signatures are checked
against generated MIR. Poll takes the frame and context pointers in
that order. Drop takes just the frame pointer. Given the matching
arguments and valid places, the proofs derive their machine types and
use Rattle's function rule to check the call from argument setup through
the return check. A caller needn't supply an initialized local table,
a chosen suspension tag, a flag value or individual arm goals.

The result is a separation logic triple for a scheduler action followed
by one call. It assumes a legal call entry, the contract resources above
and an independent proof of the scheduler action. The scheduler's
result and remaining resources are discarded. The statement doesn't
construct these premises from an arbitrary machine trace.

The [checker replay](checker-evidence.txt) runs both kernels over the
application's theorem cache, core contracts and checker dependencies.
Both kernels checked 273,056 items. All 76 selected claims were axiom-free.
The linked execution uses that application's theorem in a separate
native verdict. The focused kernel command excludes the linked backend.

### Which resources does cancellation return?

Suppose the driver drops `exchange` before polling it. Both marks are
still in the pair. If it drops at the first await, the child owns the
first mark and borrows scratch. At the second await a different child
owns the last mark and borrows the same byte. The two children reuse
slot 7. Can any of those claims still be active when drop returns?

[Reclaimed](Reclaimed.antt) extracts ownership of the whole frame from
the compiler's drop postcondition. The proof works for any drop arm.
Each byte of a slot is now owned in full. Even a fractional claim at
that address would contradict Rattle's separation logic. This includes
padding. The byte claim is vacuous for a zero-sized slot.

`slot_dead` specializes the argument to a child future. The two drop
certificates give the frame schemas. The parent's storage wrapper has
the same size as the child, and the child's four-byte tag lies inside
it. A future in its initial state, any suspended state or its completed
state must own that tag. None of those states can coexist with the
returned storage. The theorem derives containment from the field types
without assuming concrete offsets or a particular allocation.

[ReleaseRules](ReleaseRules.antt) applies the result to all eight parent
slots and all four child slots, using the return assertions of
the generated calls. It checks that slot 7 stores the child frame. Three
mutations choose a different child slot, replace the pair's coverage
with scratch's, or substitute another slot for the child's pending future.

This proves exclusive recovery of storage on normal return. It doesn't
count destructor calls, guarantee progress or prove that arbitrary
external effects have been undone. The linked traces independently
check the ordered writes to the log for all eight schedules.

## Numbering the visits

Add `--visits` to the linked check to project actual child constructors,
poll results and drops onto the one-shot protocol. Every drive gets its
own ledger. Flattening all eight ledgers must reproduce the projection
of the complete application. This catches a request outside any drive.

The budgets give four sequences, each executed twice.

| Poll budget | Visits |
|---|---|
| 0 | None |
| 1 | Publish 0, cancel 0 |
| 2 | Publish 0, consume 0, publish 1, cancel 1 |
| 3 | Publish 0, consume 0, publish 1, consume 1 |

The numbers are logical. Publishing counts earlier publications.
Consuming or cancelling counts earlier retirements. The
[generic proofs](visit-evidence.txt) establish that both counts agree
before publication, and exactly one issued request is outstanding at
retirement. They recover each intermediate state from a successful
whole trace. The driver projection uses these checks for child futures
which return unit. It does not claim that a machine token survives
arbitrary copying, or that a user-supplied serial cannot wrap.

## Following the local and its stored byte

```sh
python3 -B tests/native_effects/continuations/erasure/ownership/watch.py --kernels
python3 -B tests/native_effects/continuations/erasure/ownership/linked.py --watch --derivation --agreement
```

The second command includes `--arms` and `--visits`. The two representations
of the flag have different lifetimes. Consider the call that installs
the extra mark and cancels after two polls.

1. The first poll initializes the local to false, sets it to true when
   installing the mark and spills true to frame byte 72.
2. The next poll restores true, finishes the first child and suspends
   the second child. It saves true again at the same address.
3. Cancellation restores true, drops the pending child and tests the
   local before dropping the extra mark. Cleanup clears the local.
   The old saved byte still reads true until the frame is freed.

`LocalFlag` follows both outcomes of installation, including the explicit
clear when the local is already false. It checks all eight isolated
drives and the whole application. `Watch` replays each parent poll and
destructor against the exact arguments, returned values, memory operations
and call replies from the linked plan. It checks the local before and
after each intervening instruction with a surviving environment. It
descends into branches, blocks and storage scopes. A write followed by
a compensating write would change the recorded sequence. Loops inside a
watched method are unsupported. The outer driver loop still runs through
the existing loop replay.

`Resident` checks the isolated drives at every memory boundary. Before
allocation the block is absent. While live the frame must be writable,
intact and visible to the thread. Once spilled, its byte must decode to
the installation bit even across nested calls and destructor writes.
After release the block is dead. `Resident.during` gives ownership, the
byte observation and both halves of the same memory execution at any
cut in the spilled phase. The ownership witness uses an empty snapshot.
The byte check is separate, and `Arms.reachable` supplies the full
snapshot at cancellation entry.

`AtVisit.cases` interleaves the actual memory operations with the
one-shot protocol. Filtering this history must reproduce both the memory
replay and the logical ledger. Each save and reload sees one outstanding
visit. The first pair sees one issue and zero retirements. The second
pair sees two issues and one retirement, even though both use the same
address and block. No such access occurs before the first poll.

The [small kernel check](watch-evidence.txt) covers the generic cut and
preservation lemmas. The application-specific observations use the
linked verdict on this fixture and placement. They leave the general
simulation between arbitrary checker derivations and machine states open.
