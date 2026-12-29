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
indexed await fragments and their statement checks. The quotation is a
test input. Its production
by the frontend is outside the proof. A separate MIR traversal test
checks loop reinstatement under a block and a switch.

## Proof boundary

The nested theorems require a successful lowering, agreement
between emitted and source label lists and a concrete match for the
indexed fragment. The fixture checks label order and the three indexed
fragments. A general proof of those matches for every lowering is open.
The storage layout, write plan, tag visibility, available values and
type checks are explicit hypotheses.
The single-poll result requires a readable snapshot. The nested
two-poll result derives this for the saved slots and uses the await
statement check for the selected variables, scope and cleanup.
Ready requires distinct child, result and scratch locations where a
write might overwrite a needed value. Method lookup, depth and the
child's response are supplied at the call boundary. These lemmas neither
verify the child nor prove that every reachable machine state satisfies
the memory and ownership hypotheses.

## Recheck

From this directory run `python3 -B check_poll.py --kernels --fixture`.
Set `ANTT`, `ANTT_CORE` and `TYPED_QUOTE` to override the local binaries.
The fixture uses the typed body quotation tool and the core interfaces.
Omit `--fixture` to check just the general proofs and MIR controls.

The script uses the parent erasure project's compiler specification
slice, an empty temporary cache and both independent kernels. Fourteen
negative controls include dropping reloads, passing the frame as
context, losing an enclosing continuation, omitting loop reinstatement,
accepting a duplicate label and substituting a different child at the
second await. Each must fail in the named theorem.
