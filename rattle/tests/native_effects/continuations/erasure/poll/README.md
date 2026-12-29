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
  `accept` advances a well-typed finish reply into the original suffix.
* `cycle` connects a Pending reply to a fresh invocation. The last
  store publishes the tag in the same snapshot the next poll reads.
  The save plan supplies readability of the retained slots. After as
  many reads as writes, the machine reaches the same child call with
  the original child, every saved value and all retained flags.

## Proof boundary

The top-level dispatch result needs an in-range tag and an unshadowed
straight-line occurrence of the lowered block. Its prefix may contain
other labels. The proof does not yet derive that occurrence for an
arbitrarily nested source body. The storage layout, write plan, tag
visibility, available values and type checks are explicit hypotheses.
The single-poll result requires a readable snapshot. The two-poll
result derives this for the saved slots and requires that the child be
among them, distinct from the result and scratch tag.
Ready requires distinct child, result and scratch locations where a
write might overwrite a needed value. Method lookup, depth and the
child's response are supplied at the call boundary. These lemmas neither
verify the child nor prove that every reachable machine state satisfies
the memory and ownership hypotheses.

## Recheck

From this directory run `python3 -B check_poll.py --kernels`.
Set `ANTT` and `ANTT_CORE` to override the local binaries. The script uses
the parent erasure project's compiler specification slice, an empty
temporary cache, both independent kernels and seven negative controls.
The controls try to reuse the fresh invocation's child, drop reloads,
pass the frame as context, omit a write,
return the wrong variant, finish the payload instead of the child, and
omit the dispatch read. Each must fail in the named theorem.
