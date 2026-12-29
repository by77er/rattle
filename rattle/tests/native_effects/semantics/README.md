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
skip both reads. These are the closed computations in `src/Trees.antt` and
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

## Comparing traces and executable results

Each workload in `corpus.py` builds a fresh computation and records an
independent expected answer and sequence of events. For example, when a
generator stops at its first yield, its trace ends with cancellation of
`Stream.emit(40)`. Finishing the generator resumes that request and emits
2 as well. The guard example suspends during inner cleanup. Outer cleanup
starts only after the harness supplies the inner response.

The cases cover clock shadowing, logging with forwarding, storage,
separate instances, recovery, retries, choice, generator completion and
early stop, async waits, guards, transaction commit and rollback, checkout
success, expiry and cancellation, and mixed direct and suspended effects.
The checkout model observes requests and receipts. It omits the internal
journal and refund protocol. Each case also runs with each observed
operation's budget reduced by one, expecting rejection at dispatch.

With `--native`, two adapters in `native_cases.py` expose computed bytes
as exit codes. The clock adapter replaces the test driver with three
reads under two nested handlers. The direct result is 20 + 5 + 20.
The mixed adapter returns the answer from a suspended input under a
direct clock. The interpreter waits for 41, resumes through the helper
and reads 1 from the clock. The suite checks Rattle's theorem, typing
and native verdict for each probe and compares the two executable
results with the interpreter. The detailed event traces are expectations
for the model alone. No event instrumentation is added to the executables.

### Reading the coverage matrix

Run `python3 -B matrix.py` in this directory to print the model results as
JSON. Each row in `model` names a guarantee, a perturbation to the program
or handler, and the precise rejection. For example, ignoring expiry causes
an unexpected authorization request immediately after the clock replies.
The check fails if the mutation changes the expected result, the event
oracle or the supplied inputs. It also fails if the first divergence
occurs at a different event or for a different reason. A missing handler
must trigger the specific machine diagnostic. These are interpreter
regressions. The `related_source_only` paths point to related Rattle
examples under `tests/native_effects` and confer no compiled coverage.

Run `python3 -B matrix.py --compiled` to also populate `compiled_clock`.
The full `check.sh --native` run includes this comparison. All three
controls implement the same reads of 20, 5 and 20, with an upper bound of
20 on each read. They expose the sum as the executable's exit byte.

| Control | Selection of the clock |
| --- | --- |
| `controls/original.rt` | Call the two concrete functions by name. |
| `controls/explicit.rt` | Pass a clock reference through a trait bound. |
| `controls/scoped.rt` | Install the outer clock and shadow it for one call. |

The first two sources must survive elaboration unchanged. The third
undergoes an independent routing audit and a kernel check of the four
handler arguments. The suite compares each verified executable's result
with the interpreter, then changes the outer clock to return 21. The
compiler must reject the return bound on that implementation and leave
no output bundle. The controls are local examples. The original control
does not represent an upstream library revision.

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

## Compositional accounting

Run `python3 -B account.py retries.json --emit /tmp/Policy.antt` from here.
The checker writes a new proof module only after AnTT checks every bound.
Use a fresh output file, or omit `--emit` to print the results alone.

The retry plan has three attempts. A successful decision calls its
continuation twice. A cancelled attempt releases a resource and never
runs its suffix. The enclosing handler joins those replies into one answer
before the next attempt. A worker also submits once. The bound for primary
submissions is six, and the bound for submissions on either instance is
seven. The eight possible sequences of decisions are exercised separately
against the reference machine.

Each function gets one pair `(fee, exits)` per selected operation. The pair
means that, given a continuation costing at most `k`, the computation together
with its continuation costs at most `fee + exits × k`. The number of exits
can exceed one. Counting just the fee would miss downstream requests made
by a second resumption.

