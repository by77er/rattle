# A reference semantics for scoped effects

Run `bash tests/native_effects/semantics/check.sh` from `rattle/` with Python 3.10+
and `build/antt`. Set `ANTT` to an absolute path for another checker. The suite runs
the step machine, checks the formal core without cached interfaces and verifies
rejection of an understated budget and a mismatched response type. The only
native extension enabled by this project is `nat`. It declares no axioms.

## From a request to a result

Suppose a helper asks for a Boolean. Its caller reads a number and adds one if
the helper returned true. Interpreting the Boolean both ways and summing the
answers, with every read returning 41, gives 83. The helper only asked once.
There were two reads. Cancelling at the Boolean would cost one request and
skip both reads. These are the closed computations in `src/Lib.antt` and
`test_schedules` in `test_machine.py`.

The formal computation type `Tree I R A` uses a request index `i : I` that
includes the resolved operation, instance and arguments. Its response has
type `R i`. The tree is well founded. A whole computation has one of two forms.

- `done a` returns a value in `A`.
- `ask i k` requests `i` with a continuation from `R i` to another tree.

Calling a helper is sequencing with `bind`. Handler clauses yield an answer
in `B`, which can differ from `A`. The reduction rules are

```text
bind (done a) f       = f a
bind (ask i k) f      = ask i (λ r. bind (k r) f)
handle ret op (done a)  = ret a
handle ret op (ask i k) = op i (λ r. handle ret op (k r))
```

The second rule explains why suspended callers are part of the continuation.
The fourth reinstalls the handler on resumption. The operation clause itself
runs outside that handler, so an operation it performs can reach an outer
scope. Treat two trees as observationally equivalent for a family of handlers
if every handler in the family yields the same observable answer on both,
including its state and trace when those matter.

The proofs include associativity, identity and transparent forwarding.
`direct_is_deep` and `direct_bind` connect an explicitly passed, deterministic
reply function to deep handling through a caller. `discharge` proves that
handling one part of a disjoint row and then handling the remaining requests
agrees with a combined direct handler. `eliminate` allows the interpretation
itself to use operations in that remaining row.

`substitution` allows any direct handler satisfying the response law.
`preserves` generalizes this to state transitions. The caller must establish
each precondition and be correct for every reply and next state permitted by
the postcondition. The handler must establish that postcondition for every
permitted input state. These are hypotheses to discharge for a real handler.

## Stepping a live computation

`machine.py` represents a program by term constructors. Host functions build
the next term at each call. Run this example from this directory.

```python
from machine import Call, Done, Handle, Machine, Operation, Request, direct, key

read = Operation("input.read", int)
body = Call(lambda: Request(read), lambda n: Done(n + 1))
program = Handle(body, {key(read): direct(lambda _: 41)})
assert Machine(program).run() == Done(42)
```

A configuration consists of a term, a stack and a trace. Every step uses a
single rule selected by the term or top frame. The host functions must be
deterministic for a deterministic run.

| Term | Transition |
| --- | --- |
| Call | Push the caller's suffix and enter the callee. |
| Handle | Push the delimiter, its clauses and its return clause. |
| Request | Check the precondition, charge one event, then split the stack at the nearest matching instance and operation. Save the suffix including the delimiter. Execute the clause outside it. |
| Resume | Check the reply, install a return point and restore the saved suffix. Supply the reply as the result of the request. |
| Done | Execute the next suffix, handler return clause or resource cleanup. An empty stack means completion. |
| Cancel | Consume an eligible fresh continuation. Skip ordinary suffixes and return clauses, disposing of explicit resources from innermost to outermost. Return the supplied answer to the cancelling clause. |

A clause must dispose of its continuation before returning. `once` requires a
single resumption. `optional` also allows explicit cancellation. `sequential`
permits further resumptions after the previous one completes. Mutations persist
between calls. A repeatable continuation cannot capture an explicit resource,
pending cleanup, live clause or resumption point. Reentrant use fails. The
machine conservatively rejects cancellation crossing a live clause, resumption
point or cleanup. It models resources explicitly. Arbitrary Python callbacks
are trusted to represent their captures faithfully and terminate per step.
Rattle's borrow and move checker remains responsible for actual source
ownership. The machine neither infers loans nor certifies host code.

A closed boundary rejects an unhandled request. A key listed in `expose`
instead gives a suspended ticket. Supplying that precise ticket with a valid
response resumes the computation once. Waiting costs nothing. An incomplete
cleanup can itself suspend and delay outer cleanup. `OutOfFuel` is a finite
observation, leaving the machine runnable. Divergence means infinitely many
steps with no terminal observation. No finite timeout establishes divergence.

`Step`, `View` and `prefix` in AnTT specify finite observations of an arbitrary
transition function up to the next suspension, cancellation or completion.
`monotone` proves prefix costs cannot decrease. `waiting` proves that a pending
ticket accrues no extra charges. This abstract machine and the Python stack
implementation have no mechanized refinement proof between them.

## Counting requests

The Python trace counts a fresh request on each dispatch. Passing through an
unrelated handler preserves the same request. Explicitly requesting again
from a clause incurs a second charge. Handler code and cleanup use the same
accounting. The runtime limit check rejects an offending trace. Proving a
limit for all runs needs a separate argument.

The formal `cost` uses a fixed schedule of replies per request index and a
nonnegative price. The sum over replies is zero on cancellation. A caller
can attach an ending cost to each returned value. `cost_bind` shows that the
cost of a suffix is exactly that ending cost and `budget` permits replacing
it with an independently proved upper bound. This theorem assumes the listed
schedule and prices. Account separately for any handler work outside that
model. It says nothing by itself about optimized executables, other threads
or the correctness of the source elaborator.
