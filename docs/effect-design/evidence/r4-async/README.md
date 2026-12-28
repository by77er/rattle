# Suspension and cancellation across an imported scoped future

Can two verified futures agree on every completed result yet differ for a caller that may stop polling? Yes. This fixture checks both policies and tests the distinction at a real caller.

[client.rt](client.rt) uses the public [Budget](https://github.com/by77er/rattle-async/blob/9760a3cc0c571c3e7591f9cf216fabe855634e33/core/src/budget.rt), [yield_now](https://github.com/by77er/rattle-async/blob/9760a3cc0c571c3e7591f9cf216fabe855634e33/runtime/src/turns.rt) and [detached](https://github.com/by77er/rattle-async/blob/9760a3cc0c571c3e7591f9cf216fabe855634e33/runtime/src/context.rt) APIs. Its contract imports the library's [Asked](https://github.com/by77er/rattle-async/blob/9760a3cc0c571c3e7591f9cf216fabe855634e33/core/specs/Budgets.antt) relation. A successful request spends one unit. A refusal at zero replenishes the budget to 128. With one unit left the two answers on completion are true then false. Their order matters.

* `reserve` computes an answer on a copy, awaits a yield and publishes the new value only on completion.
* `prepare_two` lends a private staged copy to two successive child futures. Dropping the outer future before completion preserves the caller's original budget, including when the first child has already finished.
* `publish_each` gives the children the caller's actual budget. Its completion contract is identical. Cancellation can leave either the initial state or one completed transition.
* `drive` wraps `prepare_two` in a real scoped future and polls it zero to three times with a no-op waker. It drops the future when the allowance runs out. On a normal return, None preserves the original budget and Some witnesses both ordered transitions.

The Rattle default tactic discharged the sliced theorem. Typing passed. The negative tests change one concern each.

| Change | Expected rejection |
|---|---|
| Move the first publication before the yield | `reserve` at `await-yield_now-canceled` |
| Expose the staged result before the second child | `prepare_two` at `await-second-canceled` |
| Reverse the returned answers | `prepare_two` at `returns` |
| Substitute `publish_each` inside the scoped driver | `drive` cannot prove its pending postcondition |
| Start a second future borrowing the same budget | Conflicting exclusive borrow |

The substitution also leaves an open goal at the zero-poll exit. The imported cancellation guarantee permits one transition without distinguishing the number of prior polls. This does not show that an unpolled future performed work.

## Reproduce

Follow [the build and comparison instructions](../integration.md#reproduce-with-independent-clients) with the same compiler, standard library and checked logic throughout. After a successful comparison, pass the directory printed as Logs to this script. From the fork's inner rattle directory run the following.

~~~sh
bash ../docs/effect-design/evidence/r4-async/check.sh /path/to/compare-logs
~~~

The script checks both current producer logs and uses the paired exports from the current runtime run. Each check uses one thread and a distinct theorem output. The original also undergoes typing. The script prints the location of diagnostic logs.

This is a proof about the caller's explicitly passed Budget. It is independent of the runtime's thread-local scheduler quota. It establishes neither a count of externally observed events nor rollback of IO. The imported yield contract does not guarantee a particular poll count until readiness. There is no generated handler lowering, native execution or whole-program verdict here.