| Plan | Summary rule |
| --- | --- |
| `{"request": "Choose", "resumes": 2}` | Pay one if this request matches the selector, then allow at most two exits. The default is one. |
| A request with a `handler` plan | Also pay for handler work once, excluding resumptions counted separately. |
| `{"cancel": "Choose", "cleanup": plan}` | Pay for the request and cleanup, then allow zero exits. |
| `[x, y]` | For summaries `(a,b)` and `(c,d)`, use `(a + b × c, b × d)`. |
| `{"either": [x, y]}` | Take the maximum in each component. This can overestimate when the maxima occur on different paths. |
| `{"close": plan}` | A delimiter returns at most once outside its scope, even if its body resumes internally more than once. |
| `{"call": "helper"}` | Reuse the named summary. Cycles are rejected. |
| `{"repeat": "attempts", "body": plan}` | Compose that many copies using a concrete natural input or literal. An empty list models doing nothing. |
| `{"spawn": plan}` | Charge the child's closed cost in scope `all`. Scope `initial` excludes children. |

Operations can be qualified with `@instance`. A selector without that suffix
prices all its instances. The scope in this file selects worker accounting.
Requests represented in the handler and cleanup plans are charged in either
scope. These rules are local to the model. Native meters have separate scopes.

`src/Budget.antt` defines `runs` independently of the summary calculation.
A paid operation can execute any list of permitted suffix traces up to the
declared multiplicity. Each trace may make a different branch choice.
`sound` proves the affine bound for every such trace. `within` specializes it
to a closed computation. `Models` links an accounting plan and a typed
request tree for every choice of caller costs. `through` composes those links
and `transfer` transports the bound. `demo_link` and `demo_limit` check this
connection on the example with two replies.

The generated theorems apply to plans. Establishing a bound for some other
program requires checking the link to that program. In particular, the plan
author must justify the multiplicity, coverage of handler work and cleanup,
and where a delimiter really produces at most one answer. The translator
from JSON and selector projection are outside the proof. The model assumes
finite acyclic summaries. It rejects unknown operations, missing callees,
recursive summary dependencies, repeats above 1024 and counts wider than
512 bits. It does not infer arbitrary loop invariants or model thread races.

## From structured source to a candidate native policy

From `rattle/`, the following commands analyze the same source twice. The
first check proves a bound for the structured request skeleton. The second
checks the inferred limit against the linked program using the native meter.
The second command needs the development compiler, matching core and Linux
logic, and the request extractor.

```sh
dir=tests/native_effects
tmp=$(mktemp -d)
python3 -B "$dir/semantics/source.py" provider="$dir/scoped/provider.rt" \
    app="$dir/scoped/client.rt" -o "$tmp/source"
python3 -B compiler/cli/scoped/check.py --core provider="$dir/scoped/provider.rt" \
    app="$dir/scoped/client.rt" --policy "$tmp/source/policy.json" -o "$tmp/native"
"$tmp/native/checked/app"
```

The inferred limit is one request to `provider::Tap::observe`. Changing
`read(42)` to `read(read(42))` makes it two. The scanner tracks direct
request identities, instances and call sites using the scoped frontend.
It traverses arguments before their enclosing call, shares named summaries
across calls, and treats adjacent if/else blocks as alternatives. It allows
each site to be skipped, so early returns and short circuits can cause
overestimation. The operation selectors in `policy.json` aggregate instances.
`plan.json` additionally bounds individual instances. `sites.json` records
the source lines. The order of `operations` in the plan gives the numbering
of events in `Policy.antt`.

The accepted source fragment is direct, acyclic, scoped free functions.
The scanner rejects callbacks, unknown calls, loops, recursion, unrecognized
requests and unsupported macros. It assumes ordinary direct-return handler
methods, passive handler construction and no implicit calls back into
effectful functions. The source skeleton excludes work inside handler
methods, compiler-generated calls and destructors. These assumptions are
why the independent native check matters.

