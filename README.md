# Algebraic effects in Rattle

Suppose you're writing a library that passes each byte it reads to a callback. You'd like to let the caller decide what to do with the byte. One caller might print it, another might just return it, and a third might need to show that you called the callback at most twice.

This fork of [Rattle](https://github.com/anthropics/rattle) lets you state all three kinds of contract. You can say which operations a function may perform, what it has to return, and how often it may request an operation. The compiler can infer some of the permissions. Rattle's proof assistant, AnTT, checks them along with the rest of your contracts.

If you're new to Rattle, [the guide](rattle/docs/GUIDE.md) explains ownership, contracts and proofs. We'll use an ordinary trait for the callback, then see what changes when the caller can put off answering a request.

> [!WARNING]
> This is a research fork. The modified compiler hasn't completed its own verification and bootstrap checks. Don't use it for deployment or to verify untrusted code.

## Traits and handlers

The [requests crate](rattle/tests/native_effects/requests/src/lib.rt) has a trait with one method and a function that calls it.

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

The `ensures` clause reads “the return value equals the argument `byte`”. Every implementation of `Tap` has to prove this, so it's enough to know that `H` implements `Tap` to prove the same thing about `inspect`.

Here's one of the [two implementations](rattle/tests/native_effects/adapters/src/lib.rt). We call it a handler because it decides what to do when someone requests `observe`.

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

The empty `effects` clause rules out restricted operations, including system calls, panic and heap abort. A function with this clause can still write through a mutable borrow or run forever. Rattle checks [termination](rattle/docs/REFERENCE.md) separately.

The other handler, `Trace`, tries to write the byte to standard error and returns it even if the write fails. Its clause is `effects { call_on "write" 2 }`. The 2 is the file descriptor. There's no limit here on the number of writes.

## Inference and proofs

We left the `effects` clause off `inspect`. The compiler infers that it needs whatever permission `tap.observe(byte)` needs, with this particular receiver and argument. A caller that chooses `Silent` can therefore promise an empty limit.

```rattle
pub fn production(byte: u8) -> u8
    ensures { result ≡ byte }
    effects {}
{
    inspect(&Silent, byte)
}
```

Try replacing `Silent` with `Trace`. The proof of the return value still works, but the proof of the permission fails. If instead you make `Silent` return zero, it's the method's `ensures` clause that fails. The [tests](rattle/tests/native_effects/variants.sh) make both edits.

Permissions can depend on a branch too. In this [clock example](rattle/tests/native_effects/rows/src/lib.rt), a caller that passes `false` only needs permission to read `right`.

```rattle
pub fn gated<C: Clock>(left: &C, right: &C, enabled: bool) -> u64
{
    if enabled { left.millis(); }
    right.millis()
}
```

The [inference pass](rattle/compiler/types/src/effects.rt) recognizes a limited set of bodies, including some constructors, integer calculations, branches and calls through generic bounds. It gives up if it can't account for the whole body. You then get Rattle's usual default, which may be too broad for your caller. Once the compiler proposes a limit, a failed proof is a build error. Write the clause yourself if you want a public guarantee to stay the same when you change the body.

## Calling a callback more than once

A permission to read a clock lets you read it twice. Whether you can call the same closure twice also depends on what it captures. A closure that gives away a linear value can only do that once. One that increments a borrowed counter can do it again after the first call returns.

The [rows module](rattle/effects/src/rows.rt) lets you write a function that works with either kind of callback. Its `Invoke` trait describes one call. You choose how to supply the callback when you make the value that implements `Invoke`.

| Expression | What the call takes |
|---|---|
| `once(f)` | Ownership of an `FnOnce` |
| `exclusive(&mut f)` | An exclusive loan of an `FnMut` |
| `shared(&f)` | A shared loan of an `Fn` |

A row is an ordered collection of these values. You make a longer row with `pair(head, tail)`. Calling `run` on the pair calls both parts in order, so the caller needs both permissions. Sometimes you only want the first answer.

```rattle
let (answer, rest) = run_head(pair(once(f), rest), x);
```

Here the function returns the tail unchanged. It doesn't need permission to call anything in `rest`, or even a `Drop` bound on it. The [generic caller](rattle/tests/native_effects/polymorphic/client.rt) uses this to carry a linear ticket through a call. You supply the row and the kind of borrow explicitly. The compiler doesn't infer a general row type.

## Continuations

If you need to wait for a reply, you can keep the work that follows it in a value. Here's a [frame](rattle/tests/native_effects/generated_frames/client.rt) that borrows a byte until you either supply a new one or cancel.

```rattle
let child = suspend! {
    resume (a: u8) { let old = *slot; *slot = a; old }
    cancel { 0 }
};
```

The [macro](rattle/effects/src/frames.rt) puts both branches in one move closure. The compiler works out what to capture. Making two closures would be awkward here if both branches needed the same exclusive borrow or the same linear ticket.

A caller can have its own work left to do. The following frame waits for `child`, then writes the child's answer into a second slot.

```rattle
let middle = suspend! {
    after child;
    resume (b: u8) { let old = *first; *first = b; old }
    cancel { *first = 1; 0 }
};
```

With the `Resume` and `Cancel` traits in scope, `middle.resume(7)` writes 7 into `slot`, moves the old byte from `slot` into `first`, and returns the old byte from `first`. Calling `middle.cancel()` instead leaves `slot` alone and writes 1 into `first`. The child handles cancellation first. If it blocks, the parent's cleanup might never run.

Both calls consume the frame. A frame implements neither `Copy` nor `Drop`, so you can't resume it twice or let it go out of scope. You can pass it to another caller. The [longer spelling](rattle/tests/native_effects/generated_frames/README.md) lets you give the closure a contract for each outcome.

You still choose where to suspend and which callers to include. The compiler doesn't capture an arbitrary call stack. The older [`handle!` example](rattle/tests/native_effects/capture/src/main.rt) shows how to give a handler the rest of a lexical block, including a case where the closure can safely be called twice.

## Retry and request counts

Suppose we want to charge an attempt even when the caller gives up before getting a reply. The [lifecycle example](rattle/tests/native_effects/lifecycle/src/main.rt) reserves the attempt before it suspends.

```rattle
let mut quota = Quota::new(1);
let permit = quota.issue(payload).unwrap();
let waiting = suspend! {
    resume (reply: u8) { let _sent = permit.resume(()); reply }
    cancel { permit.cancel(); 0 }
};
```

The permit borrows the payload, so the counter is free for another call to `issue`. Here that call would return `None`. Cancelling the permit doesn't put the credit back. The example passes `waiting` as the tail of a row while a callback decides whether to cancel. It proves that `quota.finish()` returns 1 either way.

A [quota](rattle/effects/src/quota.rt) counts permits issued by one counter. If you make a fresh counter for each retry, or send the same payload twice after resuming one permit, you've lost the connection between that count and your submissions. There are two more examples of how to make the connection.

- [Two workers](rattle/tests/native_effects/history) each try twice to get a credit under a mutex. Three attempts get distinct serials and one gets zero. The proof keeps a history for each worker and joins the two histories to show that the four results are a permutation of 0, 1, 2 and 3.
- [Two refunds](docs/effect-design/evidence/settlement.md) share an order's budget. A cancelled request can still reach the provider. In the test, freeing the reservation when a lookup found nothing let an order worth three pay out four. The model only frees the money after a permanent refusal that rules out late payment.

## Native verification

You can also put a bound on an existing program without adding a counter to it. Save a [policy](rattle/compiler/cli/requests/tests/initial.json) like this one alongside your build instructions.

```json
{
  "root": "app::main",
  "scope": "initial",
  "limits": { "requests::Tap::observe": 2 }
}
```

The [application](rattle/tests/native_effects/app/src/main.rt) calls `production` once and `debug` once. Each calls `inspect`, so both requests count even though only one handler writes anything. Adding another call to `production` gave us a byte-for-byte identical executable. The proof for two requests failed and the proof for three passed.

The [policy driver](rattle/compiler/cli/requests/README.md#build-from-a-policy) resolves the names, builds the crates and asks AnTT to check the bounds against the linked program. The initial-thread count follows the selected helpers and counts the call when it enters the handler. It excludes indirect calls and other threads. Use [`"scope": "all"`](rattle/compiler/cli/requests/tests/dual.json) for the separate checker that follows work across threads. A policy can give several operations different limits.

The checker can run out of search depth or encounter a program it doesn't support. Either way it leaves you without a checked executable. A failed proof by itself doesn't show that any execution exceeds the bound.

## Build and test

Start with the [build instructions](rattle/README.md#building-from-source) for Rattle. From the `rattle/` directory, keep the bootstrap compiler at `build/rattle` and install the development compiler separately.

```sh
bazel build --output_groups=default //compiler/cli/rattle:rattle.effects_dev //compiler/cli/requests
install -m755 bazel-bin/compiler/cli/rattle/rattle.effects_dev build/effects
bazel build --//bazel:rattle=//:native_effects //tests/native_effects/app //tests/native_effects/lifecycle
```

Now build the three crates with the two-request policy. Give the driver a new output directory each time. The program writes `R` to standard error.

```sh
dir=compiler/cli/requests
root=tests/native_effects
python3 -B "$dir/enforce.py" "$dir/tests/initial.json" "$root/app/src/main.rt" ./checked-app \
    --dep requests="$root/requests/src/lib.rt" --dep adapters="$root/adapters/src/lib.rt"
./checked-app/app
```

The directory also contains the checked AnTT source, a record of the policy and a log of the axiom check. Run `bash tests/native_effects/check-composition.sh` to check both policy scopes, the frames, the rows and the worker histories. See [the test guide](rattle/tests/native_effects/README.md) for the individual examples and negative tests.

## What changed in two libraries

We wrote out eight permission limits in copies of [rattle-service](https://github.com/by77er/rattle-service) and [rattle-async](https://github.com/by77er/rattle-async). We then removed each clause that the compiler could infer and checked the callers in separate crates. That last step matters because a library can verify on its own while giving its callers too little information.

| Library | Written explicitly | Still needed with inference |
|---|---:|---:|
| rattle-service | 3 | 1 |
| rattle-async | 5 | 1 |

The remaining clauses are on `Holding::cancel` and `Budget::ask`. The first accounts for two destructors. The second keeps an empty limit across a branch. The [comparison](docs/effect-design/evidence/integration.md) also checks the unchanged library revisions. The earlier compiler proved one of six narrow caller guarantees on those revisions. This one proved all six.

## Verifying the compiler

Rattle states its semantics at MIR, the compiler's intermediate representation. We trust the front end to translate the source and identify the operations named in a policy. The compiler checks the ordinary program first and then checks the request proof against the same program. It compares the two projects' axiom allowlists, including unused grants. The policy driver refuses a conditional verdict.

We checked the examples above with the development compiler. The aggregate compiler run stopped for disk space before any of its ten tests completed. We stopped the clean bootstrap while it was building AnTT. The comparison of the two optimized compiler builds and the independent backend recheck remain outstanding.

To repeat the full check on a larger Linux machine, run `bash bootstrap/verify-fork.sh /absolute/path/to/new-directory` from `rattle/`. It checks a detached copy of the committed revision and records the revision in `passed` only if every step succeeds. Read [the bootstrap notes](rattle/README.md#bootstrapping), [the backend recheck](rattle/bootstrap/recheck/README.md) and [the threat model](rattle/docs/THREAT_MODEL.md) for the resource requirements and what the proofs cover.

The [design study](docs/effect-design/README.md) gives the earlier experiments and alternatives. We kept [the original Rattle README](UPSTREAM.md) alongside this one. The repository includes the [license](LICENSE) and [notices](NOTICE).
