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
cleanup is needed. If consumers need a terminal event per publication,
the semantics would need to track each outstanding occurrence and mark
abandonment at actual unwind without charging or releasing it again.
Canceling every open request on the first refusal would contradict
`fallback`.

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
The check also requires four false statements to fail at their intended
declarations before replaying the original proofs through both kernels.
See [the recorded results](evidence.txt).
