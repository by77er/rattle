# Algebraic effects in Rattle

Suppose you're testing a function that checks whether a deadline has passed. You want to run the same code just before the deadline and just after it. You could pass a clock to the function. But what if the code that actually reads the clock is several calls away?

An *effect* names an operation a computation can request. A *handler* supplies an implementation for a particular stretch of code. We can choose a clock at the point where we run the test and read it wherever we need the time.

> The scoped syntax is available through the experimental effects driver. Rattle checks the generated program. The general proof that translation preserves source behavior and the clean compiler release checks are still in progress.

## Choosing a clock

Let's declare an operation and give it a simple implementation. We'll measure time in ticks that fit in a byte.

```rattle
effect Clock {
    fn now() -> u8;
}

#[derive(Clone, Copy)]
struct Fixed { value: u8 }

handler Clock for Fixed {
    fn now(&self) -> u8 { self.value }
}
```

`Clock` describes what we can ask for. Each `Fixed` value carries its own answer. Leaving the receiver out of the declaration gives the handler shared access by default. Now we can write the part that needs the time.

```rattle
fn read() -> u8 { perform Clock.now() }

fn expired(deadline: u8) -> bool {
    read() > deadline
}
```

`perform` requests an operation from the current handler. The driver infers that `read` needs a clock and that `expired` inherits that requirement. Neither function has to know how we get the time.

Let's run the test with two different clocks.

```rattle
fn main() -> u8 {
    handle {
        if !expired(10) { return 1; }
        let hidden = handle { expired(10) } with { Clock => Fixed { value: 5 } };
        if hidden { return 2; }
        if expired(10) { 0 } else { 3 }
    } with { Clock => Fixed { value: 20 } }
}
```

The first call sees 20, so the deadline has passed. The inner `handle` installs a clock that reads 5. When we leave that block, the next call sees 20 again. The program returns zero.

The nearest binding for the requested effect wins. A block can supply several effects, or handle just one and leave the others to its caller. If we remove the outer clock, the first and last calls still need one. The driver reports the unhandled request and the calls that led to it.

## What crosses a function call?

`Clock` is a *direct* effect. The driver gives `read` a hidden handler argument and arranges for `expired` to pass it along. The operation returns like any other method call. Nothing needs to save the rest of the computation.

Rattle's borrowing rules apply to the handler. We can share a clock that only reads its state. A counter that changes on each request needs exclusive access. If we need two counters, we can give them distinct names.

```rattle
effect Counter {
    fn advance(&mut self, by: u8) -> u8;
}
instance Left: Counter;
instance Right: Counter;
```

A binding such as `with { Left => &mut a, Right => &mut b }` lets the computation update either counter. Binding both to `&mut a` would create overlapping exclusive loans. Rattle rejects it.

We can also redirect a request to an enclosing binding. In `handle { pair() } with { Left => forward Right, Right => forward Left }`, each name on the right refers to the surrounding scope. The two rules exchange the counters for the duration of `pair()`.

## Proving something about every handler

Suppose we want to trace the bytes going into a parser. A debugging handler might print the byte and a production handler might do nothing. Either way the parser must get the original byte back.

Put this code in a crate called `provider`.

```rattle
pub effect Tap {
    fn observe(value: u8) -> u8
        ensures { result ≡ value };
}

pub fn inspect(value: u8) -> u8
    ensures { result ≡ value }
{
    perform Tap.observe(value)
}

pub fn relay(value: u8) -> u8
    ensures { result ≡ value }
{
    inspect(value)
}
```

The proof of `inspect` uses the contract of `observe`. The proof of `relay` uses the contract of `inspect`. We can check both before choosing a handler.

Here is a client crate called `app`.

```rattle
#[derive(Clone, Copy)]
struct Silent;

handler provider::Tap for Silent {
    fn observe(value: u8) -> u8 { value }
}

fn read(value: u8) -> u8
    ensures { result ≡ value }
{
    provider::relay(value)
}

fn main() -> u8
    ensures { result ≡ 0 }
{
    let byte = handle { read(42) } with { provider::Tap => Silent };
    if byte == 42 { 0 } else { 1 }
}
```

