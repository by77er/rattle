# When an operation clause is interrupted

An authorization handler asks a second service for a risk limit before deciding
what amount to return. Who releases the inventory if that service refuses?

[Clause.antt](Clause.antt) checks three executions of the C1 source semantics.
The guard digits identify the risk check (3), inventory (2) and order (1).
Each release appends its digit to the state. The handler's risk policy is
an input to the model, set to refuse ticket 7 and admit ticket 8 in the
two examples corresponding to [permit.rt](permit.rt).

| Theorem | Risk decision | Authorization | Result | Releases |
| --- | --- | --- | --- | --- |
| `granted` | Reply 40 | Reply 40 | 41 | Normal 3, 2, 1 |
| `interrupted` | Outer handler refuses | No reply or cancellation event | Outer cancellation | Unwind 3, 2, 1 |
| `fallback` | Closer handler refuses inside the clause | Reply 9 | 10 | Unwind 3, then normal 2, 1 |

The two refusals have identical observable prefixes through release 3.
In the interrupted case control never reaches the decision about resuming
the authorization. The nested request carries both the clause's guards
and the saved caller's guards. For any ticket, initial state, two guard
lists, continuation and return clause, `abandoned` proves that this refusal
unwinds the concatenated lists in order. This counts guard occurrences.
Uniqueness of ownership is a separate obligation.

Both publications cost one request each even when interrupted.
`charges` shows the completed interrupted trace has one authorization
issued and zero resolved. A ledger can bound the number resolved by the
number issued, but equality at termination would fail. No extra physical
cleanup is needed. Canceling every open
request on the first refusal would contradict `fallback`.

## Observing the cut

[Unwind.antt](Unwind.antt) adds an observation to C1 without changing
the source language, lowering rules or evaluator. It derives the cut
from the nesting of handlers, since the trace through refusal alone
does not reveal which continuations have been discarded.

The proof maintains a stack, youngest publication first. A relay keeps
the top occurrence. A reply or refusal closes that occurrence. When a
handler refuses, `decision` records the remaining stack of its delimited
body as abandoned. When this body is part of a larger computation,
`seq` appends the older callers as a protected suffix. It preserves the
local cut even for operations inside a clause. Here is the stack just
before each decision.

| Theorem | Refused | Abandoned, youngest first | Protected |
| --- | --- | --- | --- |
| `crossed` | limit 7 | authorize 7 | none |
| `retained` | limit 7 | none | authorize 7 |
| `two_frames` | authorize 99 | limit 7, authorize 7 | none |
| `same_key` | second enabled | first enabled | none |

Only the discarded prefix receives abandonment markers, immediately
after refusal and before existing cleanup. The stack identifies an
occurrence by position even when two keys are identical. No key
comparison, fresh identifiers or extra destructor calls are required.

For every C1 source, environment, drop function and initial state,
`conservative` proves that erasing the markers restores the same answer,
final state and full event sequence. Its stack check requires every
terminal observation to match the top occurrence and the final stack
to be empty. For every operation price, `accounting` proves that the
original charge equals the price of replies, refusals and abandoned
occurrences together. The markers themselves cost zero. These are
proof observations only. Neither backend emits markers.

## Compiler boundary

The Rattle file is a negative test. Both the coroutine and local backends
use synchronous operation callbacks. Previously, the row check missed the
request in the callback and reported no request for `Risk.limit`. Adding
another visible request in the body let the untranslated callback reach
MIR checking, where `Risk` was out of scope. Both frontends now diagnose
`cannot suspend for Risk.limit inside an operation clause` in either case.

Hiding the request in a helper still fails MIR checking because the callback
does not supply the helper's second argument. A request in a return arm
passes MIR checking on both backends. That arm runs after the inner handler
exits, so it cannot decide whether to resume the suspended authorization.
These probes do not establish execution of the C1 example as native code.

## Check

From the Rattle project root with the compiler, core interfaces, AnTT and
`antt-core` built, run

```sh
python3 -B tests/native_effects/continuations/source/clause/check.py
```

Set `RATTLE` and `ANTT_CORE` to override the compiler and kernel checker.
The check also requires seven false statements to fail at their intended
declarations before replaying the original proofs through both kernels.
See [the recorded results](evidence.txt).
