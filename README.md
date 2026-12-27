# Algebraic effects in Rattle

This experimental fork of [Anthropic’s Rattle](https://github.com/anthropics/rattle) adds effect inference, explicit permission limits, and proofs about how often a program requests an operation. It implements these features in the Rattle compiler and its AnTT proof system.

A library can request an operation through a trait without knowing how the caller implements it. For example, a library can pass a byte to an observer. One implementation returns the byte unchanged. Another also writes it to standard error. The compiler checks the permissions at each call site. The library author can state the rule about the returned byte once and leave the permissions to inference.

> [!WARNING]
> Research prototype. Rattle has not been security audited. Do not use it for deployment or to verify untrusted code.

| Property | How to express it |
| --- | --- |
| Which restricted operations a function may perform | Use automatic inference or write an `effects` limit. |
| What a function returns or how state changes | Write `ensures` clauses and prove them under the function's preconditions. |
| Whether a function terminates | Use Rattle's totality checks, `total_if`, and decreasing measures where needed. |
| How many times a function may request an operation | Generate an optional [request certificate](rattle/compiler/cli/requests/README.md). |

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

Returning a field can also have effects. For example, [`Interner::finish`](rattle/compiler/types/src/interner.rt) moves out its table and drops the remaining hash map. The compiler only infers an empty permission list when its inputs are scalars or references. A function with owned inputs can still declare a limit and prove it.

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

The [three-crate test](rattle/compiler/cli/requests/tests/boundaries.sh) checks a limit of two `observe` requests. Adding a second call to `production` fails at two and passes at three. Both versions produced byte-for-byte identical executables. The [proof](rattle/compiler/cli/requests/INVESTIGATION.md) shows that an observed Linux trace has an explanation in the linked MIR within the request bound, given the backend’s trace guarantee.

### Verifying the compiler

The compiler checks the ordinary program verdict first, then checks the optional request proof against the same program. The [prover](rattle/compiler/proving/prover/src/verdict.rt) keeps the original verdict specification.

All nine production compiler crates changed by this experiment passed their individual theorem and typing checks against their dependencies’ contracts. Eight ran through Bazel. The build ran out of space before the command-line crate, so we ran its remaining actions directly using Bazel’s arguments and fresh proof caches. Those checks found two issues. Inference missed a destructor when returning a field, and the verdict reader needed an explicit error return for invalid UTF-8.

To reproduce the crate checks from `rattle/`, build `build/effects` and run the first command. The second requests the separate whole-program verdict. It requires all compiler dependencies and considerably more disk space.

```sh
bazel test --jobs=4 --//bazel:rattle=//:native_effects //compiler:effects_proofs
bazel test --jobs=4 --//bazel:rattle=//:native_effects //compiler/cli/rattle:rattle_verdict_test
```

The backend relates executable behavior to the abstract machine under the [upstream assumptions](rattle/docs/THREAT_MODEL.md). Its system call traces omit internal trait dispatch. The request counts above therefore do not establish a count of native call instructions. The modified compiler itself has no end-to-end correctness verdict. Translation from source to MIR remains trusted.

See the [verification investigation](rattle/compiler/cli/requests/INVESTIGATION.md), [upstream overview](UPSTREAM.md), [Rattle guide](rattle/README.md), [AnTT documentation](antt/README.md), [x86 model](x86-model/README.md), [license](LICENSE) and [notices](NOTICE).