Try changing the body of `Silent::observe` to `0`. The implementation would violate the operation's contract for every nonzero byte. We don't have to find a failing call in `main` to catch the mistake.

We can ask three different questions about this program.

* **What answer may a handler give?** The `ensures` clause requires the original byte.
* **What may the program do?** A primitive permission ceiling such as `effects {}` rules out I/O and panic. A tracing implementation that writes to standard error needs permission for that write. `effects { call_on "write" 2 }` limits the descriptor. Rattle's confinement rules still apply. A permission to write doesn't require a write, and an empty ceiling doesn't promise termination.
* **How often may we ask?** Calling `observe` twice could return exactly the same byte and make no additional system calls. A request budget can still catch the duplicate.

When a request count matters, pass an optional policy file to the checker with `--policy observe.json`. The project manifest stays unchanged. You can check the same program with a different budget by selecting a different file. Here is `observe.json`.

```json
{
  "root": "app::main",
  "scope": "initial",
  "limits": {"provider::Tap::observe": 1}
}
```

The checker must prove that execution starting at `app::main` requests at most one observation. There is no runtime cutoff. Insert a second `read(42)` inside the same handler and the bound fails, even with `Silent`. The `initial` scope follows verified helpers on the initial thread. It excludes indirect calls, the bodies of handlers and other threads. Use `all` to include nested calls to the selected implementations and spawned workers.

## When the handler can stop the computation

What if a handler should be able to decline a request? Suppose we read a number, ask a gate whether we may use it and then read a second number. A negative answer should let us finish the calculation. Cancellation should skip the second read and leave the caller's slot alone.

We declare the operations with `suspend effect` so their handlers can choose whether to resume.

```rattle
suspend effect Sequence {
    fn next(previous: u8) -> u8;
}
suspend effect Gate {
    fn enter(count: u8) -> bool;
}

fn next(last: u8) -> u8 {
    perform Sequence.next(last)
}

fn combine(slot: &mut u8) -> u16
    ensures { result ≤ 510 }
    canceled { slot.new ≡ slot.old }
{
    let first = next(*slot);
    let admitted = perform Gate.enter(first);
    let second = next(first);
    *slot = second;
    if admitted { first as u16 + second as u16 } else { 0 }
}
```

The *continuation* is the work waiting for a reply. At `Gate.enter(first)` it includes the second call to `next`, the assignment and the final calculation. The caller's exclusive loan of `slot` stays live while that work is pending.

Notice where we put the assignment. The `ensures` clause bounds a successful result. The `canceled` clause promises to restore the original slot on cancellation. Moving the assignment before the second read would leave a path where that read could be cancelled after the write.

Let's put the gate inside the sequence handler.

```rattle
fn test(stop: bool) -> (Option<Option<u16>>, u8, u8) {
    let mut slot = 7;
    let mut count = 0u8;
    let result = handle {
        handle { combine(&mut slot) } with {
            Gate.enter(n) => if stop { None } else { Some(n != 0) },
        }
    } with {
        Sequence.next(key) => {
            count = count.saturating_add(1);
            Some(if key == 7 { 40 } else if key == 40 { 2 } else { 0 })
        },
    };
    (result, slot, count)
}
```

The first request passes through the gate's block to the outer sequence handler. Its reply, 40, travels back through `next` to `combine`. Now the inner handler gets to decide what happens.

| Gate reply | Result of the outer block | Final slot | Sequence requests |
| --- | --- | --- | --- |
| `Some(true)` | `Some(Some(42))` | 2 | 2 |
| `Some(false)` | `Some(Some(0))` | 2 | 2 |
| `None` | `Some(None)` | 7 | 1 |

The test produces the first and last rows. To try the middle row, change `Some(n != 0)` to `Some(false)` and call `test(false)`. Both Boolean replies resume the computation. Only `None` cancels it. The two layers of `Option` tell us which block finished. The outer handler can finish successfully even when the inner one cancels.

A handler can give the whole block a different answer type by providing both exit clauses. For example, add these clauses alongside `Gate.enter` to turn a cancelled calculation into zero.

