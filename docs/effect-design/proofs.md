# What a caller can actually prove

Independent evaluation of [the study plan](METHOD.md) against `22f14d214`. Its only change from `cf1105324` is CI configuration. Links below refer to that source tree. Cases marked **derived** are deductions under stated assumptions. I inspected code, tests and prior local results. I did not run a new Rattle build or machine proof. The small models at the end were executed separately.

## Recommendation

Keep direct trait calls as the default. Publish optional checked summaries for events and protocol transitions under an explicit observation policy. Trial resumable operations against a handwritten state machine for one cross-function example before committing to open rows or a new runtime. These decisions are separable. A row can abstract over requests with no general control transfer. A hand-lowered one-shot state machine can have a closed signature. Neither supplies the missing quantity theorem.

**A** means existing dictionaries, direct control, closures, AnTT contracts and manual proofs. Include the fork's optional request checker wherever it already proves the desired statement. **B** adds compiler-owned policy elaboration and compositional evidence while retaining ordinary control. **C** adds scoped operations, resumptions and inferred open rows. Where C needs B as well, charge it for both.

The criterion is the least machinery giving the *same* proposition to separately compiled clients. AnTT can express much more than the current automation proves. Failure of a tool to find an invariant is different from a counterexample. Conversely a fact erased by the observation function cannot be reconstructed from observations alone, with unlimited proof effort.

## Establish the observation first

1. **Permission.** A limit bounds Rattle's chargeable operations. An empty allowance still permits ordinary memory accesses and atomics. It does not prove mathematical purity, a call count or termination. [Examples](../../rattle/tests/native_effects/rows/src/lib.rt)
2. **Behavior.** A pre/postcondition relates states on specified exits. A normal-return postcondition alone cannot bound a prefix that never returns. Conditional termination and safety obligations still matter. [Retry contracts](../../rattle/tests/native_effects/retry/src/main.rt)
3. **Request.** An event must have a defined charge point. The proposal charges a resolved dispatch before its reply, including a call that never returns. Distinguish a failed lookup, entry, reply, completion of an external action and the caller learning of completion. The [request checker](../../rattle/compiler/cli/requests/README.md) already has several different meters. Its Python diagnostics are not certificates. Scalar certificates check a separate interpretation of selected MIR. Named machine proofs normally follow helpers on the initial thread up to dispatch, skipping handler interiors and callbacks. Global mode tracks matching calls across all threads including inside handlers.
4. **Native.** The backend justifies an observed Linux behavior via a linked MIR witness under the [threat model](../../rattle/docs/THREAT_MODEL.md). A bound on the witness's internal dispatches does not require those dispatches to appear as assembly instructions. A real external-service guarantee needs a model or assumption about the provider.

## 1. Two clocks, aliasing and recursion

[The fixture](../../rattle/tests/native_effects/rows/src/lib.rt) calls left then right in `both`, selects one in `choose` and allows a false branch to contribute no permission in `bypass`. [The diagnostic tests](../../rattle/compiler/cli/requests/tests/check.py) expect one per formal role and two total in `both`. They explicitly expect incomplete analysis for [the recursive example](../../rattle/compiler/cli/requests/tests/limits.rt).

**A.** Name both inputs. Permission union remains sound when the inputs alias. For a provider-specific counter one can require instrumented mutable state and prove its change on return. Replacing two shared references by distinct exclusive ones restricts accepted calls. It does not solve the original problem with arbitrary shared clocks. A hand proof about resolved calls can count two independent of any instrumented handler.

**B, derived.** Export the multiset L + R. Given a checked binding ρ from formal roles to charged identities, the cost to x is the sum of all coefficients whose role maps to x. Both(L=x,R=x) costs two at x. For a branch, join *after* substitution, or retain symbolic alternatives. Choose(x,x) always costs one on normal completion assuming both dispatches are available. Summing componentwise upper bounds of each role after forgetting branch correlation gives two, safe but unnecessarily weak. If identity is unknown, admit aliasing, partition cases or require an explicit separation premise. Never silently assume disjoint identities.

For `again(clock,n)`, the body charges before checking n. A prefix bound satisfies T(0)=1 and T(n+1)=1+T(n), hence T(n)=n+1 over mathematical naturals. At n equal to the largest u64, the proposed bound does not fit a u64. By contrast `repeat` costs at most n. The induction step reserves n for the recursive call after spending one at argument n+1. Diverging dispatch still spends one and precludes later calls. This is a bound, not a guarantee that recursion has enough stack. A contract and decreasing measure can justify recursive proofs. A cyclic table whose entries cite themselves without induction cannot. Mutual recursion needs a checked group invariant, or an explicit conservative fallback for the whole strongly connected component.

