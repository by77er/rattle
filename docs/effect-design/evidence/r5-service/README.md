# R5 · Cancel the wait and retain the refund

A service can start work in `call` before anyone polls its future. A local caller that cancels the wait cannot conclude that a refund failed. This benchmark keeps the reconciliation ticket outside the future and spends the credit before the service gets control.

## Ownership boundary

The [ledger](ledger.rt) exports two private-field types without Copy or Drop. A Held owns the original ticket, an opaque refund key, a positive amount at construction and the number of debits. A permit owns that same reservation after a debit. These are local values. There is no persistent storage in this experiment.

| Transition | What the returning caller can use |
|---|---|
| reserve | A fresh Held with zero debits |
| debit | A permit for the same ticket and payload, charged once, up to three |
| abandon | The charged Held, even though the sender gave up before submitting |
| submit_and_cancel | The charged Held and the dropped predicate for the transport guard |

The last operation calls the imported [Service](https://github.com/by77er/rattle-service/blob/789d9fb93e6ef798697026e61920ef11f444fd8e/service/src/service.rt) with the key and amount. It wraps the returned future and a disposable transport guard in [Holding](https://github.com/by77er/rattle-service/blob/789d9fb93e6ef798697026e61920ef11f444fd8e/service/src/holding.rt), then cancels it before polling. The ticket can be linear. Requiring it to be droppable would conflate the lifetimes of transport and reconciliation.

## Independent callers

The [client](client.rt) imports the ledger's checked contracts.

- `try_once` consults the service library's Check trait. Its caller supplies the implication from authorization to the service's precondition. Denial returns the original Held unchanged. A true return establishes authorization and a debit for the same payload. The Boolean records local acceptance only.
- `exhaust` starts with the service precondition directly. One grant is abandoned, then two fresh grants go through submit and cancel. The result retains the original ticket, key and amount, records exactly three debits and establishes both guard disposal predicates. A fourth debit is inadmissible.

The [driver](check.sh) tests six edits independently. Resetting a debit breaks its postcondition. Swapping the submitted key and amount leaves the service precondition open. A second use of one grant fails move checking. Losing the returned reconciliation owner fails drop checking, including with a unit ticket. Adding another debit exceeds the credit bound. Skipping the gate leaves the call without proof of authorization.

## Scope

This is a per-reservation contract. A trusted coordinator must issue a unique ticket for each reservation and prevent duplicate initialization for the same business key. The public constructor accepts arbitrary ticket types, and the service remains directly callable by other code. The benchmark enforces neither global admission nor deduplication. Check is specific to the gated client. The independent exhaustion client assumes service acceptance.

The proofs cover return values, ownership and call preconditions. They do not count actual service events or prove provider commitments. A debit may be wasted. Abort, divergence, restart, multiple coordinators, prior polling and terminal provider decisions require separate arguments. The protocol deliberately has no release operation. A negative lookup or cancellation alone supplies no evidence that an in-flight refund can never commit.

## Reproduce

Use the [R3 setup and comparison](../scoped.md#benchmark-design) with [service revision 789d9fb](https://github.com/by77er/rattle-service/tree/789d9fb93e6ef798697026e61920ef11f444fd8e). The comparison exposes Holding in the temporary service copy. Set LOGS to the printed comparison log directory. Run from the Rattle subdirectory with matching compiler, standard library, logic and current/service exports.

~~~sh
bash ../docs/effect-design/evidence/r5-service/check.sh "$(head -1 "$LOGS/current-service.log")"
~~~

The script runs one thread per compiler invocation. It checks sliced theorems and typing for the producer and client and retains diagnostic logs in a fresh directory. No service runs, executable verdict or compiler rebuild is needed.

## Shared quota comparison

[The metered variant](metered.rt) uses the [effects quota](../../../../rattle/effects/src/quota.rt) as its only counter. It retains the reconciliation ticket outside the borrowed request. The first variant requires a credit before debit. The shared version instead returns false with the reservation unchanged on exhaustion. The refusal caller needs no service acceptance premise. A mutation that constructs a service future on this branch fails the call precondition. Both clients account for one abandonment and two calls, with the same original request and disposal of both transport guards.

~~~sh
bash ../docs/effect-design/evidence/r5-service/metered.sh "$(head -1 "$LOGS/current-service.log")"
~~~

The script can optionally take the directory of a matching checked effects export as its second argument.
