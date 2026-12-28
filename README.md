# Algebraic effects in Rattle

Suppose you add a call to a tracing hook. The hook returns its argument unchanged, and in production the call compiles away. Can you still prove that the program requested a trace at most twice?

This fork lets you check three things independently. A trait contract says what a handler must do. The compiler infers which permissions a caller needs from the handler it supplies. A separate policy bounds how often the program can request the operation, even when the handler does nothing.

> [!WARNING]
> This is a research fork. The modified compiler hasn't completed its own verification and bootstrap checks. Don't use it for deployment or to verify untrusted code.

## Operations and handlers

In the `requests` crate, `Tap::observe` is the operation and `inspect` requests it. We leave the choice of handler to the caller.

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

The contract gives `inspect` everything it needs to prove its postcondition. We haven't specified whether observing a byte involves I/O. That depends on which implementation of `Tap` we pass in.

Here are the two handlers in the `adapters` crate.

```rattle
use requests::{Tap, inspect};

#[derive(Clone, Copy)]
pub struct Silent;

impl Tap for Silent {
    fn observe(&self, byte: u8) -> u8
        effects {}
    {
        byte
    }
}

#[derive(Clone, Copy)]
pub struct Trace;

impl Tap for Trace {
    #[unconfined]
    fn observe(&self, byte: u8) -> u8
        effects { call_on "write" 2 }
    {
        let payload = [byte];
        match std::io::write(2, &payload) {
            Ok(_) => (),
            Err(_) => (),
        };
        byte
    }
}
```

`Silent` needs no permissions. `Trace` may write to standard error. Both return the original byte, even if the write fails.

## Inferring the caller's permissions

We omitted the `effects` clause on `inspect`. The compiler infers a limit that depends on the receiver and argument of `tap.observe(byte)`. That dependence survives the crate boundary, so these two callers in `adapters` can give different guarantees.

```rattle
pub fn production(byte: u8) -> u8
    ensures { result ≡ byte }
    effects {}
{
    inspect(&Silent, byte)
}

#[unconfined]
pub fn debug(byte: u8) -> u8
    ensures { result ≡ byte }
    effects { call_on "write" 2 }
{
    inspect(&Trace, byte)
}
```

Try replacing `Silent` with `Trace`. The proof of the return value still works, but the proof of the permission fails. If instead you make `Silent` return zero, it's the method's `ensures` clause that fails. The regression tests check that the compiler rejects each edit for the corresponding reason.

## Counting requests

How many times does this program request `observe`? The 2 in `call_on "write" 2` names a file descriptor. It places no bound on writes or observations.

```rattle
#[unconfined]
fn main() -> u8
    effects { call_on "write" 2 }
{
    let b = adapters::production(b'R');
    if adapters::debug(b) == b { 0 } else { 1 }
}
```

The application calls `production` once and `debug` once. Each calls `inspect`, so both requests count even though only one handler writes anything. Adding another call to `production` gave us a byte-for-byte identical executable. The proof for two requests failed and the proof for three passed.

To check the bound without adding a counter, give the policy driver the entry point, the scope and an inclusive limit for each operation. Here's the policy in `compiler/cli/requests/tests/initial.json`, relative to the fork's `rattle/` directory.

```json
{
  "root": "app::main",
  "scope": "initial",
  "limits": { "requests::Tap::observe": 2 }
}
```

With `"scope": "initial"`, the proof follows verified helper calls on the initial thread and charges the request on entry to the handler. Indirect calls, work inside handlers and other threads are outside this count. Choose `"scope": "all"` to include spawned workers and nested calls to the selected implementations.

The driver resolves each method name and asks AnTT to check every limit against the linked program. A bound of two allows zero requests. It gives no guarantee that either request completes.

The checker can run out of search depth or encounter a program it doesn't support. Either way it leaves you without a checked executable. A failed proof by itself doesn't show that any execution exceeds the bound.

## When to write an explicit limit

Permissions can depend on a branch too. In this clock example, a caller that passes `false` only needs permission to read `right`.

```rattle
pub trait Clock {
    fn millis(&self) -> u64;
}

pub fn gated<C: Clock>(left: &C, right: &C, enabled: bool) -> u64
{
    if enabled { left.millis(); }
    right.millis()
}
```

The inference pass recognizes a limited set of bodies, including some constructors, integer calculations, branches and calls through generic bounds. It gives up if it can't account for the whole body. You then get Rattle's usual default, which may be too broad for your caller. Once the compiler proposes a limit, a failed proof is a build error. Write the clause yourself if you want a public guarantee to stay the same when you change the body.

## What changed in two libraries

We wrote out eight permission limits in copies of rattle-service and rattle-async. We then removed each clause that the compiler could infer and checked the callers in separate crates. That last step matters because a library can verify on its own while giving its callers too little information.

| Library | Written explicitly | Still needed with inference |
|---|---:|---:|
| rattle-service | 3 | 1 |
| rattle-async | 5 | 1 |

