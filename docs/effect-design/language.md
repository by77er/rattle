# Which effect features earn their syntax?

This is a comparative design study at [22f14d214](https://github.com/by77er/rattle/tree/22f14d214), whose compiler sources match cf1105324. A denotes the current language and explicit programming. B adds modular evidence and keeps ordinary control. C adds scoped requests, resumable handlers and open rows. All proposed syntax below is schematic. The study reads existing sources and runs a small independent model. No new Rattle compiler, proof or benchmark result is claimed.

## Decision

Build B as the baseline for all six cases. A solves most local control problems already. The best case for C arises when independent callers must suspend across a helper boundary and code in a handler must run **after** its caller's remaining work. Explicit continuations or a state machine express the same example in A or B. C would remove an invasive change to every intermediate signature and centralize correctness obligations for that transformation. Evaluate that claim against a generated, typed state machine before adopting the language extension.

Separate the three decisions. An inferred set of required operations can improve diagnostics without suspension. A delimited suspension can work with a closed list of sites without general rows. A protocol proof can account for a silent operation without either feature. Combining the features prematurely obscures what bought the improvement.

## Three ways to express one abstraction

A calls an ordinary method on an explicit receiver. B keeps that call and attaches checked evidence to its resolved declaration. C introduces a receiver whose operation may suspend. In all cases the trait supplies the vocabulary and contract. Avoid tagging every equality, iterator and destructor as a domain event. Account for their native effects and any selected operations transitively.

A and B share the following call site. Use explicit parameters for capabilities.

```
fn sample<C: Clock>(sim: &C, audit: &C) -> (u64, u64, u64) {
    (sim.millis(), audit.millis(), sim.millis())
}
```

This example requires the two receivers to have the same concrete type. Independent generic parameters remove that restriction. In B the library can publish a policy in ordinary data, generalizing the [existing format](../../rattle/compiler/cli/requests/tests/tree.json). In this illustrative format the compiler resolves each operation, validates the scope and independently constructs the expected proposition.

```
root = sample
operation = Clock::millis
scope = transitive_including_implementations
meter = per_parameter_role
max.sim = 2
max.audit = 1
```

B can also express a local property in an existing ghost predicate, expose it with an existing ensures clause and provide a library lemma that combines evidence. Final-state equality alone cannot count an arbitrary event that restores its input. A selected event must have a trace semantics or be related to a monotone, non-forgeable accounting witness. Scoping, root resolution and checking a summary against every relevant implementation still require engineering. Avoid a second source of truth between configuration and type signatures. A single checked summary keyed to a resolved declaration feeds both. Existing sidecar checks support only a subset of this design.

C makes the delimiter and activation explicit. Suppose an outside caller supplied audit, whose implementation answers 91. For a first prototype, a block returns its ordinary result type and each clause must produce that same type.

```
handle sim: Clock {
    let a = perform sim.millis();
    let b = perform audit.millis();
    let c = perform sim.millis();
    (a, b, c)
} with {
    millis(k) => resume(k, 42)
}
```

The reply is a number. The resumed answer here is a triple. A clause executes in the surrounding environment. Resuming restores the delimiter for the rest of the body, including the last request. For forwarding, use an explicit outer capability. Require complete clauses for a fresh capability initially. Define return, early exit and failure across the delimiter explicitly or reject those paths. The current [macro](../../rattle/effects/src/lib.rt) moves its suffix into a closure, so an early return there returns from the closure. A language block must avoid silently changing the user's return target.

Keep current direct calls source compatible. The [parser](../../rattle/compiler/syntax/src/parser/primaries.rt#L54-L65) currently skips perform before method arguments. A control extension must preserve the marker through resolution. Direct receivers retain their existing behavior, including the optional spelling perform. A suspending receiver has a distinct capability type requiring perform, with a diagnostic for an ordinary call. Require a checked adapter if an ordinary generic method needs to accept such a receiver. Existing suspending uses inside handle! keep macro semantics. An annotated direct operation counts with or without the optional marker. A mandatory marker must never be the **definition** of an observable event. Qualified calls, forwarding helpers and indirect targets need equivalent coverage or an explicit unsupported verdict.

### Which polymorphism to expose?

Keep the caller's existing closure contract. The [actual example](../../rattle/tests/native_effects/callbacks/src/lib.rt) uses borrowed generic Fn callbacks with explicit preconditions. A function pointer loses captured state. Fn accepts shared calls, FnMut needs sequential mutable access and FnOnce consumes its receiver. Their [contracts](../../rattle/library/core/src/ops.rt#L240-L275) have different preconditions and postconditions. None by itself is a numerical proof about uses by the enclosing computation.

A strong B interface derives a summary over callback projections, with no new parameter syntax. For the existing pair, write the symbolic summary as follows.

```
demand(pair(f,g,x))  ⊆ demand(f,x) ∪ demand(g,x)
events(pair(f,g,x)) ⊆ events(f,x) ; events(g,x) ; events(f,x)
```

The second line abbreviates relational sequencing, threading states and including unfinished prefixes and failure exits. It assumes no additional events in the wrapper. The concrete proof must show that assumption. In C, a compiler could print an equivalent API as follows. The function body still uses direct callbacks if they cannot suspend. Any suspending callback requires a suspension-aware calling convention and marker, irrespective of the outward row.

```
fn pair<F: Fn(u8), G: Fn(u8)>(f: &F, g: &G, x: u8)
    requests { ..f.call, ..g.call }
    requires { F-Fn.pre f.now x }
    requires { G-Fn.pre g.now x }
```

Here ..f.call projects the operation requirements of this invocation on f. These are upper bounds, retaining argument guards internally. A more general scheme introduces row variables E and F separately and a result U with constraints E ⊆ U and F ⊆ U. For this body the minimal U is E ∪ F. Serialize the union or its constraints, including any guards, for downstream callers. Never equate independent tails. For exact rows that would reject disjoint effects. With subeffecting it can accept both by widening them, but then the compiler might lose the ability to check an API that forwards only one callback in a branch. No assumption of disjointness is justified either. The two callbacks may perform the same operation. A projected form suffices until there is a demonstrated need to quantify over rows independent of a value. Do not turn an abstract Fn bound on a pre-existing method into a suspension point without changing that method's control ABI.

### Operational inference rules

1. Resolve the method and operation identities, insert implicit calls and drop paths, and record provenance before optimization. A stable trait-slot ID names the operation. A binder scopes a static variable. A dynamic invocation supplies an activation. A business key identifies an external resource. These four identities can differ.
2. Carry outward demands D, native upper bound M, a relational contract and, where selected, event evidence. M retains Rattle's argument-sensitive permissions. D can be closed while M allows a write. Eagerly flattening M to a set of operation names loses receiver and descriptor constraints. Keep effects {} with its current meaning. Preserve total_if, fault obligations and value contracts independently.
3. Sequence demands by union and costs by addition with post-state substitution. Alternatives take union and a maximum over feasible arms, retaining guards when affordable. A proven false branch costs zero. Unknown branches stay possible. Prefix bounds alone do not prove a minimum number of calls on completion. On cleanup add destructor costs for initialized fields only. Count an operation when issued, even if no reply arrives.
4. In C, for a fresh handled activation h compute an upper approximation to outward demands from body demands excluding h, plus reachable clause, cleanup and return demands. Resume recursively contributes the residual demand. Preserve the original event in the selected trace. A clause performing an outer request introduces that demand. Only remove references known to target this h. When a callback supplied by the caller is outside h's scope, a scoped variable prevents accidental capture. When a callback was constructed inside h, check its capture and forbid escape of h, even under an abstract return type. Do not subtract h from a whole count summary. Interpret the continuation or a proved transfer summary first.
5. Iterate recursive components over a finite set of formal identities and scoped binders with monomorphic recursive calls initially. Abstract each nested activation as a fresh parameter, discharge it at its own delimiter, and prevent escape. If recursive calls store unbounded fresh instances or require polymorphic recursion, require an invariant or reject. Widen unstable numeric bounds to unknown. A finite demand fixed point does not yield a finite count. A closed interface must reject an unknown successor, especially dynamic dispatch, implicit destructors or foreign code without contracts.
6. Export checked schemes with fingerprints of the relevant body, contracts, operation resolution, policy, dispatch witnesses and dependencies. Imported code uses the scheme, and linking validates instantiation and dispatch. Reuse an unchanged interface only after checking the replacement implementation still refines it. Preserve independent user limits when inference grows. For a missing proof, give the unresolved call chain and the cause. Reserve “violated” for a counterexample or checked refutation. A proof generator's timeout establishes neither.

## The six decisions

### 1. Two clocks, recursion and aliases

A passes two references and therefore already chooses the intended clock unambiguously. B adds a count per role and, when required, evidence of which underlying clock each role denotes. C supplies scoped routing and has to recover the same distinction through suspension. Select A for dispatch, B for a quota. Giving both clocks the same trait does not create a dispatch bug in A.

Test a recursive invocation of one install function. A callback captures the outer clock (91) and runs under the inner installation (42) with reads inner, captured outer, inner. Type-only and nearest source-binder lookup both yield (42,42,42). A reference to the actual activation yields (42,91,42). Now pass a single clock as both arguments. Per-role counts two and one charge **three** to one underlying authority. Two fresh wrappers around the same provider can also share a quota. When provenance is unknown, merge possible costs conservatively or require a separation proof. A raw pointer to a zero-sized object is inadequate evidence. If callers repeatedly need dynamic rebinding regardless of lexical capture, test a distinct explicit rebinding mechanism before making lexical semantics implicit.

### 2. A callback used twice

A reuses the ordinary [callback contract](../../rattle/tests/native_effects/callbacks/src/lib.rt) and re-establishes each precondition. B adds the projected summary. C adds no benefit for a non-suspending callback in this example. Under stable per-call upper bounds p and q for a selected event, pair costs at most 2p + q. The sequence matters if g changes shared state affecting f's next precondition. Fn alone never establishes idempotence. A closure consuming a non-duplicable resource must fail at its second call. A wrapper whose second invocation is conditional requires a guard on the precondition. To falsify the recommendation, find a useful higher-rank client whose independent effect variables cannot be expressed by the projected summaries without duplicating its interface.

### 3. Then::poll, finish and cancellation

In the local rattle-service snapshot, service/src/then.rt pins a future and stores Option<M>. A Pending poll preserves the step. Ready takes it and passes the middle result to step. A already represents the transition. Its hand proof in service/proofs/Then.antt separately handles advances, can_finish and waits, transports equalities across the match, and supplies witnesses for the inner result. The [core Future contract](../../rattle/library/core/src/future.rt) permits a panic on a poll after Ready. Limit the stronger no-panic and one-step claim to a well-formed poll history.

Crucially, service/specs/Futures.antt defines AfterStep Pending by equality of the two step fields. Both could be None. Ready requires an original Some and evidence for the output, without a final None conjunct. Prove initial Some and maintain the polling discipline. To expose specific final consumption, strengthen the invariant or export an independently proved use token. B can synthesize branch transports and the pending, ready, finish and cancel summaries. For cancellation of a pending Holding<Then<F,M>,K>, include the inner future, still-owned M, and kept K. Prove actual drop order where relevant. Holding::cancel's conjunction of dropped predicates alone cannot specify order. A taken step cannot be destroyed twice. Mutate the pending path to clear the step, or give K a disallowed destructor. The respective value or native proofs must fail. C introduces an extra suspended representation and a pinning proof for no new local guarantee. Reconsider if nested user-level control routinely crosses an await boundary.

### 4. Two pending handler clauses

The [fork's acceptance test](../../rattle/tests/native_effects/CONTINUATIONS.md) places A inside B. Ask A then B, write (3,0) and return 0. Each clause logs the answer returned by its resumption on its own descriptor, then flips the bit. B's captured continuation includes A's pending clause. Expect (3,0), (1,0), (2,1), answer 0. A mutation producing (3,0), (2,0), (1,1) can preserve permissions, per-descriptor counts and the final answer. Check the ordered application trace.

A can hand-nest closures at known sites or pass explicit continuations through helpers. B can encode the same stack as typed pending states with ownership and cleanup contracts. A direct method returning only a reply cannot in general inspect the caller's subsequent answer. That limit is specific to that calling convention. C is compelling if clients independently compose handlers around many separately authored helpers. Measure how many helpers and proofs change when an outer operation is added. If a typed state machine generator produces equally legible failures and stable APIs, prefer B. If C is pursued, support local one-shot first and require proof of reinstatement, cleanup and preservation through every transformed caller.

### 5. A silent call

The [three-crate experiment](../../rattle/compiler/cli/requests/tests/boundaries.sh) distinguishes adding a direct silent invocation and changing an imported helper. The [reported comparison](../../README.md#native-verification) shows the same executable and native output for different linked MIR budgets. A machine-write ceiling or byte-preservation postcondition cannot distinguish the two. A can add a ghost witness to each participating adapter or use the current optional request checker for supported MIR. B should move operation resolution and the expected theorem into an independently checked compiler path and compose summaries across imports. C's empty outward row after handling still admits the extra request. Test a renamed import, ordinary call in place of perform, and a helper whose native contract is unchanged but count doubles. Require the same budget to be enforced across spelling changes and stale summaries to be rejected. The theorem concerns a selected abstract execution layer, not the number of CPU calls or an external provider's records.

### 6. Bounded retry after an ambiguous result

A's [retry example](../../rattle/tests/native_effects/retry/src/main.rt) counts attempts, tracks a closed state and relates its loop result to a ghost counter. Its boolean example has no unknown remote outcome. After a timeout the remote service may have committed. A can use an explicit outcome type and an owned pending key, returning an unresolved status. B can additionally prove that every retry uses the same payload and key, the local budget decreases and exhaustion returns unresolved unless a reply establishes success or rejection. Keep fresh attempts as loop iterations. Resuming a continuation after an attempt does not inherently reissue the prior request. C could abstract a retry policy but cannot establish a provider guarantee. Simulate lost acknowledgment followed by key rotation or expiration. A client call bound can hold while the provider commits twice. Any conditional at-most-once claim needs a provider contract, key durability, concurrency semantics and retention covering the retry window. [Stripe's documentation](https://docs.stripe.com/api/idempotent_requests) illustrates key pruning and parameter checks. Service-specific assumptions require their own validation.

## Evidence, costs and remaining disagreement

Run `python3 docs/effect-design/language_model.py`. For all 225 ordered pairs of words of length zero through three over two labels, union gives the exact demand of f,g,f in this total, state-independent model. 142 pairs have unequal exact rows. Charging each callback only once undercounts an event in 210 pairs. These are exhaustive counts for the specified toy alphabet, not estimates of program frequency. The same script compares the three clock lookups and an alias case. It does not execute Rattle or establish type soundness.

The strongest challenge to B is that sidecar rules can drift, and projections do not express every higher-order relationship cleanly. Expose generated summaries in diagnostics, bind rules to resolved entities, and test an interface that returns a closure capturing some inputs. The strongest challenge to C is that controlling escape, implicit cancellation and ABI propagation can move complexity from local adapters into every generic function. Count edits to *unchanged clients*, manual lemmas, stale promises caught and rejected programs after each mutation. Separately measure proof search time, code size, peak frame storage and performance of direct calls. These comparisons remain unmeasured. The fork's older eight-to-two permission experiment does not isolate the incremental benefits of B or C.

[Koka](https://arxiv.org/abs/1406.2061) demonstrates inference with duplicate effect labels. Distinct lexical capabilities instead choose a specific installation. [Eff](https://arxiv.org/abs/1203.1539) motivates first-class instances and handler interpretation. [Effekt](https://effekt-lang.org/docs/concepts/effect-safety) motivates requirements relative to a calling context. [Modal Effect Types](https://arxiv.org/abs/2407.11816) challenges the need to write effect polymorphism explicitly. Each is a design comparison. None supplies Rattle's ownership, cancellation and machine-refinement theorem.

The service sources cited above were inspected in the local snapshots identified by the [fixture manifests](evidence/README.md). See the separate compiler rerun there.