`src/Source.antt` defines the typed `Executes` relation between a skeleton and
a computation tree. Call arguments and instance data can remain in the
request index. A label projection picks the priced operation. The `call` rule
lets the caller's suffix depend on each reply separately. The `corresponds`
proof establishes a `Models` link by induction on that relation. The generated
theorem covers every related tree with at most one reply per request.
This checks the structured lowering from `Code` to `Plan`. The extraction
from Rattle text into `Code` remains outside that theorem. A successful
source check alone cannot certify an executable.

Run `bash check.sh --native` to pass the inferred policy to the native
checker and run the checked cross-crate Tap program. The test then adds
another silent call under the same policy. The verifier must reject it
before publishing a checked artifact.

## Checking where a request went

The request count alone cannot distinguish two clocks. The shadowed
`expired(10)` in `clock.rt` must read the inner clock. The next call must
read the outer one. To audit the source files in a bundle produced by
`scoped/check.py`, pass the original inputs again in dependency order.

```sh
python3 -B route.py /path/to/bundle \
  provider=../scoped/provider.rt app=../scoped/client.rt --emit /tmp/Routes.antt
```

The auditor shares the source tokenizer and declaration boundary helpers
with the scoped frontend. It independently visits function bodies in
declaration order, subtracts locally installed handlers, and derives each
callee's hidden parameters and borrow modes. It compares the emitted token
stream and the effect, instance, request and row records with that
reconstruction. Each actual receiver and forwarded argument becomes an
edge in the certificate. AnTT checks that the variable supplied at every
edge is the nearest binding for that instance. `check.sh --native` audits
the cross-crate bundle. Use `route.py --kernels` to replay a bundle's
route certificate with both kernels.

In [forward.rt](../scoped/forward.rt), the two bindings
`Left => forward Right, Right => forward Left` swap the counters for
one call. Looking up either target in the same group would create a
cycle. [Routes](src/Routes.antt) keeps each group intact in the proof.
It shows by induction that lookup agrees with installing every binding
against the same outer dictionary. A missing outer binding cannot be
filled by a sibling. When a forward reaches a function parameter, its
borrow requirement follows the target into the inferred row.

[Both kernels](forward-kernels.txt) checked 23 receiver arguments and
five axiom-free statements. To reproduce that check from this directory,

```sh
python3 -B - <<'PY'
from route import Audit, certificate, CLAIMS, verify
from test_route import lowered
edges = []
for client in ("forward", "loop", "instances", "clock"):
    audit = Audit()
    audit.check("app", *lowered(client))
    print(client, len(audit.edges))
    edges.extend(audit.edges)
verify(certificate(edges), statements=CLAIMS)
PY
```

The [forwarding bundle](counter-kernels.txt) also passed on its own
with twelve arguments after native compilation. The executable returned zero.

The negative tests include an incorrectly shadowed variable, a sibling
substituted for an outer variable and an absent forwarding target.

This check targets the direct-call fixtures with callees declared before
callers, simple initializer expressions and plain tokens. It excludes
generic source functions, imports, callbacks, suspension and inferred
allowance edits. Handler methods and contracts are compared as tokens
after inserting implicit receivers. Parsing, name resolution, choice of
edges and their numeric encoding remain trusted. The certificate says
nothing about generated machine code. The ordinary Rattle checks still
establish ownership, contracts and the native verdict.

### Qualifying two identical method names

The [module provider](../scoped/modules.rt) returns a pair of readings.
The source accounting pass prices `provider::a::Source::read` and
`provider::b::Source::read` independently. Each has a budget of one.
The native checker verifies both selectors and the consumer's tuple match.
Its rule for extracting a field covers a successful projection and a fault.
Neither path invokes a method. This rule proves no extra charge for field
extraction and makes no claim that an invalid projection succeeds.

The negative control adds one discarded read of the first source. The
inferred budgets become two and one. Under the original limits the native
checker rejects the first bound, even though the returned tuple is unchanged.
Instance suffixes in the source plan refer to the requested labels. The
native policy aggregates those labels by resolved trait and method slot.

### Reusing a request bound

