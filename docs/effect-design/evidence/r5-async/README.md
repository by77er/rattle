# Keep the refund debit when the waiter is cancelled

A scheduler can give a task another turn. That does not grant another refund attempt. This [Rattle client](client.rt) verifies the difference using the real [async_core budget](https://github.com/by77er/rattle-async/blob/9760a3cc0c571c3e7591f9cf216fabe855634e33/core/src/budget.rt), [detached scope](https://github.com/by77er/rattle-async/blob/9760a3cc0c571c3e7591f9cf216fabe855634e33/runtime/src/context.rt) and [yield_now](https://github.com/by77er/rattle-async/blob/9760a3cc0c571c3e7591f9cf216fabe855634e33/runtime/src/turns.rt).

## Which state survives?

The owner holds one linear Refund for an already approved positive amount. The private Permit is linear too. The scheduler gets a separate Budget whose imported Asked relation decrements on a grant and resets to 128 on a refusal. Even a scheduler grant cannot authorize a submission after the three refund credits run out.

1. On a scheduler refusal or zero credits, `attempt` returns false and preserves the entire refund record.
2. Otherwise `issue` decrements the credits and marks reconciliation required before returning a ticket tied to the original key and amount. `dispatch` consumes it and records the payload in an in-memory outbox slot.
3. The owner lends the record to `detached(wait_for_reply(entry))`. The waiter yields. Normal completion and cancellation both preserve the record. This example models no terminal provider evidence, so even a completed wait leaves the reservation unresolved.
4. `attempt` returns true for a charged and queued operation. It polls at most twice using a no-op waker. Dropping the scoped future can cancel the wait before any poll or while pending. The record remains outside the future.

The `retries` caller uses a fresh scheduler budget each time. Its first wait gets no poll, its second gets one, and its third has a caller-selected limit capped at two. AnTT checks the four local admission results are **true, true, true, false**, with zero credits, the original key and amount still queued, and reconciliation still required. The result follows without a guarantee that any poll returns Ready.

This complements [R4's staged updates](../r4-async/README.md). A speculative change can stay local until success. For an operation that could have escaped, publish the charge and the reconciliation obligation before handing control to the cancelable waiter.

## Regression tests

| Change to the client | Why verification fails |
|---|---|
| Clear reconciliation across the yield and restore it on return | Cancellation could lose the obligation |
| Restore all credits across the yield and undo that edit on return | Cancellation could resurrect spent credits |
| Refill refund credits when the scheduler refuses | A skipped request changes the reservation |
| Reset credits before the second attempt | The fourth admission can succeed |
| Queue the key in place of the amount | The payload promise fails |
| Dispatch twice with one permit | The first use moved it |

Follow [the integration instructions](../integration.md#reproduce-with-independent-clients) and use the same compiler and dependencies. Pass the Logs directory from a successful comparison to the script. From the fork's inner rattle directory run the following.

~~~sh
bash ../docs/effect-design/evidence/r5-async/check.sh /path/to/compare-logs
~~~

The script checks the current core and runtime verification logs, imports both exports from that runtime run, and uses one thread. It checks the original sliced theorem and typing, then expects each mutation to fail with its own diagnostic.

## Limit of the claim

The guarantee is per reservation object under exclusive access. This client assumes approval and unique admission elsewhere. It does not exclude a second independently constructed record for the same key. The outbox records only the latest payload. A successful local state transition cannot establish an exact network dispatch count, payment, deduplication, durability or recovery after a crash. Reconciliation stays outstanding at the boundary of the example. No provider is contacted and there is no whole-program verdict.
