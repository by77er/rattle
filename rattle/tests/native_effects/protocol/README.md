# Cancellation after approval

A checkout reserves an amount, asks for authorization, then asks to persist
the sale. If the handler cancels during the second request, authorization has
already succeeded. Releasing the local hold is safe. Treating a missing
persistence reply as a refusal could void a sale that actually succeeded.

Run `bash tests/native_effects/protocol/check.sh` from `rattle/` with the
development compiler, core artifacts and checked Linux logic available.
The script checks the resumable library and the application, builds a native
verdict, executes it and checks rejected mutations.

## One decision and one reply

`None` abandons the authorization request. Both `Some(false)` and
`Some(true)` supply a decision. For either decision the handler receives
one `Continuation<bool>` and must produce its receipt. The contract
of `authorization` proves that the reply preserves the supplied decision.
Flipping the Boolean fails that proof. Trying to use the same reply
right twice fails the move check. The approval token passed to persistence
is a separate resource and has its own duplicate-use test.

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

## Two workers sharing a refund ceiling

A separate example in `ledger.rt` gives each worker two refund requests,
for A then B. The shared budget is 2A + B. The first three admissions get
tickets 1, 2 and 3. The fourth gets 0, recording refusal. Both workers must
have made their first request by the third admission. Exactly one second
request succeeds.

The `Admission` contract returns two pairs of tickets. It requires four
distinct values in 0 through 3 and strictly increasing rank within each
pair, with 0 ranked last. A deterministic handler returns one legal
interleaving. The concurrent handler calls `race` from the existing
`history` fixture. The script includes that implementation and its
separation proofs in the checked crate. The mutex serializes admissions,
and each worker returns a linear history share. Joining the workers and
recombining the shares proves the relation. The generic settlement code
sees only the relation.

An inner `Refund` handler credits the requested amount for a successful
ticket and zero for refusal. Each call to `step` requires a fresh ticket
and enough remaining budget. It proves that exactly that ticket is marked
seen, the balance grows by the returned credit and the ceiling still holds.
Starting from an empty ledger, `settle` proves these preconditions at every
call and that all four entries are present at the end.

The program credits the left pair and then the right pair after both
threads join. It also computes a statement for an arbitrary cut in the
original mutex acquisition order. These orders can differ. The theorem
covers every pair of byte amounts and all six possible interleavings.

| Admissions through the cut | Total credit for that prefix |
| --- | --- |
| 0 | 0 |
| 1 | A |
| 2 | 2A if both workers started, A + B if one finished |
| 3 or more | 2A + B |

Run `bash tests/native_effects/protocol/ledger.sh` from `rattle/` with
matching std artifacts. It checks the scoped translation, theorem, typing
and native verdict and runs twenty joined executions. The controls reject
duplicate or reversed admissions, credit on refusal, a wrong prefix
ticket, exclusion of an allowed interleaving and a reused ticket at the
last step.

The synchronization proof concerns admissions on normal return. It assumes
the standard mutex and thread contracts and gives no progress guarantee.
The amounts describe a local ledger. No remote financial service, concurrent
money transfer or crash recovery is modeled. The two workers, two requests
each and common amounts are explicit bounds of this protocol.
