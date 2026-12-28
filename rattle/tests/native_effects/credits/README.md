# Three debits from one shared queue

Run from the Rattle root with the compiler and standard library built together.

```sh
RATTLE=build/effects RATTLE_LOGIC_ARGS=compiler/cli/requests/tests/logic.args \
    bash tests/native_effects/credits/variants.sh
```

The script checks the library's sliced theorem and typing and expects eight mutations to fail. No executable or provider is invoked.

## What is proved

* A fresh queue contains serials 1, 2 and 3. The generic debit returns the first slot, shifts both remaining slots left and clears the last. It needs no Copy or Drop bound. Four consecutive applications on this queue give exactly (1, 2, 3, 0), where zero denotes absence.
* A locked reservation takes ownership of the standard mutex guard. Its postconditions compare the protected contents before and after that same critical section, through the guard's value. Extracting a second credit inside one reservation invalidates that relation.
* The locked carrier has no dispatch method. Unlock consumes the carrier and its guard, then maps its optional credit to a permit with the same credit. The public caller sees only the permit. Neither the credit nor the permit implements Copy or Drop. Closing the pool explicitly retires all unused credits.
* Dispatch consumes the permit and a generic FnOnce callback. It projects the callback's permission at the extracted serial and preserves its postcondition. This does not constrain what a provider does internally.
* Two workers take shared references to the same pool using `std::thread::join`. Each makes two attempts. The checked result bounds are per attempt. A successful attempt in this benchmark passes the serial to an echo callback.

## Remaining boundary

[Mutex](../../../library/std/src/sync/mutex.rt) protects exclusive access, but its contract exposes no history of the contents between acquisitions. The exact sequential result and the critical-section transition give the serialization argument for one pool with no replenishment. The concurrent function's contract does **not** establish that its four results form a permutation of 0 through 3. Proving that statement would require connecting worker observations to the same protected history, for example using branded ghost shares as in [counter](../../programs/counter/src/counters.rt). The order of dispatch after unlocking can differ from debit order. No deadlock freedom, restart safety, cross-process coordination, or remote settlement guarantee is claimed.

The controls reject using a permit twice, losing one, dispatching on the locked carrier, calling the generic callback twice, hiding its permission, omitting a shift, promising a fourth credit and taking two debits per reservation.

## When the owner knows the work up front

[Preallocating three permits](../settlement/workers.rt) gives a stronger client result for a different scheduling policy. The owner refuses a fourth issue and retires the counter before calling `std::thread::join`. The workers receive disjoint permits and can share immutable payloads. The theorem fixes both workers' returned values and the total debit count. It leaves the order in which the workers execute free.

## Verifying dynamic allocation across acquisitions

[The shared history benchmark](../history/README.md) proves the exact result for an alternative implementation of the same three-credit policy. It uses two linear worker shares and retains the assignment history inside the mutex invariant. It also checks the ordering of each worker's two results. The generic queue above keeps its original weaker contract.
