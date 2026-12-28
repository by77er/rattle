# R5 · When can a cancelled refund be released?

**Keep the reservation until the provider settles the refund or permanently refuses it.** A provider can truthfully report an absent key while a packet is in flight. In the [storage test](r5-storage/README.md), freeing two units on that answer lets a second refund reserve two. The delayed first packet and the second refund both commit. An order worth three pays four, within the three-attempt budget and with no duplicate payment per key.

The safe control asks the provider to atomically return an existing decision or permanently refuse the exact operation. That refusal is called a fence here. In the same schedule the first packet then fails and only two units are paid. A provider without terminal evidence can leave an order pending indefinitely.

## What belongs in Rattle

Keep the reusable mechanism in the [effects library](../../../rattle/effects/src/quota.rt). Keep approval, key identity, monetary capacity and finality in the application protocol. This implementation adds no compiler rules, axioms or runtime primitives.

* A single owner creates a linear `Quota`. Successful `issue(&request)` charges it before returning a linear permit. Exhaustion returns `None` with the counter unchanged. Each permit borrows its payload independently of the counter.
* Resume consumes the permit and returns the same reference. Explicit cancellation consumes it and wastes the credit. The [forwarding client](../../../rattle/tests/native_effects/settlement/handoff.rt) keeps three requests outstanding, completes them out of order and cancels one. Explicit `finish` consumes the counter and returns total spend.
* The bound applies to successful issues from **one counter**. A caller can construct a fresh counter, and a handler can reuse a shared reference. The order owner has to control creation and the submission path has to connect each dispatch to a debit. Include hidden transport retries in that policy if they count.

The [two-slot order](../../../rattle/tests/native_effects/settlement/settlement.rt) makes this connection for modeled submissions. Each slot permanently identifies one fixed amount. A single shared three-credit counter covers both keys. The checked transitions preserve

~~~
paid₀ + paid₁ ≤ held₀ + held₁ ≤ original
sent₀ + sent₁ ≤ spent ≤ 3
~~~

Held includes paid money. Admission checks approval and capacity in one exclusive operation. Stop blocks new attempts but permits late settlement. Delivery requires a matching amount, an earlier submission and no fence. Repeated delivery writes the same amount. Only a stopped, unpaid entry can be fenced. Release requires that permanent refusal. Closing consumes the order and requires each retained amount to be paid. A [separate client](../../../rattle/tests/native_effects/settlement/client.rt) checks both provider orderings through the exported contracts.

The proof covers in-memory transitions on byte amounts. Approval and provider decisions are model inputs. The model assumes stable identities and atomic decisions. A caller passing a Fence event supplies no cryptographic or external evidence. A production adapter must authenticate those decisions and bind them to the full order and payload.

## Practical comparisons

| Benchmark | What the client establishes |
|---|---|
| [rattle-service](r5-service/README.md) | A hand-written ledger transfers the ticket through each debit. The [metered version](r5-service/metered.rt) keeps the ticket in place and borrows only the request. One abandonment and two cancelled calls exhaust three credits. A fourth attempt returns false without requiring service acceptance. Both guard destruction and ticket preservation remain checked. |
| [rattle-async](r5-async/README.md) | The scheduler can refill its own budget. The separate outbox admits three attempts and refuses the fourth. A waiter can disappear before polling or after yielding while the owner retains reconciliation state. This client uses its own ledger and models local enqueueing. |
| [Dynamic queue](../../../rattle/tests/native_effects/credits/README.md) | One debit per successful critical section, explicit unlock before dispatch and a consuming callback. The sequential result is exactly (1, 2, 3, 0). The mutex contract exposes no history connecting different acquisitions, so the concurrent proof bounds each result individually. |
| [Preallocated work](../../../rattle/tests/native_effects/settlement/workers.rt) | Charge three permits and refuse a fourth before splitting work. The two workers return exactly (x, (y, x)) with three debits regardless of schedule. Changing the payload fails the postcondition. Giving both workers the same permit fails ownership checking. |

Prefer preallocation when the work is known. For dynamic allocation, proving the global sequence across threads still needs a shared history tied to the protected queue. All Rattle results here are sliced theorem and typing checks. No native execution, end-to-end compiler verification or throughput measurement is implied.

## Recovery evidence

[State exploration](r5-storage/explore.py) independently models delayed delivery, live permits, message loss and restart. Three finite graphs cover 4,762 states and 15,387 transitions counted per graph. Six faulty policies have counterexamples. The no-fence graph is safe in 170 states and can strand a reservation. The [SQLite scenarios](r5-storage/README.md) exercise actual contention, reopening and child-process exits. These are independent tests. They establish neither a refinement proof from Rattle to SQLite nor power-loss safety. No real payments occur.

## Reproduce

Follow the [independent client build](integration.md#reproduce-with-independent-clients) through compare.sh. Retain the generated producer directories and use the printed comparison log directory as LOGS. From rattle/ with Python 3.10+ and assertions enabled, run

~~~sh
bash ../docs/effect-design/evidence/r5.sh "$LOGS"
~~~

The driver runs independent checks in parallel. [Recorded results](settlement-results.txt) include the compiler digest, library revisions, negative cases and counterexample traces. Run [R4](forwarding.md) against the same exports to check the underlying handoff protocol.