The direct accounting command also writes `summaries.json`. Look up
a function and an operation selector. A cost of 2 and an exit coefficient
of 1 mean that a suffix costing at most *k* raises the combined bound to
2 + *k*. The named declaration in `Policy.antt` proves this for every
continuation budget. The checker refuses a modified summary that prices
the provider's request at zero.

The proof uses [exported](src/Source.antt) to turn a source-model witness
into a reusable bound. The [iteration rule](src/Iteration.antt) consumes
just such a bound. A step may decide to stop or return a new state for
the next iteration. With at most one resumption crossing the step boundary
and an input fuel of *n*, the recursive computation costs at most *n*
times the step charge. No assumption of success or equal costs across
states is needed. A step that forks its caller must first account for
those branches.

The theorem applies to the tree model. The direct extractor still rejects
a source loop or recursive cycle without a checked measure. The native
request checker separately verifies the supported aggregate selectors.
The instance suffix denotes the requested name. It does not identify a
particular runtime handler object or grant a per-object executable bound.

### What lowering preserves

[Lower.antt](src/Lower.antt) defines a direct language with values, calls,
operations and nested handler installations. Its source interpreter threads
state through calls. Its translator produces an operation tree with an
explicit handler in every request. The result type indexes both sides.
`correct` proves equality of both the answer and final state for arbitrary
typed environments and state transitions. `verified` carries an operation
protocol and its final state guarantee back to the source interpreter.
Removing the installed dictionary leaves a type-correct transformation
that fails `correct`.

This language begins after operation resolution. Its representation of
a handler installation is an environment transformation. Rattle separately
checks actual borrowing and evaluation of initializer expressions. The
theorem does not verify the Python parser or identify arbitrary Rattle MIR
with a tree. For the cross-crate Tap example the suite also checks the
initial and all-thread native policies against the same executable.

### Keeping the arms of a choice separate

In [branch.json](branch.json), cancellation writes twice during cleanup.
The other arm resumes twice and writes once after each reply. Both arms
cost two writes. Summarizing the helper by separate maxima gives two
writes and two exits. Composing those numbers with one write per exit
would reserve four writes.

When the compact estimate exceeds the budget, the checker tries the
`peak` rule. It first computes the suffix cost, then gives that same cost
to each arm and takes the larger result. `closed_cost` records the
result for the complete plan. Keep using `cost` and `exits` for the
conservative summary with an arbitrary caller. The proof covers every
run of the supplied plan. It does not infer which conditions on data
in Rattle are satisfiable.

### Suspending a caller

Suppose a request costs one unit and two callers have saved resources.
Canceling must release the inner resource before the outer one. If each
release costs the current stack depth, cancellation needs 1 + 2 + 1
units. An immediate reply needs just one. The `nested` proof in
[Suspension.antt](src/Suspension.antt) checks both exits. The `restored`
example issues a second request after the inner call returns. It sees the
outer dictionary and only the outer guard.

The source describes a call using its result type, its normal continuation
and a guard for cancellation. Lowering puts a concrete dictionary entry
and a stack of guards on each node of the existing operation tree. The
`exact` theorem equates source and target obligations for every typed
caller and saved stack. A reply has the type of the requested operation.
Its continuation must work for every reply and state satisfying the
operation's postcondition.

The machine charges a request when it parks. Waiting again leaves the
charge unchanged. A reply consumes the pending request and enters its
continuation. Cancellation discards that continuation and unwinds the
stack. Before each release, the ownership predicate must hold in the
state left by the preceding release. Each destructor has its own state
transition, cost and release guarantee. The `verified` theorem preserves
these obligations and the budget through every finite execution prefix.
From any reachable suspension `cancel_all` establishes the cancellation
postcondition and the bound after cleanup.

This model covers finite, one-shot computations. It takes operation
contracts, ownership predicates and terminating destructor transitions
as parameters. A source proof must establish the obligations, including
the release guarantees. Relating those parameters to specific Rattle
loans, generated future layouts and machine code remains a separate
proof obligation. The waiting rule permits indefinite delay.

