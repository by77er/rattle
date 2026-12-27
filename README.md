# Algebraic effects in Rattle

Imagine adding a debug trace to a network parser. In development you want to see each byte on standard error. In production you want the build to fail if the parser can write anything at all to a file descriptor. You’d like to use the same parser in both builds.

This fork of [Anthropic’s Rattle](https://github.com/anthropics/rattle) lets a library **ask for an operation**, lets its caller **choose how to handle it**, and checks **what the resulting program is allowed to do**. The parser can say “observe this byte” without knowing anything about Linux. The application can still prove which system calls it permits.

Rattle already had a way to prove limits on what a function does. Even a function that needed no special permissions could require a line like this, with a different number of underscores depending on its arguments.

```rattle
spec { λ run. limited_to (λ _ _ _. no_effects) this-clauses run }
```

In this fork you can write the same promise directly.

```rattle
effects {}
```

The more interesting improvement comes when a function *does* need permissions, and which ones depend on the caller. In many cases you can leave the line out entirely.

> [!WARNING]
> Research prototype. Rattle has not been security audited. Do not use it for deployment or to verify untrusted code.

## One request, two handlers

A **trait** declares operations and their laws. An ordinary **implementation** serves as the handler. Our [smallest example](rattle/tests/native_effects/requests/src/lib.rt) has one operation, `observe`. Its `ensures` clause says the returned byte must equal the input byte.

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

There is no separate effect interface to maintain. Existing traits participate in inference without migration. An empty machine allowance can still permit a call to a handler that needs no restricted operations.

Read `H: Tap` as “any handler that provides Tap.” The caller passes one in as `tap`. The compiler works out that `inspect` needs whatever permissions this particular handler needs to observe this particular byte.

Here’s the [production handler and its caller](rattle/tests/native_effects/adapters/src/lib.rt).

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

pub fn production(byte: u8) -> u8
    ensures { result ≡ byte }
    effects {}
{
    inspect(&Silent, byte)
}
```

The same file defines `Trace`. It tries to write the byte to standard error, then returns it. Its limit is `effects { call_on "write" 2 }`. On Linux, file descriptor 2 means standard error.

Two [tests](rattle/tests/native_effects/variants.sh) show why the return value and the permission limit are separate promises.

- Replace `&Silent` with `&Trace` in `production`. The byte still comes back unchanged, but the build fails because the caller promised no restricted operations.
- Make `Silent` return zero. It still performs no I/O, but the build fails because zero needn’t equal the input byte.

An empty limit allows ordinary memory changes. It rules out operations Rattle treats as chargeable, including system calls, panic and heap abort. It doesn’t mean that all program state stays unchanged.

## When should I write a limit?

**Infer what a helper needs. Write down what a caller must be able to rely on.**

Inference runs automatically for ordinary user code. The compiler preserves the handwritten contracts of its built-in runtime crates, because their low-level proofs depend on the precise form of those contracts. Here’s a [clock example](rattle/tests/native_effects/rows/src/lib.rt) from the tests.

```rattle
pub fn gated<C: Clock>(left: &C, right: &C, enabled: bool) -> u64
{
    if enabled { left.millis(); }
    right.millis()
}
```

| Input | Permissions the caller needs |
| --- | --- |
| `enabled = false` | Read the right clock |
| `enabled = true` | Read both clocks |

The compiler keeps track of *which clock* is used, even though both have type `C`. A caller that always passes `false` can promise to use only the right clock. Move the left read outside the conditional and the helper’s inferred limit broadens. The caller’s written promise catches the change.

## How does a proof change the inferred limit?

A caller can supply a fact that rules out a whole branch. Consider a helper that must work offline. The clock is still an argument, but the contract says it will never be enabled.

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

The compiler recognizes the Boolean equality and proposes an empty allowance for `disabled`. The prover checks the body under that premise. In particular it must establish that the call to `twice` is unreachable. The caller has its own obligation to pass `false`. [Try the two mutations](rattle/tests/native_effects/variants.sh) that remove the premise or pass `true`. They fail for different reasons.

This first version recognizes direct premises written as `requires { flag ≡ false }` or `requires { flag ≡ true }`. It also lets ordinary arithmetic proofs justify a quiet expression. More complicated facts may still need a written limit. Inference never supplies a proof of termination or invents a functional postcondition.

## What if the caller supplies a function?

A callback can read a clock, log a message, or do neither. **Effect polymorphism** lets one helper carry the permissions of whichever callback the caller supplies.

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

The caller must meet both callbacks’ preconditions. The inferred limit combines the permission to call `first(value)` with the permission to call `next(value)`. Calling the first callback again spends no additional permission. All three calls still run. The [callback tests](rattle/tests/native_effects/callbacks/src/lib.rt) cover shared, mutable and consuming calls, including a two-argument callback.

The compiler gets these permissions from the callback’s generic bound. It handles direct calls with named arguments, simple forwarding, aggregate construction and single-level Boolean branches. It cannot solve arbitrary recursive call graphs or infer an arbitrary row variable. When the whole body falls outside the supported fragment, Rattle keeps its ordinary default contract. A caller with a narrow limit can then fail until you supply a more precise contract. If an inferred limit itself fails verification, you see a proof error.

## Can I exclude panic and divergence?

Use `effects { all_but panics }` to exclude panic while allowing other operations. For example, a logger may write to a file descriptor. A heap abort is a separate effect. This is a broad public limit. To preserve an inferred callback allowance, put the no-panic requirement on the callback instead.

Divergence is different. An infinite loop can perform no restricted operations. To promise that a call ends, Rattle needs a termination argument. Here is a [checked example](rattle/tests/native_effects/exclusions/src/lib.rt) with both obligations.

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

The second premise says the callback cannot panic on these arguments. The `total_if` clause promises termination whenever the callback guarantees it. Replace that condition with `⊤` and the prover asks why `f` must end. Remove the safety premise and it asks why `f` cannot panic. Neither argument proves the other.

You can read “no divergence” as a goal for the proof system. The syntax today is `total_if`. For a loop, the proof can use a decreasing natural number, as in the retry example below.

## Who decides what happens after a request?

Normally a handler returns a value and the caller carries on. Sometimes the handler needs to decide whether the caller carries on, or try several replies. The work left after the request is called its **continuation**.

Here’s the body of [a function that updates a borrowed slot](rattle/tests/native_effects/capture/src/main.rt). The `handle!` block marks exactly how much code the handler gets to run.

```rattle
handle! {
    let reply: bool = perform h.feed();
    let previous = *slot;
    *slot = reply;
    previous
}
```

The [macro](rattle/effects/src/lib.rt) turns the statements after the request into a closure, a function that remembers the variables it uses. In this example it remembers the exclusive borrow of `slot`. The compiler figures out what to capture. The programmer doesn’t write a frame or clone the stack.

The handler gets that closure as its last argument, called `k`. Here is its body.

```rattle
let first = k(true);
let second = k(false);
(first, second)
```

Starting with a false slot, the first call returns false and leaves true in the slot. The second returns true and restores false. Both calls use the **same slot**. Copying the entire computation would get this example wrong if it also copied the destination.

The operation’s signature tells the compiler how the handler may use the continuation.

| Bound in the example | What it lets the handler do |
| --- | --- |
| `FnOnce` without `Copy` or `Drop` | Consume the continuation once on a normal return. Trying to call it twice or silently lose it fails. |
| `FnOnce + Drop` | Call once or cancel by dropping the captured state. |
| `FnMut + Drop` | Call repeatedly, one call at a time. Each call can see changes left by the previous one. |
| `Fn + Drop` | Try several replies through shared access, as in the example that reads immutable configuration. |

The examples also use `Unconditional`, so a handler can call the closure without first proving a precondition. The compiler [rejects](rattle/tests/native_effects/capture/rejections.sh) using the slot-changing closure where shared access is required.

The request must come first in the block. Nest another block for another request. The handler is passed explicitly, and the macro cannot reach up the stack and suspend arbitrary callers. See the [continuation study](rattle/tests/native_effects/CONTINUATIONS.md) for that open problem.

## Does retry need a continuation?

Usually a loop is enough. A read handler can try three times and give the parser one answer. Resuming the parser three times would parse three answers.

Our [retry example](rattle/tests/native_effects/retry/src/main.rt) issues a fresh request on each attempt. The handler keeps a count and records whether it has succeeded.

```rattle
let mut n = 0u64;
while n < limit {
    let success = perform a.attempt();
    n += 1;
    if success {
        return (n, true);
    }
}
(n, false)
```

An effect limit says which operations may happen. Calling the same operation twice needs the same permission as calling it once. To prove the count, the [loop invariant](rattle/tests/native_effects/retry/proofs/Invariants.antt) ties `n` to the handler’s counter on every iteration. The function stops at the first success. If it returns failure, it has used exactly its budget. A limit of zero needs no attempt permission.

## How can an effect contract shorten a proof?

Inside the loop, `retry` needs permission to call `attempt` on a handler that changes after every try. Its contract allows attempts at any handler state when the budget is positive.

```rattle
effects { λ this-call a limit.
    only_if (Lift (0 < limit)) (at_some _ (A-Attempt.attempt-allows this-call)) }
```

Previously the proof had to name the handler’s old and new values at that exact borrow. The compiler already has both. It now supplies them as the witness for `at_some`. AnTT proves `0 < limit` from the loop test `n < limit` and checks the separate panic obligation. This removed the entire handwritten permission proof from [Lib.antt](rattle/tests/native_effects/retry/proofs/Lib.antt). The counting invariant and termination measure still do real work.

The same rule works for a callback. In `at_some _ (F-Fn.call-allows this-call f)`, the callback is fixed. A call to `f(7)` supplies the missing argument. Its precondition still has to hold.

Use `at_some` only when the contract really allows the final argument to vary per operation. If only one particular receiver may be used, pin it in the contract. The compiler checks the original goal and never broadens a written limit to make a proof pass.

## How many times can a helper make a request?

A retry loop might use a handler that returns a fixed answer and never touches the operating system. You can still care how many times the loop asks. The experimental [request checker](rattle/compiler/cli/requests/README.md) generates AnTT proofs for that separate question.

For example, suppose `helper` calls `a.attempt()` once and `relay` calls `helper` once. This caller needs a budget of two.

```rattle
pub fn twice<A: Attempt>(a: &mut A) -> bool {
    let _first = relay(a);
    relay(a)
}
```

The tool checks a bound for each helper against its compiler-generated body. Callers spend the checked bound at each call. A second theorem proves that following the helper bodies and counting their individual requests stays within the same upper bound in the counting model. Adding a second attempt inside `helper` breaks its old proof, even though the caller hasn't changed. The [example rules](rattle/compiler/cli/requests/tests/bounds.json) live outside the source.

[Tree mode](rattle/compiler/cli/requests/README.md#prove-a-bound-on-rattles-execution-tree) goes further for a subset of MIR. Suppose `deliver` calls a helper that peeks twice, then sends once. Calling `deliver` twice gives these upper bounds.

| What we count | Bound |
| --- | ---: |
| Calls made directly by the outer function | 2 |
| Requests for `Channel::peek` through helpers | 4 |
| Requests for `Channel::send` through helpers | 2 |

The two methods in the [working example](rattle/compiler/cli/requests/tests/counter_free.rt) have the same signature and identical implementations. The checker follows the implementation table to distinguish them. Swapping their prices breaks the proof.

For the [named rules](rattle/compiler/cli/requests/tests/tree.json), AnTT checks the bound across finite executions of Rattle's abstract machine, starting the selected function on the initial thread. The count follows local helpers and stops at the handler boundary. The theorem for a general program requires matching function bodies and method tables. The local example checks those conditions on a fragment assembled from the crate's MIR.

This optional analysis does not yet cover arbitrary loops or count requests from other threads. The machine proof measures logical requests. An optimizer can inline or remove physical calls, and the backend's system call trace does not record these internal events.

## How the compiler checks it

1. **Resolve the call.** Use `trait`, `impl` and ordinary method calls. The older spellings `effect`, `handler` and `perform receiver.method(...)` remain available for compatibility. Inside `handle!`, the leading `perform` marks where to capture the rest of the block.
2. **Work out a candidate limit.** The [inference pass](rattle/compiler/types/src/effects.rt) reads the body and the types of its arguments. It combines permissions, removes duplicates and keeps conditions such as the clock flag.
3. **Prove the limit.** The [contract generator](rattle/compiler/types/src/effect_limits.rt) turns both written and inferred limits into the same kind of obligation for AnTT, Rattle’s proof assistant. A bad guess still has to pass the checker. Callers use the checked contract without reopening the function body.
4. **Check the assembled program.** The [example application](rattle/tests/native_effects/app/src/main.rt) uses both byte handlers. Its [entry-point proof](rattle/tests/native_effects/app/proofs/Guarantee.antt) permits writes only to descriptor 2. The executable passed its verdict on x86-64 Linux. We observed one `R` on standard error and exit status 0. The permission alone doesn’t guarantee that a write succeeds.

Rattle’s backend connects proofs about its intermediate code (MIR) to executable bytes under the [upstream assumptions](rattle/docs/THREAT_MODEL.md). Correct translation from source to MIR is still trusted. The development compiler itself has no end-to-end correctness verdict.

## Try it

Follow the [build and test walkthrough](rattle/tests/native_effects/README.md) from the `rattle/` directory. It keeps the bootstrap compiler at `build/rattle` and the experiment at `build/effects`. After building, run the examples directly.

```sh
bazel-bin/tests/native_effects/app/app          # writes R to standard error
bazel-bin/tests/native_effects/retry/retry      # exits 0 on success
bazel-bin/tests/native_effects/capture/capture  # exits 0 on success
```

For background, see the [original project overview](UPSTREAM.md), [Rattle guide](rattle/README.md), [AnTT documentation](antt/README.md) and [x86 model](x86-model/README.md). See [LICENSE](LICENSE) and [NOTICE](NOTICE) for licensing and attribution.