**C.** Distinct lexical instances let callers address clocks independently. Two installed clock handlers may still forward into a single provider. A row with distinct labels describes two addresses for routing, with no proof of two provider budgets. The negative mutation is a shared provider under distinct wrappers. Choose B only when client requirements are about the provider or frequency. A already handles permissions.

## 2. A callback used twice

[The actual pair](../../rattle/tests/native_effects/callbacks/src/lib.rt) executes F, G, F and requires both callback preconditions. The caller checks permission containment in F ∪ G. A repeated union is idempotent. Sequential addition is not.

**A.** Existing forwarding already works here. For a quantitative proof, distinguish calls *to* F from events *inside* it. Two invocations via the first argument are syntactically evident, yet three target the same callback if G aliases F. To derive a bound on writes, require bounds for their interiors under the same meter. One can expose explicit state in callback contracts, or reason over the machine tree. A silent callback has no distinguishing final value from which to infer its invocation count.

**B, derived.** From a uniform upper bound f for each invocation of F and g for G, obtain 2f+g even on prefixes, since unused suffixes have nonnegative cost. With f=2, g=1 this gives five. A fourth call to F yields a bound of seven. A bound greater than five is inconclusive unless a feasible path actually spends six or more. If F spends two only on its first call and then zero, a state-indexed summary can prove a sharper result. An Fn reference does not imply referential transparency or allow copying every resource needed by its effects. With mutable callback state, prove the postcondition of each invocation reestablishes the next precondition, including interference through G. A single-use callback cannot be used twice without extra evidence or a constructor producing fresh ones.

**C.** An open row allows separate compilation over unknown operation sets. It supplies neither multiplication nor the state proof. If a handler resumes twice at a request inside the first F, the rest of F, G and the final F can be revisited. The direct formula assumed ordinary returns. Either restrict the callback interface accordingly or parameterize its summary by the continuation contract and resumption strategy. Extending the syntax while retaining a stack-shaped proof for an escaping resumption would be unsound.

## 3. Then::poll, disposal and where a right lives