### A single check for direct calls, state and cost

[Direct.antt](src/Direct.antt) connects the typed expressions in
`Lower` with the accounting plans in `Source`. In its example a scope
swaps two handlers using the same outer environment for both lookups.
The first reply decides whether to ask the second handler. The final
call uses the restored outer handler and the counter left by the inner
calls. With the identity environment the answer is false and the
counter ends at three. With two false entries the middle call is
skipped. The last call sees counter one and answers true.

`Outline` relates an expression to a finite plan of calls and choices
before any handlers are installed. Every possible reply must lead to
a continuation covered by the plan. Different replies may select
different arms. `executes` constructs the corresponding execution
witness for the lowered tree in any environment. `agreement` proves that
the preconditions for an expression and its tree coincide, including
the obligation to handle every reply and resulting state allowed by
the operation contract.

`checked` combines those facts. Given a valid outline, a sufficient
budget, a source protocol proof and a state transition satisfying each
operation contract, the lowered interpreter produces the source answer
and final state, satisfies the result predicate and stays within the
budget. The charge follows the same state transitions as the interpreter.
It can therefore account for different replies to repeated requests.
The bound also composes with a suffix whose price depends on the answer
and final state, provided the suffix has a uniform upper bound.

The theorem assumes finite expressions and one reply per request.
Prices are nonnegative and depend on the source operation tag. A caller
supplies the outline and proves coverage, including for higher-order
continuations. Installation is a pure dictionary transformation. The
proof starts after name resolution and does not establish a translation
from arbitrary Rattle syntax, ownership safety of handler initializers
or the machine cost of executing a handler. The model suite rejects
a cap of two on the three-request example.

### A direct handler answering a suspended request

[Mixed.antt](src/Mixed.antt) checks one boundary between the two models.
Suppose a request is parked with a saved stack and a continuation. Its
publication has reserved a fixed budget. A synchronous handler may use
other operations, with its own dictionary and prices, to produce the reply.
The caller and handler share state.

`resume_checked` requires a direct outline that fits the reservation and
a proof that the handler meets the parked operation's contract. It derives
a resume step using the lowered handler's reply and final state. The
continuation is safe with the original reservation still charged. The
actual direct cost plus the caller's previous spend also fits the cap.
Unused credit is never refunded. The suite rejects a handler allowed to
overspend by one and a continuation restarted with the old state.

This theorem starts at a safe parked request. It cannot establish that
the frontend selected the right handler, that the concrete frame contains
the modeled loans, or that an arbitrary handler can itself suspend.

### Repeated dispatch and cancellation

`Mixed.verified` starts from a checked suspension expression, an empty
stack and zero spend. Each finite execution prefix projects to the
corresponding suspension steps with the same state, saved stack and
continuation. The proof tracks two amounts. Publication reserves credit
for a handler. Polling leaves both amounts unchanged. A reply adds the
direct handler's actual cost to spend. Cancellation retains the reservation
and cleanup adds the destructor cost to both amounts. At every prefix,
spend is at most the reserved total, which is at most the cap.

The suite tries charging one unit on each wait and omitting the reservation
for cleanup. Both fail in `simulate`. A path can contain any finite number
of waits. This safety result does not show that waiting terminates or that
linked coroutine executions can always be decoded into such paths.

### Can a handler keep the computation running forever?

A cost cap alone cannot rule out a loop of free steps. In this model,
`Mixed.no_spin` rules out an infinite execution in which every position
is followed, after some finite delay, by a non-poll action. The delay can
be zero and need not have a uniform bound.

The proof orders phases by the work still to do. Publishing moves from
a request to its parked continuation. Dispatch selects a strict subtree
for the actual reply. Cancellation switches to the saved stack, and each
disposal removes its first frame. `accessible` proves this order is
well founded. `decreases` checks every non-poll action against that order.
The suite rejects treating an unchanged parked poll as progress.

