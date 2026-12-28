# R4 · Explicit suspension in a service client

One service call owns a future and a guard. Can a caller hand both to a helper, pause while holding two exclusive loans, then choose to resume or cancel? What changes when a real async suspension intervenes?

The [service snapshot](https://github.com/by77er/rattle-service/blob/789d9fb93e6ef798697026e61920ef11f444fd8e/service/src/holding.rt) supplies Holding, its cancellation contract and its Future implementation. The comparison exposes Holding and Then in a temporary library archive as in R3. Only Holding is used here. The benchmark adds no language features.

## What the caller proves

1. [Suspended](suspension.rt) owns a Holding and the exclusive state loan. The separately compiled [Waiting](forwarding.rt) adds its own status loan. Neither frame implements Drop or Copy. Both resume methods consume their receiver. Construction and resumption have empty effect limits even though resumption changes memory.
2. [complete](client.rt) resumes without requiring either owned value to implement Drop. The returned Holding contains the original future and guard, the state holds the reply and the status is 1. In [stop](client.rt) the caller first writes its progress. Explicit cancellation requires both Drop bounds, preserves that progress, establishes both dropped predicates and sets the status to 2 on return.
3. [run](async.rt) consumes the explicit frame before awaiting the returned Holding. Its inner Pause can yield Pending. Cancellation before polling leaves both loans unchanged. Cancellation at the await preserves the reply and status 1. Both satisfy the guard's dropped predicate, as does normal completion. The async contract permits either state pair on cancellation. It does not claim which poll occurred.

The default tactic left two goals at the await. [Lib.antt](Lib.antt) instantiates the poll relation with the actual resumed Holding as its starting value. The inner future has the default reachability relation and the guard initially equals itself. The resulting equality connects the guard in the final or canceled future to the original guard, so its disposal fact applies to the caller's value.

## Rejections

The [driver](check.sh) checks the unmodified clients before running each mutation in a fresh output path.

| Edit | Expected failure |
|---|---|
| Lose the returned Waiting | Cannot drop the linear frame |
| Cancel twice | Use after move |
| Write either parent before cancellation, separately | Assignment while borrowed |
| Require silent cancellation of arbitrary resources | cancel-allowed |
| Promise rollback to the state before progress | returns-clause-unnamed-2 |
| Insert an await before consuming Waiting | The cancellation edge loses a non-droppable frame |

The last case is the design boundary. A lowering that leaves this frame live across a cancellable wait needs a checked disposal path for all retained resources. Until such a path exists, reject the crossing. A non-droppable wrapper alone cannot supply it.

The results are sliced theorem and typing checks, with no executable verdict or scheduler run. The manually factored suffix is a control for proposed handler lowering. It does not capture arbitrary callers. The postconditions establish final states and disposal predicates on the specified exits. They cannot distinguish all orders of destructor calls, count actual dispatches or prove eventual completion. Status 1 records successful resumption of the explicit frame, even if the resulting future is canceled later.

## Reproduction

Follow the [integration setup](../integration.md#reproduce-with-independent-clients) to obtain matching compiler, logic and standard-library artifacts. From the Rattle subdirectory, with SERVICE the absolute path to the service checkout at the revision above, run

~~~sh
bash ../docs/effect-design/evidence/r4-service/check.sh "$SERVICE"
~~~

Alternatively, reuse the matching current/service artifacts from [compare.sh](../compare.sh). Its current-service.log starts with the directory containing the freshly exported rattle_service interfaces and contracts.

~~~sh
bash ../docs/effect-design/evidence/r4-service/check.sh --exports "$(head -1 "$LOGS/current-service.log")"
~~~

The driver keeps proof outputs and diagnostic logs in the temporary directory it prints. Use exports from the same source revision, compiler and standard library. Rebuild from the checkout when provenance is uncertain.

## Reuse the forwarding protocol

Set `PROTOCOL=1` to replace the handwritten Waiting implementation with [the generic version](protocol.rt). The script compiles the [effects library](../../../../rattle/effects/src/forward.rt) and the adapter against their own exported contracts. It adds the Resume and Cancel imports to temporary copies of the same clients. The bodies, caller contracts, await proof and seven mutations are identical.

~~~sh
PROTOCOL=1 bash ../docs/effect-design/evidence/r4-service/check.sh --exports "$(head -1 "$LOGS/current-service.log")"
~~~

The separate suspension crate already owns the leaf type, so this variant needs a local Held adapter. Status works with any returned value. Its cancellation proof can be lifted to the same universe as a generic destructor contract. Fixing the protocol predicate at Type 0 failed to represent that contract. The change to Cancel preserves the original disposal obligations.

The adapter costs more source for this single use. Its benefit is that the generic implementation carries the waiting caller across successive stops, composes the permissions and handles return versus cancellation once for all users. This example by itself would not justify new syntax.
