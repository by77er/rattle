# Explicit rows and call multiplicity

[The library](../../../effects/src/rows.rt) gives the dispatcher one bound, `F: Invoke<m, A>`. A witness selects the allowed operations, input condition, output type and return relation. The call consumes that witness. The resource it owns or borrows determines which calls can follow.

| Witness | Authority for this call | Disposition |
|---|---|---|
| `once(f)` | Owned `FnOnce` | Transfer ownership to the call. Explicit cancellation requires `Drop` and exposes the destructor's permission and predicate. |
| `exclusive(&mut f)` | Exclusive `FnMut` | End the loan on return and expose the updated callback state. Cancellation leaves it unchanged. |
| `shared(&f)` | Shared `Fn` | Several witnesses can borrow one callback. Cancelling a witness leaves the callback with its owner. |
| `()` | Empty row | No effect. |
| `pair(left, right)` | Product of two independently typed rows | Call left then right. Cancellation is available only if both sides support it. |

The shared method opts out of the crate-wide default with `#[partial]` and states its own `total_if` at the actual callback and argument. Its permission projects exactly that callback, including panic. The concrete consumer proves totality with a quiet shared callback and a linear ticket. The invocation wrappers have no implicit Drop or Copy.

## Open tails

`run(pair(head, tail), (x, y))` dispatches both rows. The permission is their union. Preconditions hold separately, and each output retains its own postcondition. The product nests to any statically representable depth. Two shared calls on one argument can use one permission, while their two result guarantees are independent. Permissions do not count requests.

`run_head(pair(head, tail), x)` projects only the head's permission. It returns the answer and the original tail. There is no trait bound on the tail. The [external client](client.rt) checks the generic rule and applies it to a ticket with neither Copy nor Drop. Replacing the returned ticket and losing the original fails ownership checking.

This is an ordered, explicit library encoding. There is no compiler inference of principal rows or multiplicities, permutation of fields, implicit contraction, or general multi-shot capture. The exact-once rule for a linear witness is subject to Rattle's ordinary normal-return and ownership guarantees. Any custom implementation must prove its own behavior and permission. A user-defined Invoke implementation does not imply a request-count theorem.

## Run

From rattle/ with matching development compiler and library exports, run

~~~sh
bash tests/native_effects/polymorphic/variants.sh
~~~

For the additional [rattle-service client](service.rt), pass the log directory printed by the [independent library comparison](../../../docs/effect-design/evidence/integration.md#reproduce-with-independent-clients).

~~~sh
bash tests/native_effects/polymorphic/variants.sh "$LOGS"
~~~

The existing service benchmark closes two spans. The new client adds a reusable audit callback as a third component and supplies its own consuming Span adapter. Both span predicates and the callback postcondition refer to the same supplied outcome. Omitting the second span's permission must fail. These are sliced theorem and typing checks. No native executable is requested.
