# Algebraic effects in Rattle

Suppose you're writing a library that passes each byte it reads to a callback. You'd like the callback to return the byte unchanged. Some callers want it to write the byte to standard error. Others need to know that the library won't do any I/O. Can you prove both callers right without writing the library twice?

In this fork of Rattle you can give the callback a contract and let the compiler work out which permissions the library needs from its caller. You can also ask for a separate proof of how often the library calls the callback. We'll try all three checks on the same program.

Rattle has structs, traits, closures and borrowing much like Rust. Each value has one owner, who can lend it to several readers with `&` or to one writer with `&mut`. A value is linear by default. On a normal return you have to consume it or pass it on. Implementing `Drop` lets it go out of scope, and implementing `Copy` lets you duplicate it.

Rattle checks contracts with AnTT, a proof assistant. The code in a contract describes the program's values and never runs. The compiler generates proof obligations from the code, and AnTT checks the proofs, including the ones found automatically.

> [!WARNING]
> This is a research fork. The modified compiler hasn't completed its own verification and bootstrap checks. Don't use it for deployment or to verify untrusted code.

## Traits and handlers

A crate is a unit of compilation. Our example has three crates. `requests` defines an operation, `adapters` supplies two implementations, and `app` chooses which one to use at each call.

Here's the code in `requests`. The type parameter `H: Tap` lets `inspect` take a shared borrow of any value that implements `Tap`.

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

The `adapters` crate imports `Tap` and `inspect` with `use requests::{Tap, inspect};`. Here's its first implementation. We call it a handler because it decides what to do when someone requests `observe`.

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

The empty `effects` clause rules out restricted operations, including system calls, panic and heap abort. A function with this clause can still write through a mutable borrow or run forever. For a function that must terminate, you can write `#[total]`. The compiler then asks for a termination proof too.

The other handler, `Trace`, tries to write the byte to standard error. It ignores the result of the write, so even a failed write leaves the return value unchanged.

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

A system call needs `#[unconfined]`. The `effects` clause limits which calls are allowed here. The 2 in `call_on "write" 2` is the file descriptor for standard error. It says nothing about the number of writes.

## Inference and proofs

We left the `effects` clause off `inspect`. The compiler infers that it needs whatever permission `tap.observe(byte)` needs, with this particular receiver and argument. A caller that chooses `Silent` can therefore promise an empty limit. A caller that chooses `Trace` allows writes to standard error. Here are the last two functions in `adapters`.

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

## Calling a callback more than once

A permission to read a clock lets you read it twice. Whether you can call the same closure twice also depends on what it captures. A closure that gives away a linear value can only do that once. One that increments a borrowed counter can do it again after the first call returns.

The rows module lets you write a function that works with either kind of callback. Its `Invoke` trait describes one call. You choose how to supply the callback when you make the value that implements `Invoke`.

| Expression | What the call takes |
|---|---|
| `once(f)` | Ownership of an `FnOnce` |
| `exclusive(&mut f)` | An exclusive loan of an `FnMut` |
| `shared(&f)` | A shared loan of an `Fn` |

A row is an ordered collection of these values. To use the functions below, import `effects::rows::{once, pair, run, run_head}`. You make a longer row with `pair(head, tail)`. Calling `run` on the pair calls both parts in order, so the caller needs both permissions. Sometimes you only want the first answer.

```rattle
let (answer, rest) = run_head(pair(once(f), rest), x);
```

Here the function returns the tail unchanged. It doesn't need permission to call anything in `rest`, or even a `Drop` bound on it. For example, `rest` can be a ticket that must eventually be spent or cancelled. You supply the row and the kind of borrow explicitly. The compiler doesn't infer a general row type.

## Continuations

The work left to do when a request gets its reply is called a continuation. We can put that work in a value called a frame and give it to the caller. The caller can supply a reply with `resume` or give up with `cancel`.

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

The `suspend!` macro puts both branches in one move closure. The compiler works out which values and loans to capture. This lets both branches mention the same linear value, since only one of them will run. Neither frame implements `Copy` or `Drop`. You can pass the outer frame to another caller, but you can't resume it twice or forget it.

You still choose where to suspend and which callers to include. Rattle doesn't capture an arbitrary call stack. If you want to call a continuation twice, the separate `handle!` macro can pass the rest of a lexical block to a handler as a closure. The closure's captures and its `Fn`, `FnMut` or `FnOnce` bound determine which calls are legal.

## Retry and request counts

Suppose we want to charge an attempt even when the caller gives up before getting a reply. A `Quota` issues a linear permit and charges the counter before the caller can use it. The permit borrows the payload. This leaves the counter free to issue more permits if there are credits left.

Here's the complete lifecycle example. `#![total]` asks Rattle to prove termination throughout the crate.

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

The long line under `decide` gives the closure a contract. It says the call terminates, needs no restricted operations, accepts either Boolean and returns its argument. In AnTT, `λ` introduces a function and `⊤` is the proposition that's always true. The caller uses that contract to prove `cancel == stop`. The frame passes through `run_head` untouched, so either branch can still consume it. Finally, `finish` consumes the counter and returns the number of credits spent.

A quota counts permits issued by one counter. If you make a fresh counter for each retry, or send the same payload twice after resuming one permit, you've lost the connection between that count and your submissions. There are two more examples of how to make the connection.

- Two workers each try twice to get a credit under a mutex. Three attempts get distinct serials and one gets zero. The proof keeps a history for each worker and joins the two histories to show that the four results are a permutation of 0, 1, 2 and 3.
- Two refunds share an order's budget. A cancelled request can still reach the provider. In the test, freeing the reservation when a lookup found nothing let an order worth three pay out four. The model only frees the money after a permanent refusal that rules out late payment.