```rattle
return value => value,
cancel => 0,
```

The inner block now produces a `u16`. Change the first member of the return type of `test` to `Option<u16>` to match the new outer result. The caller loses the distinction between cancellation and a successful zero. Keep the nested answer if that distinction matters.

## Requiring a reply

Sometimes a clause must reply whenever it returns. Starting from the original `test`, replace the gate clause with this one.

```rattle
Gate.enter(n) once k => k.resume(n != 0),
```

`k` is the right to supply one reply. Rattle won't let the clause copy it or quietly drop it. Calling `resume` consumes it and produces a receipt for the driver. The driver can then continue the computation. The call to `resume` itself doesn't return the final sum.

A caller can use this in a proof. If the gate block returned `None`, the handler's contract would have to admit a final refusal. The generated clause promises a `Some` reply, so that case is impossible. This tells us what happens on return. Termination is a separate obligation.

The driver represents suspended work with pinned futures. Calls that may suspend carry the state needed to continue. A direct operation or an ordinary helper that cannot suspend still runs as a regular call. An enclosing task can cancel even when a particular clause must reply.

For a bounded search we might want to try two answers. One way to do that is to reply with a pair of candidates and run an explicit `FnMut` closure once for each candidate. The second call sees the first call's mutations. This keeps a single owner of the pending future. It gives us no way to copy an arbitrary suspended stack.

## Counting a request that gets cancelled

Imagine that asking for a reservation spends one attempt. If we charge only when the reply arrives, a caller can cancel and retry for free. We can charge the operation when the request becomes visible to its handler.

```rattle
suspend effect Reserve {
    fn ask(key: u8) -> u8 charges count;
}
```

The surrounding computation supplies `count: &mut u8`. The driver passes the counter through the functions that need it. Their contracts can mention `count.old` and `count.new`. The producer cannot reset the counter in its body.

A request needs room for one increment. An unpolled request costs nothing. Publishing it spends one attempt, and cancellation leaves that charge in place. Starting with zero, a producer that promises `count.new ≤ 1` must rule out a second publication even if both replies would be identical. This counter measures publications. The number of times a handler runs is a separate property.

## Checking the examples

From the repository root, start in `rattle/` with the matching Rattle development toolchain installed. Build the driver inputs once.

```sh
cd rattle
bazel build --output_groups=default //compiler/cli/rattle:rattle.effects_dev //compiler/cli/requests
install -Dm755 bazel-bin/compiler/cli/rattle/rattle.effects_dev build/effects
bazel build --//bazel:rattle=//:native_effects //effects //tests/native_effects/app //tests/native_effects/bench:inputs
```

The examples above are included in the tree. Each invocation writes to a fresh directory. Dependencies come before clients.

```sh
driver=compiler/cli/scoped/check.py
cases=tests/native_effects
out=$(mktemp -d)

python3 -B "$driver" --core --native -o "$out/clock" app="$cases/scoped/clock.rt"
python3 -B "$driver" --core --policy "$cases/scoped/observe.json" -o "$out/tap" \
    provider="$cases/scoped/provider.rt" app="$cases/scoped/client.rt"
python3 -B "$driver" --core --suspend --native -o "$out/nested" app="$cases/resumable/nested.rt"
"$out/nested/checked/app"
```

The driver checks the generated Rattle program and its typing. `--native` also requests a linked executable and an unconditional verdict. A policy requires that verdict too. Look in `$out/nested/app/src/` to see the generated functions and in `$out/nested/routes.json` to see how the driver resolved each request.

The driver checks the translation against the source tokens. The native proof also checks selected connections in the linked program, including which port a request uses. These checks can catch a swapped handler even when both handlers have the same type. The general proof relating every source continuation to every reachable execution of the generated code remains open.

## Further reading

* [Scoped syntax, inference and examples](docs/effect-design/COMPOSABLE-GUIDE.md)
* [Proofs and remaining assumptions](docs/effect-design/COMPOSABLE-VERIFICATION.md)
* [Project plan and acceptance checks](EFFECTS.md)
