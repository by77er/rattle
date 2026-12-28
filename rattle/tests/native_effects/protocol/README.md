# Cancellation after approval

A checkout reserves an amount, asks for authorization, then asks to persist
the sale. If the handler cancels during the second request, authorization has
already succeeded. Releasing the local hold is safe. Treating a missing
persistence reply as a refusal could void a sale that actually succeeded.

Run `bash tests/native_effects/protocol/check.sh` from `rattle/` with the
development compiler, core artifacts and checked Linux logic available.
The script checks the resumable library and the application, builds a native
verdict, executes it and checks rejected mutations.

## What the journal records

The contract starts with an empty journal and a nonzero amount A. The hold
is zero in every terminal state. Only an unpolled future leaves the attempt
counter at zero. Each other path uses one attempt.

| Last reply consumed by checkout | Exit | Approved | Paid | Void due | Review |
| --- | --- | --- | --- | --- | --- |
| None | Dropped before polling | No | 0 | 0 | No |
| None | Canceled during authorization | No | 0 | 0 | Yes |
| Decline | 0 | No | 0 | 0 | No |
| Approval | Canceled during persistence | Yes | 0 | 0 | Yes |
| Persistence refused | 1 | Yes | 0 | A | No |
| Persistence confirmed | 2 | Yes | A | 0 | No |

`Reservation` owns the exclusive journal borrow. Its checked destructor
releases the hold and records the outcome. A positive reply allows creation of
a linear `Approval`, consumed when constructing the persistence request.
The nested `persist` future takes ownership of the guard with a precondition
that the entire amount is still reserved and matches the request. Its
`canceled` clause preserves approval and requires review, even if the
reply is already queued. Its normal postconditions distinguish a definite
refusal from a confirmed sale. The outer `checkout` cancellation contract
covers both awaits, so it allows either approval state while requiring
release and zero payment. These proofs use arbitrary replies.

The native test also checks exact request order, count and payload for nine
runs at A = 42. It exercises handler cancellation and caller drop separately,
including drop with either persistence answer queued. An answer counts only
once consumed. The trace and poll counts are execution checks.

The journal describes one local attempt. The model assumes a definitive
refusal means the sale was never persisted. A missing reply is ambiguous.
An operator or recovery process must reconcile flagged attempts and carry
out any required void. There is no proof of external atomicity, eventual
recovery, crash durability or synchronization across independent journals.

## What breaks the checks

Reusing the approval token fails the move check. Writing the journal
between future creation and polling fails the borrow check. The verifier
rejects a destructor that leaves the hold intact, an approval created on
decline, a changed persistence amount and a missing hold or approval at
the handoff. Recording payment before the second reply violates the
cancellation obligation at that await. Treating a definite refusal as
uncertain violates the normal return obligation for `persist`.