The remaining clauses are on `Holding::cancel` and `Budget::ask`. The first accounts for two destructors. The second keeps an empty limit across a branch. The comparison also checks the unchanged library revisions. The earlier compiler proved one of six narrow caller guarantees on those revisions. This one proved all six.

## Composing handlers

Suppose a library receives several callbacks but needs only the first one. Can it promise to leave the others untouched, even if calling them would require permissions it doesn't have?

The `effects` library represents a row as an ordered collection of handlers. Each callback adapter implements `effects::rows::Invoke` for one call. Choose the adapter according to how you want to pass the callback.

| Expression | What the call takes |
|---|---|
| `once(f)` | Ownership of an `FnOnce` |
| `exclusive(&mut f)` | An exclusive loan of an `FnMut` |
| `shared(&f)` | A shared loan of an `Fn` |

With `use effects::rows::{once, pair, run, run_head};`, you can build a row with `pair(head, tail)`. Calling `run` on the pair invokes both parts in order and needs both permissions. Calling `run_head` needs only the head's permission.

```rattle
let (answer, rest) = run_head(pair(once(f), rest), x);
```

Here the function returns the tail unchanged. It doesn't need permission to call anything in `rest`, or even a `Drop` bound on it. For example, `rest` can be a ticket that must eventually be spent or cancelled. You supply the row and the kind of borrow explicitly. The compiler doesn't infer a general row type.

## Resuming a request more than once

`handle!` turns the rest of its block after `perform` into a closure and passes it as the last argument to the handler. The handler's bound on that argument determines how it can resume the computation. Here `feed` supplies two replies to the same request.

```rattle
use core::marker::Unconditional;
use effects::handle;

#[derive(Clone, Copy)]
struct Flip;

pub trait Sequence {
    fn feed<K: FnMut(bool) -> bool + Drop + Unconditional>(&self, k: K) -> (bool, bool);
}

impl Sequence for Flip {
    fn feed<K: FnMut(bool) -> bool + Drop + Unconditional>(&self, mut k: K) -> (bool, bool) {
        let first = k(true);
        let second = k(false);
        (first, second)
    }
}

fn advance<H: Sequence>(h: &H, slot: &mut bool) -> (bool, bool) {
    handle! {
        let reply: bool = perform h.feed();
        let previous = *slot;
        *slot = reply;
        previous
    }
}
```

Start with `*slot == false`. The first call to `k` stores `true` and returns `false`. The second sees the first call's mutation, stores `false` and returns `true`. So `advance(&Flip, slot)` returns `(false, true)`. Resuming twice doesn't restore the original state between calls.

The exclusive borrow works here because `FnMut` lets the handler resume sequentially. An `Fn` bound would rule out this mutation through the captured borrow. Use `FnOnce` for a continuation that consumes a captured value. The `Drop` bound on `feed` also lets the handler discard the continuation without running it, provided the captures permit that.

## Passing a suspended request to a caller

`handle!` captures only the remainder of its lexical block. To let a request outlive that block, use `suspend!` to return a frame with explicit `resume` and `cancel` branches. Each caller that wants to add work wraps the frame with `after`. The compiler doesn't capture an arbitrary call stack.

Suppose `slot` and `first` are two exclusive borrows of type `&mut u8`. We want to replace the byte in `slot` and give its old value to the waiting caller. The caller in turn wants to replace the byte in `first`.

```rattle
use effects::forward::{Cancel, Resume};
use effects::suspend;

let child = suspend! {
    resume (a: u8) { let old = *slot; *slot = a; old }
    cancel { 0 }
};
let middle = suspend! {
    after child;
    resume (b: u8) { let old = *first; *first = b; old }
    cancel { *first = 1; 0 }
};
```

The `after` clause tells `middle` to wait for `child`. If the two bytes start at 3 and 5, here's what each choice does.

| Call | Final `*slot` | Final `*first` | Return value |
|---|---:|---:|---|
| `middle.resume(7)` | 7 | 3 | 5 |
| `middle.cancel()` | 3 | 1 | `()` |

On resumption the 3 returned by the child becomes the argument `b` of the parent. On cancellation the child runs its cleanup first and the parent ignores the child's answer. If the child blocks, the parent's cleanup might never run.

The `suspend!` macro puts both branches in one move closure. The compiler works out which values and loans to capture. Both branches can use the same exclusive borrow because only one branch runs. Neither frame implements `Copy` or `Drop`. You can pass the outer frame to another caller, but you can't resume it twice or forget it.

## Charging for a cancelled request

Suppose we want to charge an attempt even when the caller gives up before getting a reply. A `Quota` charges the counter when it issues a permit. The caller must resume the permit, cancel it or pass it on. The permit borrows the payload. This leaves the counter free to issue more permits if there are credits left.

We can pass a pending request through a row while a callback decides whether to cancel it. Here's the lifecycle example.

