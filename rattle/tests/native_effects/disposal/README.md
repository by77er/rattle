# Proving the order of cancellation

An outer call acquires a guard, then asks to start. If allowed to continue,
it calls a second function that acquires another guard. The leaf receives
the third guard by value. Now the inner handler can refuse to supply a
byte. What must be released before its cancellation clause runs?

In [the program](main.rt) the three guards hold successively shorter
exclusive loans of one trace. Dropping a guard appends its digit. Returning
the leaf's loan lets its caller append 2 after 3. Returning that loan lets
the outer caller append 1. A missing guard, a second write or reversed
cleanup would give a different value. The destructor is total, has an
empty allowance and uses a sentinel for invalid digits or a full trace.
The proved call paths never reach the sentinel.

## What the future guarantees

The cancellation clauses apply even before the first poll. The leaf already
owns its guard then, so dropping it must leave 3. The middle and outer
guards come into existence on the first poll of their respective futures.
A separate phase records which point was reached.

| Phase | Last step before disposal | Trace on cancellation of the outer future |
| --- | --- | --- |
| 0 | Created but never polled | 0 |
| 1 | Asked to start | 1 |
| 2 | Handed the loan to an unpolled middle future | 1 |
| 3 | Entered the middle call and passed the leaf guard | 321 |
| 4 | Returned from the middle call and asked to finish | 321 |

Rattle checks this relation for arbitrary replies, including the handoff at
phase 2 even though the local driver normally polls the child immediately.
The normal postcondition permits 1 for an early refusal and requires 321
after the last request.

The executable also checks where the handler sees the trace. Refusing the
byte produces an inner cancellation with 321 already visible. Refusing
the start or finish request at the outer scope skips the inner exit clause.
The final trace is then 1 or 321 respectively. The other three runs
exercise a negative start reply, a negative finish reply and success.
These observations of handler control flow are runtime checks.

## What the owner can promise

[The scope tests](scopes.rt) work with the actual pinned `Scope` type.
For two nested scopes, `release` quantifies over all droppable request
and response types. If disposal returns, both actions and the child
satisfy their respective `Drop.dropped` predicates. Its termination condition
also covers any request or reply values of the four parameter types. The
panic condition admits a panic if one of those values or one of the three
captured fields can panic.

For the three operation signatures above, `cancel` is generic over the
child and all three callback environments. The test stacks these handlers
directly. The surface program also has an async block between scopes.
The proof of `cancel` gives all four drop
postconditions. Termination depends on the four corresponding termination
conditions. A panic requires permission from at least one of the four.
The generic `dispose` helper charges the aggregate's actual drop allowance.
A blocked destructor gives no proof that later cleanup ran.

The unpolled example owns a guard in the child and lends the three enclosing
guards to the callbacks. [Its proof](scopes.antt) follows the three handler
constructors to the original future, uses cancellation at its initial state
and proves that all four counters end at one. The borrowing choice matters.
A callback that moves a guard into its closure can expose only a trivial
drop predicate, which does not by itself establish the counter's value.
The generic guarantee always depends on what each type actually promises.

## Reproduce

Run `bash tests/native_effects/disposal/check.sh` from `rattle/` with the
development compiler, matching core and logic inputs and request extractor.
It checks both applications, requires unconditional native verdicts and
runs the executables. The negative cases remove a permission, termination
or panic condition, change the destructor and falsify cancellation at
multiple points. Each must produce its own expected failed goal.
