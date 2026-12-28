# A refund survives the worker that submitted it

A missing provider record can be a truthful answer while an earlier packet is still in flight. In the negative control, an order paid three units. The sender reserves two, dispatches, cancels and observes no record. The faulty implementation frees the reservation. Its delayed packet commits, and a second refund for two also succeeds. The provider pays **four on an order worth three**, despite unique keys and only two debits.

The control instead asks the provider to atomically record a permanent refusal or return the existing decision. The delayed first packet sees the refusal and the provider pays only the second refund. This is a requirement on a provider that supports this protocol. Without that guarantee, keep the reservation pending until independently justified terminal evidence exists.

## Reproduce

Run `python3 check.py` in this directory with Python 3.10+ and assertions enabled. Only the standard library is required. Each scenario uses two new SQLite databases in a temporary directory. No payment service or existing database is accessed. [durable.py](durable.py) contains the operations and [check.py](check.py) the scenarios. The script exits on an unexpected outcome.

| Scenario per run | Check |
|---|---|
| Commit first, fence first and barrier race, five each | Competing reservations cannot overbook. A lost terminal response can be recovered. Delayed packets and reconciliation agree on one permanent result. |
| Identity and debit contention, five | Six copies of a ticket yield one successful dispatch. Six workers using two keys share the remaining two debits. Changing order, tenant, epoch, currency or amount for a bound key fails. Other orders have separate budgets. |
| Cancel against dispatch, five | If cancellation wins, the live ticket becomes void. If dispatch wins, the packet is in flight and can still encounter a fence. |
| Three child-process exits on one order, repeated three times | A fresh child exits immediately after its chosen commit. First a debit, then a local dispatch, then a provider payment whose reply is lost. Reopening and recovery leave one void and two spent tickets. The payment is recovered and a delayed duplicate cannot pay again. A fourth debit on another key fails. |
| Stale absence, paired controls | An unsafe direct ledger edit stands in for the missing fence. The audit must detect exactly four paid and two held. The safe schedule ends with two paid and two held. |

## What the transactions enforce

An order is identified by tenant and order number. The fixture fixes one approval epoch, one currency, three units paid and three submission credits per order. Refund keys are globally unique within the fixture. Each store independently binds the key to the whole payload on first use. The approved order and capacity are checked under the same local write lock as the reservation. Open, cancellation-pending and paid entries all occupy capacity. Only a terminal refusal frees it.

A permit row is a permanent debit. Its state can change from live to sent or void once. Dispatch checks the exact request and updates a live row conditionally within one transaction. A copied ID or a fresh connection cannot spend it twice. Cancellation voids unused permits and blocks further issuance for that key. Cancelling, confirming, fencing or restarting never deletes a debit. The debit cap counts rows across all keys of one order. The provider has a separate write transaction for the first persistent payment or refusal, with the same answer on replay. The two stores never share a transaction.

## Assumptions and limits

- Dispatch means a committed local handoff. A crash can waste a debit. Delivery, loss and duplication are modeled by the harness. Provider replay is distinct from spending the same local ticket twice. The provider model assumes authentic messages and permanent decisions. A caller with direct access to its database or methods can bypass this protocol.
- Handles are database-local integers, not credentials. The experiment assumes trusted workers, one intact ledger, no restored snapshots or reused identifiers, and a supervisor that runs recovery before restarting workers. The child exits after completed transactions. This tests process loss and connection reopening, not torn writes, power failure or distributed consensus.
- The safety audit runs after workers join. Barriers create contention without guaranteeing a particular interleaving. The forced schedules cover both provider orderings. There is no liveness guarantee, exhaustive concurrent exploration or proof that a real provider honors the fence.
- This Python experiment complements the [single-owner Rattle example](../r5-async/README.md). It does not extend AnTT verification to SQLite or a network service.
