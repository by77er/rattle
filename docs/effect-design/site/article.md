## evidence | The experiment | Five missing guarantees

A programmer puts two values into a struct. No allocation, no logging, no obvious opportunity to panic. A caller asks for proof that constructing this wrapper performs no restricted operation. The compiler refuses. Where did the uncertainty come from?

```Library · Holding::new, local experiment
pub fn new(future: F, kept: K) -> Holding<F, K>
    ensures { (result.future ≡ future) × (result.kept ≡ kept) }
{
    Holding { future, kept }
}
```

The postcondition says where the values ended up. A separate permission contract tells a caller what the function may do along the way. The fork can propose that contract automatically. Its inference pass sees two owned generic arguments and declines to propose an empty limit. It is protecting against a real hazard. A deceptively similar function that returns just one field may run the destructor of the other.

<aside><b>Reading the code</b>Fork and library samples describe existing code or the named local fixtures. Proposal marks speculative syntax. The interactive figures are small models. None runs AnTT in your browser.</aside>

A proof checker works with the guarantee a function exports. Once the caller sees the broad fallback, it cannot rely on the narrower guarantee. In our test the diagnostic offered an abort operation as a counterexample to permission containment. That is evidence about what the contract admits. No execution of the constructor was observed to abort.

### Repeating a promising result

An earlier experiment with rattle-service and rattle-async took eight machine guarantees, wrote them explicitly and removed six clauses while keeping six test callers that each required an empty permission. We repeated the experiment with the fork compiler available for this study. The earlier result did not hold.

@@limits

The original libraries did not explicitly promise all eight guarantees. The baseline is the strengthened version, with the same proof refactorings throughout. We tested the eight-clause control, the original two-clause experiment and each of the six omissions separately. We checked theorem generation and typing for successful variants. We also tested a seven-clause combination across all three packages, counting the unchanged service control once.

With the probes removed, both the eight-clause and two-clause libraries passed theorem and typing checks in all three packages. The library can verify its own body even when it exports too little information for the client.

The caller probes live in the library crates. They test a modular contract at a call site. They do not establish that the same information survives every form of separate compilation. The seven-clause async runtime run needed a separate typing invocation after its shell driver failed following theorem generation. The [fixture manifests, scripts and diagnostic extracts](STUDY/evidence) record that recovery, the tool digest and limitations.

