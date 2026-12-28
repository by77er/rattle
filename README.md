# Algebraic effects in Rattle

We started with a question. **Could Rattle’s per-function permission annotations become an algebraic effect system that makes verified software easier to write?**

[Anthropic’s Rattle](https://github.com/anthropics/rattle) already lets programmers specify which operations a function may perform. A generic library often has to repeat a rule its body makes clear. If a helper calls a callback, it needs permission to do whatever that callback does. This experimental fork teaches the compiler to infer that rule and asks AnTT, Rattle’s proof assistant, to check it.

A second question came up as we tried this on libraries. **What can we prove about an abstract operation that we cannot recover from machine behavior alone?** Consider a library that passes a byte to an observer. One implementation returns the byte unchanged. Another also writes it to standard error. Adding a call to the silent observer changed the request bound we could prove, even though the compiler produced [identical executables](#native-verification).

The examples below follow three questions through the compiler. Which operations may the library request? What must each implementation guarantee? How often can the program make those requests? The [library results](#what-changed-in-two-libraries) measure the annotation savings. The [verification assessment](#how-close-are-we-to-upstream-rattles-standard) describes what remains before the fork meets upstream’s standard.

> [!WARNING]
> Research prototype. Rattle has not been security audited. Do not use it for deployment or to verify untrusted code.

| Property | How to express it |
| --- | --- |
| Which restricted operations a function may perform | Use automatic inference or write an `effects` limit. |
| What a function returns or how state changes | Write `ensures` clauses and prove them under the function's preconditions. |
| Whether a function terminates | Use Rattle's totality checks, `total_if`, and decreasing measures where needed. |
| How many times a function may request an operation | Build with a [reviewed request policy](rattle/compiler/cli/requests/README.md#build-from-a-policy). |

## Working with the research branch

| Goal | Supported path | Boundary |
|---|---|---|
| Check several named request limits | [Build from source and a policy](rattle/compiler/cli/requests/README.md#build-from-a-policy) | One explicit thread scope per build. The compiler front end and source-name resolution remain trusted. |
| Hold work across a suspension | [Generate a frame with suspend!](rattle/tests/native_effects/generated_frames) | The compiler captures live values at explicit suspension sites. A parent opts in with `after`. |
| Share a finite budget | [Prove a history across mutex acquisitions](rattle/tests/native_effects/history) | Two workers each try twice. The four results form a permutation of 0, 1, 2 and 3 on normal return. |
| Reuse a dispatcher across call modes | [Compose open rows](rattle/tests/native_effects/polymorphic) | Callers select consuming, exclusive or shared witnesses explicitly. |
| Keep an outstanding resource across a decision | [Run the native lifecycle example](rattle/tests/native_effects/lifecycle/src/main.rt) | An arbitrary linear tail survives the head call. Both resume and cancel retain the debit. |

The [settlement experiment](docs/effect-design/evidence/settlement.md) explains why cancellation can leave a financial obligation alive. The [compiler verification section](#verifying-the-compiler) distinguishes application results from compiler and bootstrap checks.

## Build and test

Follow the [build instructions](rattle/tests/native_effects/README.md) from the `rattle/` directory. They keep the bootstrap compiler at `build/rattle` and the experimental compiler at `build/effects`. After building, run the examples directly.

```sh
bazel-bin/tests/native_effects/app/app          # writes R to standard error
bazel-bin/tests/native_effects/retry/retry      # exits 0 on success
bazel-bin/tests/native_effects/capture/capture  # exits 0 on success
```

The [request checker](rattle/compiler/cli/requests/README.md) has separate build steps and regression tests. Ordinary effect inference runs without it.

## Traits and handlers

The [requests crate](rattle/tests/native_effects/requests/src/lib.rt) declares a trait and a generic caller. The trait's postcondition requires every implementation to return the original byte.

```rattle
pub trait Tap {
    fn observe(&self, byte: u8) -> u8
        ensures { result ≡ byte };
}

pub fn inspect<H: Tap>(tap: &H, byte: u8) -> u8
    ensures { result ≡ byte }
{
    tap.observe(byte)
}
```

The compiler infers that `inspect` needs the permissions of `tap.observe(byte)`. The caller selects the handler by passing a value that implements `Tap`. The [adapters crate](rattle/tests/native_effects/adapters/src/lib.rt) uses the following implementation in production.

```rattle
#[derive(Clone, Copy)]
pub struct Silent;

impl Tap for Silent {
    fn observe(&self, byte: u8) -> u8
        effects {}
    {
        byte
    }
}
```

The wrapper below requires the same permission limit at the public API.

```rattle
pub fn production(byte: u8) -> u8
    ensures { result ≡ byte }
    effects {}
{
    inspect(&Silent, byte)
}
```

`effects {}` excludes restricted operations such as system calls, panic and heap abort. It allows ordinary memory changes and calls to handlers that satisfy the same limit. It makes no termination guarantee.

The other implementation, `Trace`, calls `std::io::write`. Its limit, `effects { call_on "write" 2 }`, permits writes to standard error. The [negative tests](rattle/tests/native_effects/variants.sh) check both contracts independently. Substituting `Trace` for `Silent` in `production` violates the permission limit. Returning zero from `Silent` violates the postcondition.

Ordinary traits, implementations and method calls are the default syntax. The compiler also accepts the older `effect`, `handler` and `perform` spellings.

## Inference and proofs

The [inference pass](rattle/compiler/types/src/effects.rt) proposes a permission limit from the body and argument types. The [contract generator](rattle/compiler/types/src/effect_limits.rt) translates written and inferred limits into Rattle’s existing `limited_to` contracts. AnTT checks the proposed limit. A failed proof is a build error.

The compiler tries inference automatically on ordinary functions and inherent methods. Trait declarations still need contracts for the guarantees their callers rely on. Built-in runtime crates retain their handwritten contracts. Unsupported bodies keep Rattle's default contract, which can be too broad for a caller. Write an explicit limit when an API must retain a specific guarantee across implementation changes.

### Conditional permissions

In the [clock example](rattle/tests/native_effects/rows/src/lib.rt), the inferred permission depends on the branch and the receiver.

```rattle
pub fn gated<C: Clock>(left: &C, right: &C, enabled: bool) -> u64
{
    if enabled { left.millis(); }
    right.millis()
}
```

When `enabled` is false, the caller needs permission to read only `right`. When it is true, the caller needs permission for both clocks.

A precondition can rule out a branch entirely.

```rattle
pub fn disabled<C: Clock>(clock: &C, enabled: bool) -> u64
    requires { enabled ≡ false }
{
    if enabled { twice(clock) } else { 0 }
}

pub fn offline<C: Clock>(clock: &C) -> u64
    effects {}
{
    disabled(clock, false)
}
```

AnTT checks that the call to `twice` is unreachable under the premise. The caller must establish that premise. Inference currently recognizes direct Boolean equalities of this form. More complex facts may require an explicit limit.

Returning a field can also have effects. For example, [`Interner::finish`](rattle/compiler/types/src/interner.rt) moves out its table and drops the remaining hash map. For an owned parameter, the compiler can propose an empty allowance when the result is a single struct literal containing every argument exactly once as a whole value. See the [linear reservation example](rattle/tests/native_effects/reservations/src/lib.rt).

```rattle
pub fn pending<T>(request: T, spent: u8) -> Pending<T>
    ensures { result.request ≡ request × result.spent ≡ spent }
{
    Pending { request, spent }
}
```

The construction transfers responsibility for the request. Its eventual disposal has a separate contract. Returning just one field, discarding a temporary, or calling an arbitrary conversion falls outside this rule. An explicit public limit still takes precedence.

For integer helpers with postconditions, the compiler also recognizes simple local bindings, casts, nested binary operations and conditionals with single-expression arms. Both arms must fit the fragment. Existing proofs still have to establish the arithmetic bounds and the result.

### Effect polymorphism

A generic helper can inherit the permissions of its callbacks. This [example](rattle/tests/native_effects/callbacks/src/lib.rt) combines the permissions of `first(value)` and `next(value)`.

```rattle
pub fn pair<F: Fn(u8), G: Fn(u8)>(first: &F, next: &G, value: u8)
    requires { F-Fn.pre first.now value }
    requires { G-Fn.pre next.now value }
{
    first(value);
    next(value);
    first(value);
}
```

The second call to `first` uses the same permission as the first call. A permission alone places no bound on the number of calls. Inference supports common forwarding patterns, aggregate construction and simple branches. It does not solve arbitrary recursive call graphs or infer general effect rows.

### Panic and termination

The [exclusion example](rattle/tests/native_effects/exclusions/src/lib.rt) allows all effects except panic and makes termination conditional on the callback.

```rattle
pub fn run_once<F: Fn()>(f: &F)
    requires { F-Fn.pre f.now tt }
    requires safe { ¬ (F-Fn.call-allows this-call f tt panic) }
    total_if { F-Fn.call-total_if this-call f tt }
    effects { all_but panics }
{
    f()
}
```

The safety premise excludes panic for this invocation. Heap abort remains a separate effect. An infinite loop can satisfy an empty permission limit, so excluding divergence requires a termination proof.

## What changed in two libraries

We compared local copies of two libraries with the same eight permission guarantees. We first wrote all eight limits explicitly, then removed the ones the compiler could infer. The original libraries left these guarantees implicit, so counting annotations against their original sources would give a misleading result.

| Library | Handwritten limits before inference | Handwritten limits after inference |
| --- | ---: | ---: |
| `rattle-service` | 3 | 1 |
| `rattle-async` | 5 | 1 |
| **Total** | **8** | **2** |

Inference removed six of the eight limits. We checked six downstream callers that required `effects {}` so we could tell whether callers could actually use the inferred guarantees. Two limits remained explicit. `Holding::cancel` permits the effects of both field destructors. `Budget::ask` promises an empty limit across a branch that calls `Budget::full`.

The [current comparison](docs/effect-design/evidence/integration.md) also tests the latest library checkouts with six independently compiled callers. The previous compiler proved one of those six narrow permissions. This change proves all six. On the pinned study fixtures, the working seven-limit comparison falls to two written limits. Both the eight-limit control and the two-limit variant pass the producers’ and consumers’ theorem and typing checks. Proof refactoring in the study fixtures is held constant, so the change measured here is five fewer maintained permissions relative to the seven-limit baseline.

## Continuations

The [`handle!` macro](rattle/effects/src/lib.rt) packages the statements following the first request into a closure. The handler receives that closure as its final argument. In this [example](rattle/tests/native_effects/capture/src/main.rt), the closure captures an exclusive borrow of `slot`.

```rattle
handle! {
    let reply: bool = perform h.feed();
    let previous = *slot;
    *slot = reply;
    previous
}
```

The handler calls the continuation with `true` and then `false`. Starting with a false slot, the first call returns false and writes true. The second returns true and writes false. Both calls use the same storage.

| Continuation bound | Behavior in the examples |
| --- | --- |
| `FnOnce` without `Copy` or `Drop` | Consume the continuation once on normal return. |
| `FnOnce + Drop` | Call once or cancel by dropping the captured state. |
| `FnMut + Drop` | Call repeatedly in sequence, retaining mutations. |
| `Fn + Drop` | Call repeatedly through shared access. |

The examples also require `Unconditional` so the handler can invoke the closure without establishing another precondition. Capture is limited to the block. Suspending arbitrary callers and cloning a live stack remain outside the [current design](rattle/tests/native_effects/CONTINUATIONS.md).

## Retry and request counts

The [retry example](rattle/tests/native_effects/retry/src/main.rt) makes a fresh request on each iteration.

```rattle
let mut n = 0u64;
while n < limit {
    let success = a.attempt();
    n += 1;
    if success {
        return (n, true);
    }
}
(n, false)
```

The function allows attempts on a changing handler only when the original limit is positive.

```rattle
effects { λ this-call a limit.
    only_if (Lift (0 < limit)) (at_some _ (A-Attempt.attempt-allows this-call)) }
```

The compiler supplies the handler's old and new values as the witness for `at_some`. AnTT proves `0 < limit` from the loop test and checks the panic obligation. The [loop invariant](rattle/tests/native_effects/retry/proofs/Invariants.antt) still relates the result to the handler’s counter, and a decreasing measure establishes termination.

A separate [scalar certificate](rattle/compiler/cli/requests/tests/counter_free.rt) proves an upper bound on direct calls for this loop shape without a handler counter. That proof uses a simplified model of MIR. It does not establish all the original protocol postconditions.

## Named requests on the abstract machine

The optional [request checker](rattle/compiler/cli/requests/README.md) generates AnTT proofs for a subset of Rattle's intermediate representation (MIR). In the [channel example](rattle/compiler/cli/requests/tests/counter_free.rt), `repeat_delivery` calls `deliver` twice. Each delivery calls a helper that peeks twice, then sends once.

| Quantity | Upper bound |
| --- | ---: |
| Direct calls from `repeat_delivery` | 2 |
| `Channel::peek` requests through helpers | 4 |
| `Channel::send` requests through helpers | 2 |

The [rules](rattle/compiler/cli/requests/tests/tree.json) are external to the library. AnTT checks the function bodies and the mapping from method slots to runtime callees. For named operations, it checks every finite execution prefix of the initial thread under Rattle's abstract machine semantics. The count follows local helpers and excludes requests inside handlers and other threads.

The local check uses only the current crate’s MIR. The optional `--verdict` mode checks imported helpers and implementation tables against the linked program. Both modes require supported MIR. The [loop tests](rattle/compiler/cli/requests/tests/loops.sh) illustrate two kinds of inference.

* In the scalar model, the checker finds a counter and the cost of one iteration for each loop. A loop that polls twice per iteration and runs four times can prove exactly eight calls. Removing a poll violates the lower bound.
* On execution trees, the checker can track a Boolean across iterations. Suppose a loop polls once and clears a flag. On the next iteration it polls once more and exits. The checker infers that the loop needs two calls when the flag is set and one when it is clear. Resetting the flag to true fails the proof. More general state-dependent budgets still need a [preservation proof](rattle/compiler/cli/requests/tests/Counted.antt.in).

The [thread checker](rattle/compiler/cli/requests/Threads.antt.in) infers how to divide a budget at a spawn. In the [source example](rattle/compiler/cli/requests/tests/launch.rt), the parent makes one request and the worker makes two. The bound is three for any schedule. Spawning a second worker raises it to five. The compiler generates all four MIR bodies. The test checks their types and request budget. The unsafe launcher still needs its own source-level safety proof.

AnTT can reason about arbitrary memory and system call replies and nondeterministic choices. It can also prove a bound on a thread that waits forever if the proof identifies a recurring state and shows that the same budget is available every time it returns. See the [scheduler examples](rattle/compiler/cli/requests/tests/Concurrent.antt.in).

Use `--verdict --all-threads` to check from the native entry point. The [three-crate test](rattle/compiler/cli/requests/tests/boundaries.sh) links the full standard library and verifies two calls through an imported generic helper. AnTT checks the application's lookup tables against the executable before using them in the proof. The generated proof still has a limited search depth.

## Native verification

The [example application](rattle/tests/native_effects/app/src/main.rt) calls both byte handlers. Its [entry-point proof](rattle/tests/native_effects/app/proofs/Guarantee.antt) permits writes only to descriptor 2. The x86-64 Linux executable passed its verdict and emitted one `R` on standard error in testing. The permission does not guarantee that a write succeeds.

We changed the [three-crate application](rattle/compiler/cli/requests/tests/boundaries.sh) by adding one more call to the silent production handler.

| Version | Checked upper bound on `observe` | Calls to `_write` in compiled `main` | Output on stderr |
| --- | ---: | ---: | --- |
| Original | 2 | 1 | `R` |
| Extra silent call | 3 | 1 | `R` |

**The executables were byte-for-byte identical.** The modified application failed the original request limit of two and passed at three. A restriction on writes alone would accept either version. The same distinction matters when a retry policy limits attempts even if a handler answers from a cache.

The [proof](rattle/compiler/cli/requests/INVESTIGATION.md) connects these results to the backend’s trace guarantee. An observed Linux trace has an explanation in the linked MIR that satisfies the request bound. The trace omits internal trait dispatch, so the bound tells us nothing about how many native call instructions executed.

## How close are we to upstream Rattle’s standard?

[Upstream Rattle](rattle/README.md#bootstrapping) defines its formal semantics at MIR and trusts the frontend to translate source into MIR. Its verified backend relates MIR behavior to executable behavior under the [threat model](rattle/docs/THREAT_MODEL.md). The compiler builds from AnTT, recompiles itself and checks that the final two optimized builds match byte for byte. AnTT can [independently recheck the backend proofs](rattle/bootstrap/recheck/README.md). The final compiler executable still links trusted components.

Our goal is to preserve those guarantees and identify any new assumptions the effects system introduces. A successful verdict for an application establishes a property of that application. Verifying the compiler that produced it is a separate task.

### Verifying the compiler

The compiler checks the ordinary program verdict first, then checks the optional request proof against the same program. The [prover](rattle/compiler/proving/prover/src/verdict.rt) keeps the original verdict specification.

In the earlier baseline, all nine production compiler crates changed by that experiment passed their individual theorem and typing checks against their dependencies’ contracts. Eight ran through Bazel. The build ran out of space before the command-line crate, so we ran its remaining actions directly using Bazel’s arguments and fresh proof caches. Those checks found two issues. Inference missed a destructor when returning a field, and the verdict reader needed an explicit error return for invalid UTF-8.

To reproduce the crate checks from `rattle/`, build `build/effects` and run the first command. The second requests the separate whole-program verdict. It requires all compiler dependencies and considerably more disk space.

```sh
bazel test --jobs=4 --//bazel:rattle=//:native_effects //compiler:effects_proofs
bazel test --jobs=4 --//bazel:rattle=//:native_effects //compiler/cli/rattle:rattle_verdict_test
```

The request checker passed 77 regression checks at [the revision assessed here](https://github.com/by77er/rattle/commit/20c49841bf6759be49762250b69049ba39a618f6), including deliberate violations. The fork still lacks a whole-compiler verdict and a reproduced bootstrap.

For a fresh end-to-end attempt on a large Linux worker, run `bash bootstrap/verify-fork.sh /absolute/path/to/new-directory` from rattle/. It uses a detached worktree of the committed revision, keeps the build logs, compares stages 4 and 5, requests the aggregate tests and rechecks the verified backend with both kernels. The final `passed` file records successful completion of all commands. This driver uses the repository's trusted-build procedure and assumes a trusted checkout. Read the [resource estimates and trust assumptions](rattle/bootstrap/recheck/README.md) before starting it.

### What remains

1. **Reproduce upstream’s verification process.** Run the aggregate compiler proofs and verdicts, verify the standard library and complete a clean bootstrap from AnTT. Check that the final optimized builds match, independently recheck the backend proofs and document the remaining trust assumptions. Measure clean and incremental build times against upstream.
2. **Make inference predictable across library boundaries.** Extend coverage to recursion, dynamic dispatch, owned captures and implicit drops. Preserve checked summaries across crates and invalidate them when dependencies change. When inference falls back to a broad contract, show the programmer which call or destructor caused it.
3. **Make the compiler specify the request theorem.** The source-policy driver now constructs acceptance obligations separately from proof search. Move selector resolution into the compiler and prove that the chosen meter counts the intended source events.
4. **Scale quantitative proofs to larger programs.** Prove summaries once per library and compose them at call sites. Infer relationships between multiple loop variables and discover recurring thread states. Distinguish an exhausted proof search from a demonstrated budget violation. The [two receiver examples](rattle/compiler/cli/requests/INVESTIGATION.md#native-proof-search) show why this matters. Finish the unsafe launcher’s source safety proof and repeat the library experiments on the current fork.
5. **Specify resumable handlers beyond a single block.** Define how nested handlers propagate requests, what happens to captured resources on cancellation or panic, and which invariants each resumption must preserve. Extending capture across callers would also require a lowering strategy with verified ownership and resource behavior.

The first priority is compiler verification. The new examples cover explicitly forwarded suspension sites and named policies. Automatic discovery of suspended callers and inference of general effect rows remain open.

See the [verification investigation](rattle/compiler/cli/requests/INVESTIGATION.md), [upstream overview](UPSTREAM.md), [Rattle guide](rattle/README.md), [AnTT documentation](antt/README.md), [x86 model](x86-model/README.md), [license](LICENSE) and [notices](NOTICE).
