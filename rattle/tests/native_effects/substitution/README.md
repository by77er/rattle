# Substituting an operation with an exclusive loan

Run `bash tests/native_effects/substitution/check.sh --native` from `rattle/`
with the development compiler, core contracts, MIR extractor and checked
Linux logic already built. Omit `--native` to skip the final executable
verdict and execution. Both modes check the positive proofs and mutations.

A caller redeems a ticket by replacing a byte in a borrowed slot. It gets
the previous byte back. The ticket has neither `Copy` nor `Drop`. It moves
into the request and the handler must account for it on every normal path.

```rattle
pub effect Replace {
    fn swap(&mut self, ticket: Ticket, slot: &mut u8) -> u8
        ensures { slot.new ≡ ticket.value }
        ensures { result ≡ slot.old };
}
```

The provider proves `redeem` against this signature before either handler
is compiled. The direct implementation always writes. The guarded one
can skip a write when the byte already matches. The client substitutes
both into the same generic function, reads the slot after every call and
proves a zero exit status. It takes the guarded early return and the normal
write path in sequence. The scoped driver also compares request identities
and forwarded arguments with the MIR projection.

The generic function's `#[total]` guarantee depends on its bound methods.
Each handler establishes its own termination and panic conditions. In a
second build the direct handler promises only `#[never_panics]`. The
guarded handler retains termination but allows panic. Both implementations
still pass theorem and typing checks. The total client must now fail
exactly the progress obligation for its first call and the panic
obligations for the two guarded calls.

## What the mutations check

The driver rechecks an unchanged guarded implementation against the
published provider before testing edits. Each failed proof must produce
the expected diagnostic and leave no theorem for that candidate.

| Edit | Expected failure |
| --- | --- |
| Require a ticket worth 42 | Implementations inherit the operation precondition. |
| Return zero on the equal branch | The returned value must equal the old slot. |
| Clear the slot on the equal branch | The final slot must equal the ticket value. |
| Write through the slot while a reborrow is live | The loan is exclusive. |
| Return before consuming the ticket | A linear ticket cannot be discarded. |
| Take the ticket twice | The second use follows a move. |
| Loop forever on the early path | The total implementation owes a decreasing loop measure. |
| Assert the ticket is below 255 | A panic on an admissible input violates the panic bound. |
| Change the installed receiver before the client calls `redeem` | The handler installation holds a mutable loan. |
| Redeem one ticket twice in the client | The first call consumed it. |

The panic mutation uses an input outside the executable example. Checking
the implementation itself covers that input even when the client only
supplies 42 and 11.