## Native verification

You can also put a bound on an existing program without adding a counter to it. The repository includes this policy in `rattle/compiler/cli/requests/tests/initial.json`. It sets an inclusive upper bound of two requests starting at `app::main`.

```json
{
  "root": "app::main",
  "scope": "initial",
  "limits": { "requests::Tap::observe": 2 }
}
```

Here's the entire application.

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

The policy driver resolves the names, builds the crates and asks AnTT to check the bounds against the linked program. The initial-thread count follows the selected helpers and counts the call when it enters the handler. It excludes indirect calls and other threads. With `"scope": "all"` the checker follows spawned threads and counts calls to the selected implementations inside other handlers too. You can list several fully qualified method names in `limits`. Each gets its own bound, and the build has to prove all of them.

The checker can run out of search depth or encounter a program it doesn't support. Either way it leaves you without a checked executable. A failed proof by itself doesn't show that any execution exceeds the bound.

## Build and test

You'll need x86-64 Linux with AVX2, Git, GCC, Bash 4.4 or later, GNU command line tools, Python 3.10 or later, rustup, network access and Bazelisk installed as `bazel`. The checkout pins the Rust nightly and Bazel version. For a source bootstrap allow 32 GiB of memory and several hours. For the full compiler test suite allow roughly 100 GB of disk.

Start in the directory where you want to clone the fork. If you already have a checkout, replace the first two commands with `cd rattle` from its root. The `antt/` and `x86-model/` directories come with the repository. If you already have a compatible bootstrap compiler at `rattle/build/rattle`, just change into the `rattle/` directory and skip the bootstrap.

```sh
git clone https://github.com/by77er/rattle.git
cd rattle/rattle
(cd ../antt && rustup target add x86_64-unknown-linux-musl)
./bootstrap.sh
```

The bootstrap builds AnTT with Cargo, builds a first compiler with AnTT and uses successive compilers to rebuild Rattle. It compares the last two optimized builds byte for byte before installing `build/rattle`.

Run the remaining commands from the same `rattle/` directory. We keep the development compiler at `build/effects` so that building it leaves the bootstrap compiler in place.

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

Each `--dep` gives a crate name and the path to its source. List dependencies before the crates that use them. Alongside `app`, you'll find the checked proof in `Lib.antt`, the resolved operation names and limits in `policy.json`, and the axiom check in `audit.log`.

To try a failing build, copy the policy, lower the limit to one and use another output directory.

```sh
sed 's/::observe":[[:space:]]*2/::observe": 1/' "$dir/tests/initial.json" > one.json
python3 -B "$dir/enforce.py" one.json "$root/app/src/main.rt" ./checked-one \
    --dep requests="$root/requests/src/lib.rt" --dep adapters="$root/adapters/src/lib.rt"
```

This command should exit with an error about the request cost and leave `checked-one` absent. The first executable is still available. To check both policy scopes, the frames, the rows and the worker histories together, run `bash tests/native_effects/check-composition.sh`. The suite checks the reasons for the expected failures and returns zero if all checks pass.

## What changed in two libraries

We wrote out eight permission limits in copies of rattle-service and rattle-async. We then removed each clause that the compiler could infer and checked the callers in separate crates. That last step matters because a library can verify on its own while giving its callers too little information.

| Library | Written explicitly | Still needed with inference |
|---|---:|---:|
| rattle-service | 3 | 1 |
| rattle-async | 5 | 1 |

The remaining clauses are on `Holding::cancel` and `Budget::ask`. The first accounts for two destructors. The second keeps an empty limit across a branch. The comparison also checks the unchanged library revisions. The earlier compiler proved one of six narrow caller guarantees on those revisions. This one proved all six.

## Verifying the compiler

Rattle states its semantics at MIR, the compiler's intermediate representation. We trust the front end to translate the source and identify the operations named in a policy. The compiler checks the ordinary program first and then checks the request proof against the same program. It compares the two projects' axiom allowlists, including unused grants. The policy driver refuses a conditional verdict.

We checked the examples above with the development compiler. The aggregate compiler run stopped for disk space before any of its ten tests completed. We stopped the clean bootstrap while it was building AnTT. The comparison of the two optimized compiler builds and the independent backend recheck remain outstanding.

To repeat the full check on a larger Linux machine, run `bash bootstrap/verify-fork.sh /absolute/path/to/new-directory` from `rattle/`. Use a fresh directory outside the checkout. The script builds the committed revision in a detached worktree, compares the optimized compilers, runs the tests and rechecks the verified backend with both AnTT kernels. Allow at least 41 GB of memory for that last step. The script records the revision in `passed` only if every step succeeds. The compiler executable still links trusted foreign code, including AnTT.

## Further reading

- [Rattle guide](rattle/docs/GUIDE.md) and [language reference](rattle/docs/REFERENCE.md)
- [Design study](docs/effect-design/README.md) and [comparison of the two libraries](docs/effect-design/evidence/integration.md)
- [Native request proofs](rattle/compiler/cli/requests/README.md) and [effect inference tests](rattle/tests/native_effects/README.md)
- [Continuation frames](rattle/tests/native_effects/generated_frames/README.md), [open rows](rattle/tests/native_effects/polymorphic/README.md) and [shared histories](rattle/tests/native_effects/history/README.md)
- [Refund and recovery experiments](docs/effect-design/evidence/settlement.md)
- [Bootstrapping](rattle/README.md#bootstrapping), [backend rechecking](rattle/bootstrap/recheck/README.md) and [threat model](rattle/docs/THREAT_MODEL.md)
- [Upstream README](UPSTREAM.md), [license](LICENSE) and [notices](NOTICE)
