# Algebraic effects in Rattle

Suppose you're debugging a parser. You'd like to print each byte as the parser reads it. You want to keep the tracing calls in the code so you can turn them on again later, but the production parser must be usable by callers that allow no I/O.

Let's give the parser one operation, `observe`, and let its caller decide what happens when the parser requests it. We'll use the same code to check that tracing preserves the input, that production stays silent and that a test program stays within its tracing budget.

> This fork is experimental. Verification of the modified compiler is incomplete.

## Giving an operation a contract

We'll start with the part of the parser that handles a single byte. Put these definitions in a crate called `requests`.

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

Whenever `inspect(tap, byte)` returns, the parser gets the original byte back. The contract on `observe` is enough to prove that. If a tracing implementation tried to replace a nonprinting byte with a space before returning it, the proof would fail.

What permissions does `inspect` need? We've left its `effects` clause out on purpose. The answer depends on the handler we pass in.

## Choosing a handler

A *handler* is the implementation that answers a request. In a second crate, `adapters`, we'll write two handlers. The production one just hands the byte back.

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
```

The empty `effects {}` gives callers a useful guarantee. If we later add a write to `Silent::observe`, the compiler will reject the change even if we still return the right byte.

The debugging handler tries to write the byte to standard error. If the write fails, the parser should still see the original input.

```rattle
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

Why do we need both annotations? Rattle requires `#[unconfined]` to call `std::io::write`. The `effects` clause then limits the permission to writes on file descriptor 2. Removing the attribute makes the call illegal. Changing the descriptor in the write to 1 would violate the limit.

Now we can give the two entry points in `adapters` different permissions.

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

Rattle infers that `inspect` needs the permissions of `tap.observe(byte)`. It keeps that dependence on `tap` across the crate boundary. When we pass `&Silent`, the required permissions are empty. When we pass `&Trace`, they include the write.

Try replacing `&Silent` with `&Trace` in `production`. The return value still satisfies `ensures`, but the call no longer fits inside `effects {}`. That's why it's worth writing the limit on `production` even when inference can find it for us.

Inference only applies when the compiler can account for the whole body. Otherwise Rattle uses its usual default. If that leaves a caller unable to prove a narrow limit, write the clause on the helper explicitly.

## Catching a duplicate request

Let's exercise both entry points in a crate called `app`.

```rattle
#[unconfined]
fn main() -> u8
    effects { call_on "write" 2 }
{
    let b = adapters::production(b'R');
    if adapters::debug(b) == b { 0 } else { 1 }
}
```

Both calls return `b'R'`. We requested two observations and attempted one write. Now imagine we accidentally insert this line before the call to `debug`.

```rattle
let b = adapters::production(b);
```

The result is the same. We still attempt just one write. Both permission checks pass. How can we catch the extra request?

Give the request checker a policy. For this example we want at most two calls to `Tap::observe` starting at `app::main`.

```json
{
  "root": "app::main",
  "scope": "initial",
  "limits": { "requests::Tap::observe": 2 }
}
```

The checker follows the calls through `production`, `debug` and `inspect`. Each entry into an `observe` handler costs one request, even when that handler is `Silent`. The original program passes. With the extra line we'd need a limit of three. We can keep the limit at two and remove the duplicate instead.

Choose the scope to match the question you're asking. `initial` follows verified helpers on the initial thread. It excludes indirect calls, calls inside handlers and work on other threads. Use `all` to include spawned workers and nested calls to the selected implementations. This policy limits the total across the selected calls. It can't tell whether we observed two different bytes or the same byte twice. A program that never calls `observe` also meets the bound.

## Trying two replies to one request

So far each request has returned once. Suppose we're testing a switch. We want to feed it `true` and then `false`, recording the previous state each time. We'd like to write the state change once and let a handler supply both inputs.

Here's the handler. It gets a function `k` that takes the next input and returns the previous state.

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
```

Where does `k` come from? Inside `handle!`, the code after `perform` becomes a closure. We call that closure the *continuation*. The macro passes it to `feed` as the last argument.

```rattle
fn advance<H: Sequence>(h: &H, slot: &mut bool) -> (bool, bool) {
    handle! {
        let reply: bool = perform h.feed();
        let previous = *slot;
        *slot = reply;
        previous
    }
}
```

Start with `let mut slot = false;` and call `advance(&Flip, &mut slot)`. Each call to `k` picks up at the binding of `reply`.

| Call | Previous state returned | State left in `slot` |
| --- | --- | --- |
| `k(true)` | `false` | `true` |
| `k(false)` | `true` | `false` |

The result is `(false, true)`. The second call sees the first call's mutation. If each reply had started from the original state, we'd have got `(false, false)`.

The `FnMut` bound lets `feed` resume sequentially while the continuation holds an exclusive borrow. Changing it to `Fn` would rule out the assignment through `slot`. Changing it to `FnOnce` would rule out the second call. The `Drop` bound allows a handler to skip the continuation altogether.

## Cancelling a pending request

What if the caller needs to decide later whether to supply a reply? `handle!` captures the rest of a lexical block. With `suspend!` we can package the work into a value, called a *frame*, and pass it to the caller. The frame has two ways to finish, `resume` and `cancel`. Both consume it.

Suppose we allow one attempt to send a payload. Cancelling after the attempt starts should still spend the credit. If we charged only when a reply arrived, a caller could keep cancelling and retrying for free.

We'll use `Quota::issue` to spend the credit before suspending. It returns a permit that borrows the payload. Our example ends when we release that borrow, so we can test the accounting without a network.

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

Follow the call with `stop == true`. Issuing the permit spends the only credit. The frame now holds the permit, and we need to ask `decide` whether to cancel without giving it the permit.

That's what `run_head(pair(once(decide), waiting), stop)` does. The pair forms a *row*, an ordered collection whose first entry is a callback we can invoke once. `run_head` calls that entry with `stop` and returns the untouched tail alongside the answer. It needs only the callback's permissions. Here the tail is our pending frame.

The callback returns `true`, so `pending.cancel()` runs the cancellation branch and consumes the permit. With `stop == false`, `pending.resume(7)` runs the other branch instead. In both cases `quota.finish()` returns one.

A quota counts permits issued by a particular counter. If we created a fresh quota on every retry, each attempt would have its own credit. To limit retries for one payload, keep the same quota across attempts. To check how often the program actually requested a send, put a request bound on the send operation itself.