The model treats each direct handler and destructor as a total operation.
The theorem leaves open whether a linked implementation can loop inside
one of these operations, whether the scheduler eventually replies or
cancels, and whether a particular program can get stuck.

### Which resources did cancellation actually release?

Suppose the inner and outer guards each release a reservation, with
identical changes to state and identical prices. Checking only the final
state and price would miss a reversal of those guards. `Mixed.log` reads
the resource from each disposal action. `Mixed.ordered` proves that during
cleanup the log so far followed by the remaining stack is exactly the
original stack. The suite rejects a missing log entry.

For every parked request reached from a checked expression, including
after earlier resumptions, `Mixed.cancel_trace` constructs a path that
cancels and finishes cleanup. It also proves that **every** complete
cleanup from that cancellation disposes the saved entries once each,
innermost first, and reaches the state, reservation total and actual
spend calculated by running the destructors in that order. The canceled
contract holds and both totals fit the cap.

This counts entries in the modeled stack. Proving that a linked frame
contains each live resource exactly once requires a separate argument.
A future dropped before its first poll has no parked request in this
model and lies outside the theorem.

## What a suspended call exposes

In [Continuations](src/Continuations.antt), a call publishes its instance
and arguments once. The innermost matching handler sees the request. A
handler that forwards it leaves the charge at one. A clause that makes a
fresh call publishes again, starting outside its own handler. A reply has
type `R i` for this specific request. It reinstalls the handler before
running the rest of the computation. Normal return applies the handler's
return clause, which can change the answer type. Refusal skips both the
saved computation and that return clause.

For example, `interrupted_clause` suspends with guards 3 and 1. Its clause
acquires guard 7 and calls out. When the outer handler refuses, cleanup runs
7, 3, 1. Swapping the saved guards gives the same answer and final state
but a different trace. Similarly, discarding a reply and returning false
costs one request more than returning false immediately.

[Delimiters](src/Delimiters.antt) checks typed lookup through a stack,
including distinct instances with the same reply type. [Observations](src/Observations.antt)
projects mixed machine paths onto traces. An internal poll can be silent.
An externally triggered poll records its wake token. The scheduler supplies
these annotations. The model assumes no eventual wake. The source trees
are well founded and the functions interpreting requests and cleanup are
total. The one-shot choice here returns a decision to the machine. It
doesn't expose a callable continuation to a clause.

The model takes resolved instances, installed handlers, live guard order,
drop behavior and cancellation preconditions as inputs. In particular,
`Mixed.unpolled` starts with a safe list of constructor arguments to drop.
It doesn't derive that list from the constructor. Showing that compiled
frames supply those inputs and that executable polls have the recorded
causes remains a separate obligation.

## A single outstanding reply

[Permit](src/Permit.antt) follows one dynamic suspension. A poll can leave
it pending, a reply transfers control, and cancellation requires a
disposable permit. The two directions of the trace proof characterize
every successful sequence as pending polls at one address followed by at
most one transfer. No action succeeds after that transfer. A mandatory
permit can leave the live state only by returning a typed reply.

The argument concerns finite traces. It allows the handler to wait
indefinitely. Each new request needs a fresh permit, even when a loop
reuses the same frame address. Establishing that the implementation
issues fresh permits and discharges the cancellation contract still
requires the concrete ownership proof.

## Reusing the same port

[Visits](src/Visits.antt) follows one exclusive port over a finite trace.
The number of earlier publications identifies a new request. The number
of earlier deliveries and revocations identifies the request being retired.
Their difference is one while a request is outstanding and zero otherwise.
The proof covers arbitrary forwarding depth and repeated visits to the same
address. The numbers are part of the proof and take no space at runtime.

Only the innermost waiting site can receive an answer after it has traveled
back through every relay. A refusal requires a disposable handler. An
enclosing driver can still cancel an unfinished computation. A terminal
adapter that returns Pending without doing any work emits no further event
in this model. The model does not prove that every Cell operation in a
linked application implements these transitions.
