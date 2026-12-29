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

The execution proof assumes the flag already holds a Boolean. Proving that
its value always matches initialization requires an invariant across the
writes, transfers, saves and restores that led to that point.