The five failures fall into two groups. Three constructors move owned values into aggregates. Two time calculations use casts and compound arithmetic beyond the inference pass’s conservative scalar test. Inspecting [the filters](REPO/rattle/compiler/types/src/effects.rt#L190) suggests why. We did not isolate every historical compiler revision, so we cannot attribute every difference to a specific commit.

Seven written clauses suffice for these fixtures. This is no claim of a global minimum. Even the earlier saving of 29 proof-code lines came from manual lemma and tactic changes, independently of the missing annotations. Counting proof lines, permission clauses and successfully checked callers as one metric would obscure the most useful finding.

### Three competing designs

The immediate fix for the constructor is a short `effects {}` clause. It makes the guarantee stable across compiler changes. Any more elaborate design should be compared with that inexpensive solution.

**A · Direct programming.** Use traits, explicit contracts, ordinary control flow and hand-proved library lemmas. Give this baseline the fork’s existing optional request checker where its semantics fit.

**B · Checked evidence.** Retain ordinary control flow. Have the compiler resolve a requested policy and check evidence about it. Separately test whether summarizing that evidence once per library makes client proofs cheaper.

**C · Scoped handlers.** Add an operation that can suspend a computation and a handler that can resume it. Compare explicit and inferred abstract requirements under the same control convention. Suspension and row polymorphism can be evaluated independently.

We applied these alternatives to six workloads. The [comparison plan](STUDY/METHOD.md) asks what guarantee a client gains, what it has to write, and which faulty programs slip through. These are selected counterexamples, not a representative benchmark. The clearest reason to extend the compiler appears in a program whose executable never changes.

## observation | The silent call | Two programs, one executable

Suppose a library charges you for each attempt to deliver a message. The first attempt succeeds locally. The second goes to the network. How many attempts did you make? Your invoice says two. A trace of network traffic says one. Both measurements are accurate. If your contract allows only one attempt, the network trace is the wrong evidence.

The [Rattle fork](REPO/README.md) contains a small, reproducible version of this problem. A trait named `Tap` promises that observing a byte will return the original byte. One implementation returns silently. Another writes to standard error. The caller can reason about the byte through the trait contract without knowing which implementation it received.

```Fork · requests/src/lib.rt
pub trait Tap {
    fn observe(&self, byte: u8) -> u8
        ensures { result ≡ byte };
}
```

The application calls the silent adapter and then the tracing adapter. The [mutation test](REPO/rattle/compiler/cli/requests/tests/boundaries.sh) wraps one call to `production` in a second call. Each returns its input. An optimizer can erase both. In the recorded experiment the two executable files were **byte-for-byte identical**. The changed program failed the abstract bound of two and passed at three.

@@silent

<aside><b>What was measured</b>The native column counts calls to <code>_write</code> in compiled main. An instruction count, a successful write and a source request are three different observations.</aside>

This gives a useful impossibility result. Any function of the executable bytes alone must return the same answer for the two programs. To establish different bounds, the compiler has to retain evidence about a representation where the operations are still distinct. In Rattle that representation can be MIR, the intermediate language with a formal semantics.

The [native experiment](REPO/rattle/compiler/cli/requests/INVESTIGATION.md) has a precise reading. An observed Linux trace admits an explanation in the linked MIR satisfying the request bound. The trace itself omits the silent dispatch. It cannot tell us how many native instructions implemented an observation. If we need to count physical device transactions, we must model device transactions.

### What the programmer should have to say

A useful specification starts where the business rule lives. A library author might promise that a delivery procedure makes at most two observations across all of its helpers. Callers should get that promise from a checked interface. They should not have to inspect the helper, reproduce its loop proof or know whether it writes to a file.

That leads to a design choice. **Infer the facts of the implementation. Write down the promises that must survive a rewrite.** An implementation that grows from two attempts to three can have an accurate inferred bound of three and still be wrong. Deriving the policy from the same body would make that error invisible.

The rest of this article develops a compiler design around this distinction. Samples marked **Fork** come from the repository. **Proposal** means hypothetical syntax or rules. The interactive models illustrate the rules in the browser. They do not invoke the compiler or AnTT, Rattle’s proof checker.

## dimensions | What to track | Four questions about one call

Consider approving an invoice. A procedure may have permission to contact a payment provider and correctly return the provider’s answer. It may still submit the invoice twice. Even a single submission is wrong if it precedes approval. These guarantees have different rules for composition.

| Question | Useful representation | Two successive calls |
|---|---|---|
| Which operations can occur? | Set of permissions | Take the union |
| What does a call guarantee? | Precondition and exit relation | Prove the second precondition from the first result |
| How often can it occur? | Bound indexed by operation and owner | Add compatible bounds |
| In which order? | Protocol over events | Feed each reachable state into the next step |

The first question itself has two audiences. A client needs to know which abstract services it must supply. An auditor needs to know which machine operations the whole implementation may perform. Handling a clock request can discharge the first obligation while introducing a system call into the second.

<aside><b>Terminology</b>A row is a set of named requirements with an optional variable for the unknown remainder. A trace records occurrences in order. Repetition disappears in a set.</aside>

One candidate syntax would keep the fork’s `effects { ... }` for machine allowances. It would introduce an optional `requests { ... }` for outward abstract requirements. Use existing contracts and proof clauses for assertions about values, counts and protocols. Most private helpers should need none of these written explicitly.

```Proposal · boundary vocabulary
requests { audit.millis, ..E }
effects { call_on "write" 2 }
ensures { result ≡ input }
```

These are examples of separate clauses. The open tail `..E` represents further requirements supplied through a generic parameter. An empty request row closes the abstract interface. A function that handles all of its own requests can still perform thousands of them internally. An empty machine allowance excludes chargeable operations such as a forbidden syscall, panic or heap abort. Rattle permits ordinary memory operations and atomics under that allowance. Neither empty clause establishes mathematical purity or termination.

### Why keep traits?

A trait names a family of operations and the contracts all implementations must honor. A handler additionally determines what happens to the rest of a computation when an operation occurs. Returning a byte, declining to continue, and inspecting the final answer after resuming require different control flow. A direct trait implementation only needs the first case.

The fork already shares [declaration machinery](REPO/rattle/compiler/syntax/src/parser/items.rt) for traits and effects. Today [the expression parser](REPO/rattle/compiler/syntax/src/parser/primaries.rt) treats a direct `perform` as a method call. Keep that fast path. A method can be selected for counting without making every use of equality, formatting or iteration a suspension point.

The policy must follow the resolved method. Replacing `perform tap.observe(x)` with a qualified direct call to the same tracked operation should not bypass the meter. Conversely, an unrelated method with the same spelling must cost nothing on that meter. Use the declaring interface and method slot, its substitutions and the relevant instance as the selector. Treat source positions as diagnostic information.

## instances | Scopes and rows | Which clock did you ask?

A simulation freezes time. An audit callback still needs an independent timestamp. Both implement the [same Clock trait](REPO/rattle/tests/native_effects/rows/src/lib.rt). Routing every request to the closest handler named Clock would make the audit record inherit the simulated time. The program would type-check and produce a plausible, incorrect timestamp.

```Proposal · lexical handler
handle sim: Clock {
    let a = perform sim.millis();
    let b = perform audit.millis();
    let c = perform sim.millis();
    (a, b, c)
} with {
    millis(k) => resume(k, 42)
}
```

Here `audit` is supplied by the caller. Give it a deterministic reply of 91 so we can test the routing. The handler introduces a fresh capability named `sim`. The word `perform` marks an explicit operation on that capability. Ordinary calls to helpers propagate their inferred requirements without a second spelling for calls.

@@clock

A capability is a typed right to address a particular handler. Its identity survives renaming and passing it to a helper. Two aliases of one capability share a meter. Two activations of a recursive block at the same source location can be different instances. A source coordinate, a receiver’s variable name and the address of a zero-sized value all fail as general identities.

The static abstraction is a fresh scoped name. At each entry the compiler must relate it to that activation’s evidence. Initially forbid capabilities and suspended frames from escaping through returned closures, stored references or existential packages. At an ordinary trait boundary with uncertain aliasing, ask for a disjointness proof or conservatively combine the budgets.

### A row calculation by hand

Let D stand for the requirements of a body, H for the operations supplied by a fresh handler, C for the requirements of reachable clauses and X for cleanup. A conservative outward row for a complete handler satisfies the following inclusion.

<div class="math">outward ⊇ (D ∖ H) ∪ C ∪ X</div>

In the example D contains `sim.millis` and `audit.millis`. H contains just the first. Returning 42 requires no additional service. The result therefore contains only `audit.millis`. A clause that consults an outer calibration service adds it to C. A destructor that logs during cancellation contributes to X. Removing a label from the row never deletes the request from a trace.

For deep handlers, resuming can generate further requests. Solve the mutually dependent row constraints to a least fixed point over the finite set of known operation names, including clause and cleanup dependencies. The clause itself runs in the enclosing context. The suspended body regains the inner handler on resumption. Do not silently subtract an arbitrary receiver from an unknown row. Fresh scope gives a reason why an already supplied outer callback cannot mention this new instance.

### Inference without a switch

The fork’s [callback example](REPO/rattle/tests/native_effects/callbacks/src/lib.rt) applies one callback twice and another once. A simpler design projects the requirements of the two callback values as `requests { ..first.call, ..next.call }`. This needs no independent row parameter. Here is a competing proposed interface spelling for exporting the abstract part of that pattern. The inner row constrains a callback invocation. The outer row constrains the function.

```Proposal · generic interface
fn pair<row E, row F,
        A: Fn(u8) requests { ..E },
        B: Fn(u8) requests { ..F }>(
    first: &A, next: &B, x: u8
)
    requests { ..E, ..F }
{
    first(x);
    next(x);
    first(x);
}
```

Inside the library, omit the row parameters and clauses and let the compiler generalize the inferred requirements. Two tails in the output denote union. Equating E with F would unnecessarily force both callbacks to require the same services. The shared callable bound matters. A closure that consumes its only input on the first call cannot stand in for `first`. The sample suppresses callback preconditions to isolate row syntax. The compiler must still establish each one, including on the second use after `next`.

If each invocation has a stable upper bound, the cost is at most **2b₁ + b₂**. If the first call spends a credit needed later, substitute its postcondition into the next step. A reusable closure type alone does not prove reusable logical preconditions.

Start with monomorphic recursion inside each strongly connected component of the call graph. Collect symbolic unions, iterate finite demands, and generalize only variables outside the environment that cannot leak mutable or scoped capabilities. Unknown dynamic calls need a declared envelope. A recursive function that always asks the same clock has a finite row even when its count is unbounded. A failure to infer a finite count must never turn into a zero.

[Leijen’s Koka](https://arxiv.org/abs/1406.2061) shows how duplicate labels support row-polymorphic handling. [Effekt’s account of relative purity](https://effekt-lang.org/docs/concepts/effect-safety) explains how a higher-order function can stay abstract over a callback’s requirements. Explicit instance selection here buys a stronger answer to the two-clock problem. It costs a capability parameter where implicit resolution might otherwise work. Neither reference establishes principal inference for the dependent contracts proposed here.

## control | Resumption | What happens after the reply?

Imagine a handler that answers a question with 7. The body prints 7 and returns 8. The handler wants to log the final answer, 8. A method that returns 7 has already left by the time the caller computes 8. A handler needs access to the rest of the computation.

```Proposal · a reply and an answer
handle a: Ask {
    let x = perform a.ask();
    write(1, x);
    x + 1
} with {
    ask(k) => {
        let answer = resume(k, 7);
        write(2, answer);
        answer
    }
}
```

For this small example assume successful writes and arithmetic in range. The continuation `k` accepts a reply and gives the clause the answer of the handled computation. Reply and answer need not share a type. In the clock example one reply is a number, while the answer is a triple. Initially require the body and the entire block to have the same result type, with identity on ordinary return. A later return clause would need its own conversion rule.

The fork’s [handle! macro](REPO/rattle/effects/src/lib.rt) captures a lexical suffix in a move closure. It is a good test of the borrow checker. It cannot suspend an arbitrary chain of callers. It also changes the target of a return inside that closure. A compiler construct needs rules for `return`, `?` and `break`. Reject exits that cross the delimiter until each has a defined target and verified cleanup path.

### The nested-handler test

Install A inside B. The body asks A and then B, writes zero on descriptor 3 and returns zero. Each clause resumes once, writes the answer on its own descriptor, then flips the bit. A owns descriptor 1. B owns descriptor 2. Why does A write before B even though B received the second request?

When the outer B intercepts its request, the intervening computation includes A’s unfinished work after `resume`. B must wait for that work as well as the body. Simply reversing a list of requests loses the delimiter structure. Step through the [proposed acceptance test](REPO/rattle/tests/native_effects/CONTINUATIONS.md#L33).

@@order

We checked a [small interpreter](STUDY/control.py) over all request words up to length seven and four fixed reply combinations. Explicit code grouped by delimiter matched the deep interpreter in all 1,020 cases. Reversing one global list produced 876 different traces. The explicit alternative exploits identical work within each handler. This means an implementation that confuses two requests to A could still pass.

A [second experiment](STUDY/guards.py) tagged each activation, varied its work and allowed cancellation at every position. A stack per delimiter matched the interpreter across 1,793 cases, while a queue produced 1,007 mismatches. We checked that each entered guard was released once, leaving the order of releases unspecified. Neither experiment implements general lowering or establishes its space cost.

In the original two-request example the result, allowed descriptors and request totals agree. Only the ordered trace separates the implementations. An optimizer may rearrange internal bookkeeping. It cannot reverse these observable writes. An abstract protocol may impose a similar ordering on two silent operations, even when neither survives as a native call.

### Which part of a continuation can be reused?

The [capture examples](REPO/rattle/tests/native_effects/capture/src/main.rt) encode different invocation disciplines using closure bounds. These are useful witnesses to specific programs. A general handler signature must also say which logical resources it returns or consumes.

| Current bound in the examples | Guarantee under the example’s assumptions |
|---|---|
| `FnOnce` without `Copy` or `Drop` | The generic handler must consume the continuation on normal return. With invocation as the only consuming route, it runs once. |
| `FnOnce + Drop` | The handler can consume it by calling or dropping it. |
| `FnMut + Drop` | Calls may be sequential and retain earlier mutations. |
| `Fn + Drop` | Calls use shared access. Interior mutation can still change the result. |

The examples additionally require `Unconditional` to establish callability without a further premise. In a richer design a handler can instead prove a precondition for each reply. A cancellation route needs a postcondition for what it leaves behind. Permission to drop a value does not establish that a reservation was released.

<aside><b>Shared state</b>A second call can safely see the first call’s writes. That behavior is often useful for a parser or counter. A search algorithm expecting independent branches would get the wrong result.</aside>

In the fork a continuation reads an exclusively borrowed Boolean, writes its reply and returns the old value. Start at false. Resuming with true returns false. Resuming again with false returns true. The same slot ends false. Deep-cloning the slot for each call would change the second answer. Shared use, sequential reuse and independent replay are three distinct specifications.

A practical initial interface gives a clause an owned one-shot continuation. Calling `resume(k, value)` consumes it. Expose `cancel(k)` only when cleanup has a proof. For a sequentially reusable continuation, each invocation borrows it exclusively and must return its invariant. Shared invocation additionally needs compatible shared resources. A generic forwarding helper can quantify over the invocation discipline if it promises to use exactly the operations available under that bound. A helper that calls twice must demand reuse explicitly.

Do not decide replay safety by looking only at captured fields. A continuation with no fields can call a globally accessible payment service. A continuation holding a borrow can be reusable if every call obtains a fresh loan and restores the necessary state. Check the effects of the entire suffix, including calls through helpers and the cleanup of values created later.

## protocol | A library proof | Did the callback actually run?

The [Then adapter in rattle-service](https://github.com/by77er/rattle-service/blob/main/service/src/then.rt) waits for one future and applies a stored step to its result. This is ordinary asynchronous code. It needs no new handler syntax to expose the proof problem.

```Library · Then::poll
match self.future.poll(context) {
    Poll::Pending => Poll::Pending,
    Poll::Ready(middle) =>
        Poll::Ready(self.step.take().unwrap().step(middle)),
}
```

An earlier local experiment strengthened the postcondition for a successful poll. It recorded that the slot is now empty. A pending poll leaves the slot unchanged. The proof used the postcondition of `Option::take` and the state at the branch join. That is useful evidence for clients. Can we infer that the step was called exactly once?

Try a constant callback. Throw it away and return its expected value. The result is correct for this callback and the slot is empty. Now try calling a duplicable version twice and returning the second answer. The same facts still hold. The missing information is an event, indexed by the particular installation of the callback.

@@slot

### A proof that follows a move

At construction, introduce a fresh logical identity κ for the installed step. Give the slot one invocation credit. Carry the identity along every copy derived from that slot so each attempt is visible. The exclusive right to spend the credit can only move. A copy retained by someone before installation lies outside this particular claim.

At stable poll boundaries for a live, uncancelled adapter, the simple equation is `calls + present = 1`. Immediately after `take`, the slot is empty and the call has yet to happen. The simple equation is temporarily false. To prove safety at every intermediate step, account for the local variable too.

<div class="math">available + held + calls + released = 1</div>

Here the first, second and fourth quantities are zero-or-one indicators. Calls is a monotone natural number. All four terms are nonnegative. A pending poll preserves the equation. Taking the step transfers one unit from available to held. Dispatch transfers held to calls **before** the callback returns. Cancelling a pending adapter transfers available to released and invokes the relevant destructor proof.

The equation establishes at most one dispatch on every prefix. The normal Ready exit additionally requires a dispatch in this poll. Enforce the future’s precondition that this poll begins before completion. Otherwise polling a finished object could reuse an old success as evidence. A callback that runs forever after its first invocation has consumed the credit. It satisfies the safety bound without establishing completion.

```Proposal · contract sketch with ghost state
requires { live(self) }
maintains { count(step_of(self)) <= 1 }
ensures { pending(result) implies preserved(self.step) }
ensures { ready(result) implies
          delta(step_of(self)) == 1 && empty(self.step) }
```

Here `step_of` denotes the installation identity, which survives the slot becoming empty. The count covers its lifetime. Delta counts events between entry and return. The proposed `maintains` clause ranges over prefixes. It asks for a stronger theorem than an exit postcondition. A duplicate invocation followed by an infinite loop has no normal exit to inspect.

### When destructor order matters

The local [Holding](https://github.com/by77er/rattle-service/blob/main/service/src/holding.rt) experiment separated destruction of a wrapped future from destruction of its retained value. An explicit cancellation first drops the future, then the value it might depend on. The permitted effects are the union of the two destructor allowances. Reversing the order leaves that union unchanged. Even a final assertion that both were dropped cannot distinguish the two bodies.

A small protocol can. Begin in Waiting. Only a **return** from the first destructor moves the protocol to Released. Entry to the retained value’s destructor while Waiting moves it to a permanent error state. Attach the protocol to the actual pair of objects. Separately prove that both completed on a normal cancellation return. The earlier experiment established a bound for explicit cancellation. This stronger order proof and coverage of implicit destruction are proposed work.

## retry | Retry and progress | Put the retry boundary in the right place

A payment gateway sometimes loses the reply to a successful request. Suppose a handler captures everything after a point just before capture. It tries the continuation twice. Every byte of the saved state could be copied safely. Both executions still address the same external authorization.

```Proposal · rejected when retry can resume twice
let auth = perform payments.authorize(order);
perform retry.point();
perform payments.capture(auth);
```

The first execution consumes the authorization. A second execution requires the same exclusive capability. Even replacing the capability with a copyable identifier leaves a protocol question. Does the provider deduplicate requests with that identifier? An interface contract can assume that behavior when justified. Local memory safety cannot manufacture it.

For an ordinary retry policy, make each attempt an explicit invocation. Keep the logical operation outside the loop. Use a stable idempotency key, distinguish an unknown outcome from a refusal, and leave reconciliation visible to the caller.

```Proposal · bounded transport attempts
fn submit(key: Key, invoice: &Invoice) -> Outcome {
    for attempt in 0..3 {
        match perform gateway.send(key, invoice) {
            Confirmed(id) => return Paid(id),
            Refused       => return Declined,
            Unknown       => continue,
        }
    }
    NeedsReconciliation(key)
}
```

Treat `gateway` as an enclosing capability and Key as copyable. Assume each call issues one transport request and the helper does no internal retry. The loop invariant is that attempts used plus remaining potential equals three. The guard grants one unit. All three branches consume it. The unknown branch re-enters with one fewer unit. A contract promising at most one **settlement** additionally requires a provider theorem about equal keys and payloads over the relevant time window. A local bound of three attempts is compatible with three settlements at a badly behaved provider.

### How the compiler can help

The fork’s [retry proof](REPO/rattle/tests/native_effects/retry/proofs/Invariants.antt) uses a counter and a decreasing measure. Its separate [request examples](REPO/rattle/compiler/cli/requests/tests/counter_free.rt) show how a restricted checker can infer bounds without that handler counter. Generalize the technique by proposing potentials from loop guards, bounded counters and flags. For each transition with cost c from s to t, generate this obligation.

<div class="math">Φ(s) ≥ c + Φ(t) &nbsp; and &nbsp; Φ(t) ≥ 0</div>

If a loop polls once, clears a flag and repeats only when the flag had been true, try Φ = 1 + [flag] at loop entry and zero at exit. The first poll spends one and clears the flag. The second exits. A change that sets the flag back to true breaks the inequality. Show the offending back edge and candidate values. A failed candidate alone does not demonstrate that no other invariant works.

A potential can stay unchanged on zero-cost steps. A waiting thread may therefore satisfy a finite request budget forever. To establish termination use a separate well-founded measure and the termination of callees. Preserve Rattle’s `total_if` for those assumptions. An exclusion such as `effects { all_but panics }` is a safety condition. It still allows heap abort. A general spelling for excluding divergence would have to elaborate to a termination theorem.

### Splitting a budget between threads

In the [launch example](REPO/rattle/compiler/cli/requests/tests/launch.rt) a parent needs one request and a worker needs two. A single global budget of three can be split into disjoint credits of one and two. With another identical worker the bound becomes five. Sum the credits across concurrent branches, even when only one runs at a time. Taking their maximum is sound for exclusive alternatives and unsound for tasks that both execute.

A proof of a count does not establish a legal interleaving. Two workers could both observe an unpaid invoice. To guard settlement across threads, the transition that claims the right must be atomic under an appropriate invariant or protected by exclusive ownership. The fork’s launcher example still needs its own source-level safety proof. The schedule-independent arithmetic alone cannot discharge it.

## compiler | Compiler design | Where each guarantee belongs

The comparison with Rust is useful here. [Rattle targets x86-64 Linux](REPO/UPSTREAM.md). It has a standard library, allocators and facilities for interacting with the operating system. Native compilation and static ownership checking do not imply that allocation, destructors or stack space are free. The compiler can express a bounded suspension experiment using generated values and ordinary calls. It would still have to justify their cost and behavior.

### Recover the information the compiler already has

Today [effects.rt](REPO/rattle/compiler/types/src/effects.rt#L381) inspects a fragment of the source body. [effect_limits.rt](REPO/rattle/compiler/types/src/effect_limits.rt#L11) translates its result and written limits into the same `limited_to` representation. The proof machinery separately checks containment. That separation is worth keeping. A more ambitious inference algorithm can make bad guesses without gaining authority to approve them.

For the constructor, record each argument’s destination after method resolution and move analysis. Require a complete account of all initialized fields along every relevant exit. A moved argument that becomes a returned field incurs no local destructor. A temporary consumed by an implicit conversion may incur one. Add the selected conversion’s contract and account for any cleanup on the failure path. Propose an empty allowance only if the remaining obligations justify it.

For the time calculations, distinguish a compiler primitive from an overloaded operation using the resolved implementation. Check arithmetic side conditions separately. A scalar operation can panic even when it calls no user code. This is a reason to improve the candidate generator while retaining an independent check of each inferred promise.

A complication is that callers need contracts before body proofs are complete. Collect conservative signatures and dependencies first. Build a graph of candidate summaries from elaborated bodies, including synthesized calls. For a recursive component, check a simultaneous contract assumption against every body using the existing recursion discipline. Do not use a provisional assumption as its own proof of termination. Where elaboration depends on a guarantee still being inferred, require a written interface or keep the conservative one.

@@passes

### State the theorem independently of the proof search

The fork’s [verdict path](REPO/rattle/compiler/proving/prover/src/verdict.rt#L117) checks the ordinary program and accepts an additional project for request proofs. AnTT can check an impeccable proof of the wrong proposition. Imagine asking for two requests across all threads and receiving a valid proof of three on the initial thread. How would the build know the difference?

```Proposal · one policy owned by the client
root       = app::main
operation  = Tap::observe
scope      = all_threads
coverage   = transitive_including_implementations
bound      = 2
```

Resolve the policy independently. Construct the expected proposition from the selected operation, program entry, meter, coverage, bound, linked definitions and applicable assumptions. Require a term of that exact type. The proof generator can choose lemmas and search strategies. It must not choose a different root, omit an implementation, silently cut off a thread or decide that the bound is three.

Check the distinction with four negative controls. Supply a proof for a homonymous method. Supply a proof from before the silent helper changed. Change the thread scope. Pass a proof with a weaker bound. Each should fail even when its own proposition is valid. Report an unsupported operation, an exhausted search and a demonstrated violation separately. All three may block a release for different reasons.

A reusable summary would cost more. It needs a checked relation from each admitted entry state to possible exits, event costs and residual ownership, plus safety on unfinished prefixes. The linker has to establish that the implementation satisfies the exact assumptions imported by clients. A private body edit that preserves its public theorem may allow the same client proof. A new destructor that writes to a forbidden descriptor must invalidate the old evidence. Compare a clean verdict with the incremental verdict after each edit.

### If a handler becomes a compiler feature

Begin with one delimiter, bounded activations, fixed reply and answer types and no escaping continuations. Retain the resolved request through [elaboration](REPO/rattle/compiler/elaborate/src/closures.rt) so ownership analysis can inspect both resumption and cancellation. Computing the live fields only after lowering would leave the borrow checker unable to test their new lifetimes.

```Proposal · compiler-generated types, one site
Step<A> = Done(A) | Asking(Payload, Saved)
enter(args)              -> Step<A>
resume_raw(Saved, Reply) -> Step<A>
cancel(Saved)            -> CleanupResult
```

The clause-facing `resume` must drive raw steps until it obtains the answer. A tag selects the site. A private, single-use right identifies the activation and prevents fabrication or reuse. Generate a cancellation entry only if its cleanup obligations can be proved. The fork’s [coroutine lowering](REPO/rattle/compiler/lower/src/coroutine.rt) and [frame emitter](REPO/rattle/compiler/lower/src/emitter/frame.rt) supply useful precedents. Their existing proofs do not transfer automatically.

Two details matter even in this small design. A clause holding an exclusive borrow across `resume` can be re-entered before it returns. A second request could then try to borrow the same state. Require release and restoration of the shared invariant before resuming, or reject the program. And a loop with a single syntactic request can leave arbitrarily many clauses waiting for their answers. A finite set of tags gives no bound on the number of live frames.

For nested handlers, saved work includes intervening delimiters and unfinished clause code. Ordinary indirect callers without a compatible transformed interface cannot be crossed. Reject unsupported boundaries. Prototype a generated state machine with the same inputs and proof guarantees before promising that general suspension pays for its complexity.

### Where the proof stops

Upstream formally specifies MIR and treats the [surface-to-MIR translation](REPO/UPSTREAM.md) as trusted. A backend preservation theorem cannot by itself establish that new source syntax was interpreted as intended. Give the proposed fragment a small reference semantics. Relate each reachable generated state to its source configuration, including loans, owned fields, pending clauses and observable events. Every target transition has to match allowed source behavior. Pure bookkeeping steps that leave the source unchanged need a decreasing rank or an equivalent progress argument. Otherwise an infinite compiler-generated loop could preserve every finite safety bound.

This is a requirement for a future proof. The models above exercise particular traces. They establish neither a general translation theorem nor correctness of the entire compiler.

## decision | The decision | What would change the answer?

**Keep explicit public contracts as the baseline.** They work today and survive changes to an inference heuristic. First test a more precise candidate generator against the five failed probes and against negative controls with hidden drops, overloaded comparisons and potential panic. Make the diagnostic identify the operation that forced a broad allowance. Even when inference cannot improve the contract, an actionable explanation would save proof effort.

Then separate three decisions that are easy to conflate.

### Does evidence need to be reusable?

The [contract-first review](STUDY/case-for-contracts.md) points out that a library can already package a hand-proved lemma. Give that alternative a fair trial. Compare manual contracts, independent policy checking and checked exported summaries with one client and ten. Change a helper privately while preserving its cost, then add a third request. Compare clean and incremental checks, time spent repairing proofs, and how often a developer has to look inside a dependency. If independently checking the policy captures most of the gain, stop there.

### Do rows need their own variables?

A benchmark about counting calls gives rows little opportunity to help. Instead publish a factory for a reusable adapter before its callbacks are known. Its method installs a private clock and forwards whatever else a future callback needs. Invoke it twice with disjoint demands, then with overlapping demands. Return two wrapped callbacks and invoke only the first under its own narrow permission.

Try a generic method with projected requirements, explicit witnesses and independent row variables. Keep the control convention fixed. Reject any implementation that loses the outer clock or lets the private one escape. If each method can project precisely from its argument, the factory alone does not justify a new kind of type parameter. If projections force unrelated clients to widen their signatures, record the smallest example where a quantified row avoids it.

### Does suspension simplify a real library?

The [handler-first review](STUDY/case-for-handlers.md) makes a serious objection to waiting. An interface designed solely around ordinary return might force a later migration across every caller. Its proposed test is a separately compiled traversal through two forwarding helpers. The inner callback asks A, the middle one asks B, then the inner callback asks A again. Permit the outer clause to cancel. Require exactly-once cleanup of every live guard.

Give the explicit machine and the handler design the same opportunity to generate code. Compile the traversal before the second client exists. Count changed declarations, proof obligations, saved bytes and rechecks when that client introduces the outer request. A handler earns its syntax if it preserves the caller’s guarantees with less repeated work. The experiment has yet to be run across independently compiled crates.

The most useful result of this study is the distinction between **a missing guarantee and a missing abstraction**. The silent call demonstrates a guarantee we cannot recover from executable bytes. The constructor demonstrates a guarantee we can state in one line but fail to infer. The nested trace demonstrates a control discipline that ordinary code can implement. Each deserves a different compiler experiment.

## sources | Research notes | Evidence and further reading

The [research branch](STUDY) contains the comparison method, reproducible fixtures, three design studies and independent reviews. The baseline is `22f14d214`, whose compiler sources match `cf1105324`. The proposals in this article are research options. No proposed syntax, compiler transformation or benchmark speedup is presented as shipped.

- [Language study](STUDY/language.md) · Instance identity, polymorphism and counterexamples.
- [Proof study](STUDY/proofs.md) · Accounting, branch joins, loop potentials and retry assumptions.
- [Compiler study](STUDY/compiler.md) · Source anchors, obligations, invalidation and lowering.
- [Independent review](STUDY/review.md) · Experimental limitations and competing representations.
- [Bauer and Pretnar, Programming with Algebraic Effects and Handlers](https://arxiv.org/abs/1203.1539) · Operations, instances and interpretations.
- [Xia and colleagues, Interaction Trees](https://arxiv.org/abs/1906.00046) · Recording recursive computations and interpreting events.
- [de Vilhena and Pottier, A Separation Logic for Effect Handlers](https://cambium.inria.fr/~fpottier/publis/de-vilhena-pottier-sleh.pdf) · Ownership transfer through requests and replies.
- [Xie and Leijen, Generalized Evidence Passing for Effect Handlers](https://www.microsoft.com/en-us/research/publication/generalized-evidence-passing-for-effect-handlers/) · Passing evidence through compiled calls.
- [Two decades of automatic amortized resource analysis](https://doi.org/10.1017/S0960129521000487) · Why a potential can summarize repeated costs.