[Then](https://github.com/by77er/rattle-service/blob/main/service/src/then.rt) stores an Option containing a step. Pending leaves the step alone. Ready calls `self.step.take().unwrap().step(middle)`. The reviewed source blob was `70b8949f04b2b47f84cef38f88ab40ac50013f4d`. A previous *local* patch extended AfterStep on Ready with `now_step ≡ None`, reusing the Option.take postcondition and joined state in the advance and finish proofs. The patch is distinct from current upstream. The [fork's earlier experiment](../../README.md#what-changed-in-two-libraries) reduced eight strengthened explicit permissions to two. The original libraries had not explicitly promised those eight limits. The 29 fewer lines of proof code came from separate manual refactoring. The fresh service consumer probe on the current binary failed both permission checks. Treat the reduction as historical only. There is no measurement there of inferred lifetime protocols.

**A.** Existing state predicates can prove this slot is empty on Ready. Taking a constant callback, dropping it and returning the correct constant can satisfy emptiness and the same extensional result. This is a counterexample to that conjunction in isolation, not a claim that this edit verifies against an arbitrary generic `gives` relation. Conversely a duplicable callback might be copied and invoked twice while producing the expected last result. At most one invocation per poll also permits an invocation on every Pending poll.

**B, proposed.** Give each installation κ a single credit and specify that every dispatch charged to κ consumes its credit, including copies. At prefix granularity maintain

    in_slot + in_local + spent + relinquished = 1.

Each variable is zero or one. Creation funds the slot and Pending preserves it across an unbounded number of polls. Take moves the credit into the local. Dispatch moves it to spent before a reply. Cancellation before dispatch may move it to relinquished under a checked cleanup protocol. Returning Ready requires spent = 1. A nonreturning callback has still consumed the credit. A repeated Pending trace obeys safety but says nothing about progress. To derive the simpler poll-boundary formula `calls + [slot is Some] = 1`, restrict it to normal live poll boundaries before disposal and prove calls = spent. The intermediate state after take falsifies the shorter formula if imposed at every step.

Specify which events count. A helper calling an explicitly forwarded copy on behalf of this installation must be covered. An unrelated invocation of the same callback value in another future need not count. A policy forbidding *any* invocation of a shared resource needs a different key. When authority crosses an opaque boundary require a checked transfer summary. On losing the association, conservatively charge possible targets or fail the proof. Counting only a privileged syntactic site lets an unmetered copy bypass the policy.

**C.** A one-shot resumption can prevent re-entering the same frame. It neither prevents issuing another operation from a fresh frame nor proves a handler called a callback. Cancellation requires the actual drop permissions of retained fields. [Holding](https://github.com/by77er/rattle-service/blob/main/service/src/holding.rt) illustrates a second mismatch. Swapping the two drops preserves permission union and a final conjunction that both were dropped, but violates the intended order. Observe completion of the future's destructor before entry to the retained value's destructor if that is the promise. Fault or cancellation during cleanup needs explicitly defined obligations. Prefer A for state facts, B for observed lifecycle claims.

### Review finding on origin versus unique right

An origin selects a family of events. A unique right constrains who can spend. Neither implies the other. A single correct right can be used to authorize an off-meter action unless the action-to-credit correspondence is proved. Two individually unique rights issued for the same transaction do not establish at most one authorization per transaction. Require a minting invariant per key, conservation on split/transfer, and coverage of all charged dispatches. Distinct abstract instances are not distinct physical resources. Never use memory address as an unqualified lifetime identity across moves, reuse or zero-sized values. A local, compiler-generated ghost name is enough when the bound concerns one installation and the association is checked. For an aggregate count of all dispatches, a trace bound needs no unique capability. Do not impose resource passing universally.

## 4. Two nested handlers, non-tail clause work

Use the [fork's proposed acceptance test](../../rattle/tests/native_effects/CONTINUATIONS.md#a-first-acceptance-test). A is inside B. The body asks A then B, emits (3,0), returns zero. After resumption each clause emits its descriptor and returned bit, then flips the bit. Assume successful ordered writes, no interleaving, and identity on normal handler return.

**A.** An ordinary operation returning only a reply cannot generally inspect its caller's later answer. Explicit CPS, a local closure, or hand-specializing this closed program can. Write the body suffix followed by A's suffix followed by B's suffix. This works because B's captured continuation includes the waiting work of A. The compiled test must exercise that nesting, not just a closed equivalent constant trace.

**B.** Hand-code waiting states and single-use frames. The answer transformer for descriptor d maps a trace t and bit x to (t followed by (d,x),1−x). Apply A then B to ([(3,0)],0). The result is [(3,0),(1,0),(2,1)] and zero. Applying B then A also gives zero and the same descriptor counts, yet produces [(3,0),(2,0),(1,1)]. Exact ordering needs a trace relation, stronger than final result plus permissions plus quantities. On cancellation of the captured computation, obligations for saved resources survive even though the resumed suffix need not run.

**C.** A deep handler reinstalls its delimiter for the resumed body, with the operation clause itself running under its outer environment. Prove forwarding preserves the suspended inner delimiter and pending clause work, including a second operation after resumption. The example above detects clause order, not every deep-versus-shallow bug. Add a second request to A inside the resumed suffix and an outer handler for the same operation that replies differently. Clause reentrancy, restoration, fresh names and disposal must be tested independently. A generated transformation needs a simulation of return, suspension, resume, cancellation and infinite prefixes against MIR. The existing backend theorem starts too late to discharge this. This is C's strongest case for ergonomics, conditional on reducing the caller plumbing and proof work of B without changing outcomes.

## 5. An erased operation

**A already has a solution for a subset.** The [three-crate experiment](../../rattle/compiler/cli/requests/tests/boundaries.sh) changes a silent call. The [reported run](../../rattle/compiler/cli/requests/INVESTIGATION.md) had byte-identical executables. The two-call policy distinguished the MIR programs. The script compares binaries, but optimizer equality is a recorded observation, not a permanent language guarantee. A postcondition preserving a byte and permission to write only to descriptor 2 cannot establish the request budget. For identical binary input b, every predicate P(b) has the same truth value in both cases. It cannot identify which source history produced b. This impossibility is about the observation interface, not the expressive power of AnTT.

**B.** The important new requirement is that the compiler construct the expected statement independently of the proof generator. Check an evidence term against precisely the selected operation, root, linked program, thread scope, inclusion of handler calls, bound and observation point. Swapping the proof to a valid theorem of three for a policy of two must fail. Reusing a proof for a different linked table must fail unless the required projection is proved equal. The ordinary [verdict](../../rattle/compiler/proving/prover/src/verdict.rt) and application safety checks remain mandatory. At a stable interface export the summary theorem and its preconditions. Recheck changed bodies against it, validate linked identities and dispatch tables, and reuse callers only under unchanged or checked-refining assumptions. A theorem selected entirely by a generator can be valid and irrelevant.

**C.** Requires a precise location for request observations before handler elimination. If lowering erases a request even before observable MIR, prove source-to-MIR refinement with ghost events or preserve a checked correspondence. Adding an effect label to the signature alone cannot restore those events.

## 6. Retry after an ambiguous external outcome

**A.** The real [retry example](../../rattle/tests/native_effects/retry/src/main.rt) requires an open handler and sufficient counter room. Its [invariant](../../rattle/tests/native_effects/retry/proofs/Invariants.antt) carries n ≤ limit, calls = initial + n and done = false at loop heads. The decreasing measure is limit − n. Each successful return closes the protocol, each false return permits another attempt. This Boolean abstraction must not be interpreted as a guarantee that a timed-out payment did not settle. Ordinary control with a stateful handler contract is adequate for retrying fresh attempts.

**B.** The loop potential limit − n funds one request at each guarded iteration. Reserve the charge at dispatch. The back edge after increment has one fewer credit, exit needs none. Prevent a second request in the loop without also reserving for it. A zero-cost back edge still requires a separate termination proof. The [existing scalar and tree proofs](../../rattle/compiler/cli/requests/README.md#loop-and-scheduler-proofs) cover different models. Do not grant the scalar arithmetic certificate an automatic machine interpretation.

A client may attempt at most three submissions and still commit three times. Require an immutable key bound to the transaction and payload, provider-side atomic deduplication across replays, a retention window covering retries and recovery, and a query or reconciliation strategy. If that contract is unavailable, a safe response after timeout can be Unknown and no automatic retry. Stable keys alone cannot force a provider to honor them. A proof per function invocation also needs a persistent shared budget to bound fresh invocations, restarts or parallel workers. Separate transport requests from logical settlement attempts and durable commits.

**C.** Replaying a suffix can repeat unrelated work, including writes or drops, while resuming with a different reply can merely reprocess one old request. Neither is the same as a fresh submission. Ordinary bounded retry should be the control unless a concrete caller needs suspension. A multi-shot rule must account for every resumed suffix under *each* resulting state. Multiplying one uniform bound by m is sound only when the preconditions are restored before each invocation. Cloning bytes cannot restore provider authority.

## Reproducible finite sanity checks

Executed as small Python models, not Rattle runs. Distinct words are possible model outcomes, with no assumed probability. F means no application of this submission, L means accepted with a lost response, A means acknowledged acceptance. An accepted replay under deduplication returns the existing result. Stop at first A or after three tries. Enumerating 15 distinct words gives 8 with more than one commit when each submission uses a new key. With a shared key and atomic per-key creation, zero words have multiple commits. The two worlds behind a timeout can still be indistinguishable to the caller.

~~~python
from collections import Counter
from itertools import product
words = {s.split("A")[0] + ("A" if "A" in s else "")
         for s in map("".join, product("FLA", repeat=3))}
for stable in [True, False]:
    def commits(word):
        return len({0 if stable else i for i, event in enumerate(word)
                    if event != "F"})
    print(Counter(map(commits, words)))
# stable {0: 1, 1: 14}
# fresh  {0: 1, 1: 6, 2: 6, 3: 2}

for roles in ["LR", "FGF"]:
    for pair in product("ab", repeat=2):
        env = dict(zip(sorted(set(roles)), pair))
        print(roles, pair, Counter(env[r] for r in roles))
# Same provider in both slots costs two for LR and three for FGF.

for first, second in [(1, 2), (2, 1)]:
    trace, bit = [(3, 0)], 0
    for descriptor in [first, second]:
        trace.append((descriptor, bit))
        bit = 1 - bit
    print(trace, bit)
# Both return zero. The traces differ at their second and third writes.
~~~

## What would change the recommendation?

* Compare equal guarantees with ordinary, manually strengthened contracts. Measure total annotations including ghost plumbing, wrapper code, proof lines, downstream edits and failed inference explanations. Include both a changed private helper and a changed public premise. If hand proofs reuse cheaply across crates, defer automated summaries for those cases.
* Test B against aliases, disjoint inputs, a duplicate saved callback, a discarded callback, missing handler interiors, a zero-cost cycle, swapped destructor order, a renamed or stale operation and an intentionally easier valid theorem. Distinguish a concrete bad trace from a failed search. If the checker frequently loses correlation or demands a token per ordinary request, narrow its supported fragment.
* Measure C against hand CPS and a state machine on an imported helper chain with two live delimiters, successful resume and cancellation. Count saved bytes, allocations, code size, build and proof time, downstream edits, and how much safety evidence a user writes. Generic suspension can change exported calling conventions. Keep ordinary interfaces when no request escapes. If C fails to reduce caller obligations or cannot preserve order and borrowed lifetimes, ship B independently.
* These are experiments to run. No overhead numbers or general type-soundness result follow from the examples.

## Relevant independent work

[Interaction Trees](https://arxiv.org/abs/1906.00046) provides a framework for reasoning about recursive effectful computations through observations. [Two decades of automatic amortized resource analysis](https://doi.org/10.1017/S0960129521000487) motivates compositional potential. [A Separation Logic for Effect Handlers](https://cambium.inria.fr/~fpottier/publis/de-vilhena-pottier-sleh.pdf) motivates specifying ownership at request and reply. [Dijkstra Monads for Free](https://doi.org/10.1145/3009837.3009878) demonstrates deriving verification machinery for effectful computations. None establishes the proposed Rattle transformation or an external payment guarantee.