```rattle
#![total]

use effects::forward::{Cancel, Resume};
use effects::quota::Quota;
use effects::rows::{once, pair, run_head};
use effects::suspend;

fn handle(payload: &u8, stop: bool) -> u8
    ensures { result ≡ 1 }
{
    let mut quota = Quota::new(1);
    let permit = quota.issue(payload).unwrap();
    let waiting = suspend! {
        resume (reply: u8) { let _sent = permit.resume(()); reply }
        cancel { permit.cancel(); 0 }
    };
    let decide = |cancel: bool| -> bool
        spec { λ run. total (λ _ _. no_effects) (λ _ _. ⊤) run (λ _ b result. result ≡ b) }
    { cancel };
    let (cancel, pending) = run_head(pair(once(decide), waiting), stop);
    assert!(cancel == stop);
    if cancel { pending.cancel(); } else { pending.resume(7); }
    quota.finish()
}

fn main() -> u8
    ensures { result ≡ 0 }
{
    let payload = 7;
    assert!(handle(&payload, false) == 1);
    assert!(handle(&payload, true) == 1);
    0
}
```

The first `issue` must succeed because the new quota has one credit. A second call would return `None`, even after cancellation. On resumption, `permit.resume(())` gives back the borrowed payload. This example stops there, without sending it over a network.

The contract on `decide` lets us prove `cancel == stop` without giving the callback access to the permit. The frame travels through `run_head` as the untouched tail. Whichever branch consumes it, `quota.finish()` returns one.

A quota counts permits issued by that counter. Starting a fresh quota on each retry would defeat a shared budget. Sending the payload twice after resuming a permit would also break the correspondence between permits and submissions. Use a request policy on the submission method itself when that's the operation you need to bound.

## Running the examples

The examples use the `//effects` library for rows, continuations and quotas. Start in `rattle/` with a compatible bootstrap compiler at `build/rattle` and Python 3.10 or later. Build the development compiler separately at `build/effects` and select it for the example crates.

```sh
bazel build --output_groups=default //compiler/cli/rattle:rattle.effects_dev //compiler/cli/requests
install -m755 bazel-bin/compiler/cli/rattle/rattle.effects_dev build/effects
bazel build --//bazel:rattle=//:native_effects //tests/native_effects/app //tests/native_effects/capture //tests/native_effects/lifecycle
```

Now build the three crates with the two-request policy. Give the driver a new output directory each time. The program writes `R` to standard error.

```sh
dir=compiler/cli/requests
root=tests/native_effects
python3 -B "$dir/enforce.py" "$dir/tests/initial.json" "$root/app/src/main.rt" ./checked-app \
    --dep requests="$root/requests/src/lib.rt" --dep adapters="$root/adapters/src/lib.rt"
./checked-app/app
```

Each `--dep` gives a crate name and the path to its source. List dependencies before the crates that use them. Alongside `app`, you'll find the checked proof in `Lib.antt`, the resolved operation names and limits in `policy.json`, and the axiom check in `audit.log`.

To try a failing build, copy the policy, lower the limit to one and use another output directory.

```sh
sed 's/::observe":[[:space:]]*2/::observe": 1/' "$dir/tests/initial.json" > one.json
python3 -B "$dir/enforce.py" one.json "$root/app/src/main.rt" ./checked-one \
    --dep requests="$root/requests/src/lib.rt" --dep adapters="$root/adapters/src/lib.rt"
```

This command should exit with an error about the request cost and leave `checked-one` absent. The first executable is still available. To check both policy scopes, the frames, the rows and the worker histories together, run `bash tests/native_effects/check-composition.sh`. The suite checks the reasons for the expected failures and returns zero if all checks pass.

## What the proof covers

The request proof uses the same linked program as the ordinary verification run. The driver checks that the axiom allowlists agree, including unused grants, and refuses a conditional verdict. We still trust the front end and the policy tools to map source names to the intended operations in MIR.

The examples were checked with the development compiler. Full compiler verification, the clean bootstrap comparison and the independent backend recheck remain outstanding.

## Further reading

- [Rattle guide](rattle/docs/GUIDE.md) and [language reference](rattle/docs/REFERENCE.md)
- [Design study](docs/effect-design/README.md) and [comparison of the two libraries](docs/effect-design/evidence/integration.md)
- [Native request proofs](rattle/compiler/cli/requests/README.md) and [effect inference tests](rattle/tests/native_effects/README.md)
- [Continuation frames](rattle/tests/native_effects/generated_frames/README.md), [open rows](rattle/tests/native_effects/polymorphic/README.md) and [shared histories](rattle/tests/native_effects/history/README.md)
- [Refund and recovery experiments](docs/effect-design/evidence/settlement.md)
- [Bootstrapping](rattle/README.md#bootstrapping), [backend rechecking](rattle/bootstrap/recheck/README.md) and [threat model](rattle/docs/THREAT_MODEL.md)
- [Upstream README](UPSTREAM.md), [license](LICENSE) and [notices](NOTICE)
