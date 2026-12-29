# Handling effects across calls

Suppose a request expires when the clock passes its deadline. A test
needs to choose a time. Only the function reading the clock needs to know
what a clock can do. How do we keep it out of the argument list of every
function between the test and the read?

This guide covers version 1 of the opt-in scoped syntax on
`effects/composable`. It assumes familiarity with ordinary Rattle.
The examples and syntax reference define the source forms for this
version. They can be checked with the scoped driver. The frontend is
still experimental and has no compiler release verdict.

## Choose a clock at the call site

The following program reads a clock through two ordinary functions. The
test sets the clock to 20, temporarily changes it to 5, then checks that
the first setting has been restored.

```rattle
effect Clock {
    fn now() -> u8;
}

#[derive(Clone, Copy)]
struct Fixed { value: u8 }

handler Clock for Fixed {
    fn now(&self) -> u8 { self.value }
}

fn read() -> u8 { perform Clock.now() }

fn expired(deadline: u8) -> bool {
    read() > deadline
}

fn main() -> u8 {
    handle {
        if !expired(10) { return 1; }
        let hidden = handle { expired(10) } with { Clock => Fixed { value: 5 } };
        if hidden { return 2; }
        if expired(10) { 0 } else { 3 }
    } with { Clock => Fixed { value: 20 } }
}
```

`effect` declares operations. The operation here takes no arguments, so
`perform Clock.now()` only needs a clock. `handler Clock for Fixed` gives
that operation a meaning. A missing receiver in this direct effect
declaration defaults to shared access.

`handle` evaluates the binding expression once on entry. The nearest
binding of `Clock` supplies the receiver for the read, including reads
reached by calling `expired`. The result of a direct block is the value
of its body. The middle call therefore produces `false`. The other two
produce `true`. The early returns still leave `main`.

This example needs ordinary method dispatch. If the handler should be
able to abandon the rest of the calculation, use a suspended request,
described below.

### Check and run the example

Run the commands in this guide from the repository's `rattle/` directory.
Use a Linux x86-64 development checkout with Python 3, Bazel and a
working Rattle bootstrap compiler installed at `build/rattle`. If the
matching development artifacts are already available, skip this build.

```sh
bazel build --output_groups=default //compiler/cli/rattle:rattle.effects_dev
install -m755 bazel-bin/compiler/cli/rattle/rattle.effects_dev build/effects
bazel build --output_groups=default //compiler/cli/requests
bazel build --//bazel:rattle=//:native_effects \
    //effects //tests/native_effects/app //tests/native_effects/bench:inputs
```

The complete example is already in `tests/native_effects/scoped/clock.rt`.
For your own copy, change the path after `app=`. Keep the shell variables
for later examples. Each check needs a fresh directory under an existing
parent.

```sh
out=$(mktemp -d)
cases=tests/native_effects/scoped
check=compiler/cli/scoped/check.py
python3 -B "$check" --core --native -o "$out/clock" app="$cases/clock.rt"
"$out/clock/checked/app"
```

An exit status of zero from the executable means all three observations matched. The clock
example tests its results at runtime. Claim a result in an `ensures`
clause when callers need a proof of that result.

Omit `--native` during editing to check the theorem and typing without
linking an executable. Omit `--core` when the application needs the
standard library. The driver publishes its output only on success.

## What the checker infers

A function's *requirements* are the effect instances its caller must
supply. The checker starts with no requirements and applies three rules
until nothing changes.

1. A direct `perform` requires the instance named at the request.
2. A call adds the callee's outstanding requirements. A binding around
   that call supplies the corresponding instance locally.
3. Two uses of an instance require one binding. If either operation takes
   `&mut self`, the binding must support exclusive access.

In the clock program, `read` and `expired` need a clock. `main` needs
none from its caller. Recursive calls participate in the same calculation.
This determines which handlers to pass. It does not count requests or
prove that a particular branch runs.

The driver translates the two helpers to functions with generic handler
bounds and extra reference parameters. Look at
`$out/clock/app/src/clock.rt` to see the arguments actually checked by
Rattle. In the same crate directory, `effects.json` describes the
requirements and source sites. This is a useful way to find an
accidentally exposed dependency before changing a public signature.

### Two instances of one effect

A copy operation reads from one store and writes to another. Giving the
stores separate names lets the caller choose the two resources
independently.

```rattle
effect Store {
    fn read(&self) -> u8;
    fn put(&mut self, byte: u8);
}
instance Source: Store;
instance Destination: Store;

#[derive(Drop)]
struct Slot { byte: u8 }
handler Store for Slot {
    fn read(&self) -> u8 { self.byte }
    fn put(&mut self, byte: u8) { self.byte = byte; }
}

fn copy() {
    let byte = perform Source.read();
    perform Destination.put(byte);
}

fn main() -> u8 {
    let source = Slot { byte: 42 };
    let mut destination = Slot { byte: 0 };
    handle { copy() } with { Source => &source, Destination => &mut destination };
    if destination.byte == 42 { 0 } else { 1 }
}
```

The declarations of `Source` and `Destination` name two requirements.
Neither creates storage. `Source` only needs a shared loan.
`Destination` needs an exclusive loan. After the scope, the caller can
read the destination again. Binding both to the same slot would overlap
the loans.

An instance can also fix a type argument, as in
`instance Octet: Lookup<u8>;` for an `effect Lookup<T>`. If an operation
returns a reference borrowed from its handler, the reference still has
to fit that borrow's lifetime.

Use `Left => forward Right` when an inner scope should supply `Left`
using the enclosing binding of `Right`. The target must be compatible.
Targets are resolved outside the new group of bindings. This makes
swapping two handlers possible and still exposes conflicting loans to
Rattle.

### Callbacks capture their handlers

A logger may be local to middleware while the callback still needs a
clock. The following example uses a named function as the callback.

```rattle
effect Clock {
    fn now() -> u8;
}
effect Log {
    fn event();
}
#[derive(Clone, Copy)]
struct Fixed;
handler Clock for Fixed {
    fn now() -> u8 { 42 }
}
handler Log for Fixed {
    fn event() {}
}

fn read() -> u8 {
    perform Clock.now()
}
fn traced<F: Fn() -> u8>(action: &F) -> u8
    requires { F-Fn.pre action.now tt }
{
    perform Log.event();
    action()
}
fn run() -> u8 {
    handle { traced(&read) } with { Log => Fixed }
}
fn main() -> u8 {
    let answer = handle { run() } with { Clock => Fixed };
    if answer == 42 { 0 } else { 1 }
}
```

At `traced(&read)`, the checker builds a closure that borrows the
clock. The local handler supplies `Log`. The caller of `run` supplies
`Clock`. Installing another clock inside `traced` would leave the
existing capture unchanged. This also applies when binding a supported
named callback to a local before passing it along.

The prototype recognizes named free functions passed to explicit
generic `Fn`, `FnMut` and `FnOnce` parameters. Rattle checks the resulting
closure, its captures, preconditions and permitted operations. Inspect
`callbacks` and `applications` in the summary to see which positions
remain open. An `opaque` entry gives no information about a callback's
effects. Keep explicit callable bounds and contracts where a caller needs
them. The checker cannot infer arbitrary higher-order effect rows.

```sh
python3 -B "$check" --core -o "$out/stores" app="$cases/instances.rt"
python3 -B "$check" --core -o "$out/callback" app="$cases/higher.rt"
```

## Specify what an operation promises

Consider a tap that may observe a byte but must pass it through unchanged.
The provider publishes the following interface and two functions.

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

The client chooses a silent implementation.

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

The provider can prove `relay` without seeing `Silent`. The client can
prove the exit status is zero because the operation's postcondition
applies to every checked implementation. Changing the implementation
to return zero would fail its own proof.

Pass dependencies before their users. The last crate is the application.

```sh
python3 -B "$check" --core -o "$out/tap" \
    provider="$cases/provider.rt" app="$cases/client.rt"
```

To reuse an export, supply the dependency's name, source and summary
together. The driver recomputes the summary and rejects a stale or
modified export. Use the same backend for every crate in the invocation.
A direct export cannot stand in for a suspended one. The next command also checks a request budget.

```sh
python3 -B "$check" --core -o "$out/bounded" \
    --dep provider "$cases/provider.rt" "$out/tap/provider/effects.json" \
    --policy "$cases/observe.json" app="$cases/client.rt"
"$out/bounded/checked/app"
```

The contents of `observe.json` are

```json
{
  "root": "app::main",
  "scope": "initial",
  "limits": {"provider::Tap::observe": 1}
}
```

This policy allows at most one request for the named operation in the
initial scope rooted at `app::main`. A second silent observation can
preserve the returned byte and still violate the budget. `--policy`
requires a native verdict. A policy must name the last crate's entry
point. Check that the selected operation and scope cover what you mean
to limit. This example counts an abstract request, independent of whether
it causes a system call.

### Which annotations should stay?

* A handler binding answers who supplies an operation. Keep `requires`,
  `ensures` and cancellation clauses that specify its behavior.
* A primitive `effects` clause sets a permission ceiling. Keep public
  ceilings that clients rely on. Supplying a logger that writes to file
  descriptor 2 can still require `effects { call_on "write" 2 }` and
  unconfined access. A ceiling that allows a write does not by itself
  require the implementation to perform I/O.
* An empty ceiling `effects {}` excludes panic. A silent loop can still
  run forever. Keep a separate termination argument when you promise
  totality.
* A request budget needs its own check. Inferring a single clock
  parameter for two reads does not reduce them to one read.

For direct programs, `--infer-allowances` tries permission clauses on
eligible helpers. Simple shared method calls with scalar arguments can
retain the particular receiver and argument. Shared `Fn` calls can retain
zero or one such argument. Indirect calls can require a wider allowance
covering other operations and arguments. Review `inference.json`.
An `explicit` clause stays intact, a `candidate` must pass verification,
and `unknown` provides no purity guarantee. A destructor can require
permissions even when no request appears in the body. Keep the explicit
clause if the proposal is too broad or fails to cover cleanup.

## Let a handler stop the computation

A parser may need a byte before it can finish. When the input ends, the
caller should be able to stop the parser even if the read is several
calls deep. Declare the request with `suspend effect`. This program
also uses the direct clock after the read.

```rattle
effect Clock {
    fn now() -> u8;
}

suspend effect Input {
    fn read() -> u8;
}

#[derive(Clone, Copy)]
struct Fixed;
handler Clock for Fixed {
    fn now() -> u8 { 1 }
}

fn sum() -> u16 {
    let byte = perform Input.read();
    byte as u16 + perform Clock.now() as u16
}

fn parse() -> u16 { sum() }

fn main() -> u8 {
    let result = handle {
        handle { parse() } with { Input.read() => Some(41) }
    } with { Clock => Fixed };
    match result {
        Some(42) => 0,
        _ => 1,
    }
}
```

```sh
python3 -B "$check" --core --suspend --native \
    -o "$out/mixed" app="$cases/mixed.rt"
"$out/mixed/checked/app"
```

Here is the sequence of calls and replies.

```text
main installs Clock and Input.read
  parse
    sum
      perform Input.read()  ────►  handler replies Some(41)
      byte = 41             ◄────  next poll consumes the reply
      perform Clock.now()   ────►  Fixed returns 1
      return 42
    return 42
  handled result = Some(42)
```

At the request, the unfinished work of `sum` and `parse` is the
continuation. The checker makes those functions asynchronous and
passes an exclusive typed port for the outstanding operation. Their
locals live in pinned future frames. The clock borrow remains live across
the suspension. The handler gets the request and returns a decision.
On a later poll the child consumes the reply and continues. The handler
stays installed for further reads.

Change `Some(41)` to `None` and the handler abandons the pending work.
There is no call to the clock. The block evaluates to `None`, and this
particular test returns 1 because it expected a byte. When the scope is
disposed of, dropping the pending future runs its cleanup. Cancellation
does not in general restore the old values of borrowed variables. Write
a `canceled` clause for the facts a caller can rely on, and prove it at
the suspension points. A local reservation may need a guard whose
destructor releases it. An external payment may need reconciliation.

### Specify the work being handled

Suppose `reserve` marks a free slot and asks for approval. It keeps
the reply on success. A guard clears the slot if the handler refuses.
The caller wants to know what happens to its slot and whether the
request can be made twice.

Declare the operation as `fn ask(key: u8) -> u8 charges count;` inside
`suspend effect Reserve`. The caller supplies `count: &mut u8`. The
compiler passes that borrow through the functions that can request
`Reserve.ask`. Their contracts can mention `count`. Only the generated
request code can use it in the computation. Each publication charges
one, so Rattle must prove there is room for the increment.

```rattle
handle
    requires { slot.old ≡ 0 × count.old ≡ 0 }
    ensures { slot.new ≡ result × count.new ≡ 1 }
    canceled { slot.new ≡ 0 × count.new ≤ 1 }
{
    reserve(slot)
} with {
    Reserve.ask(_key) => answer,
}
```

These clauses describe the block being handled. Inside `ensures`,
`result` is the byte from `reserve`. The surrounding expression returns
an `Option<u8>`. A reply of `Some(42)` leaves 42 in the slot. On refusal,
the caller can use the cancellation guarantee once the pending work
has been dropped. The bound allows zero because an unpolled future
has yet to make a request. Rattle checks the body against the clauses.
A caller still needs a proof connecting the handler's decision and
the final drop to the state it observes.

### Choose the answer type

The read operation replies with a `u8`. The parser produces a `u16`.
By default the handler returns `Option<u16>`. To choose a different
answer, give both a `return` clause and a `cancel` clause. In this
example the caller wants a result and the sum of all values seen so far.

```rattle
suspend effect Stream {
    fn emit(value: u8);
    fn offset() -> u8;
}

fn produce() -> u16 {
    let first = perform Stream.offset();
    perform Stream.emit(first);
    perform Stream.emit(2);
    first as u16 + 2
}

// The handler owns the running sum. An early stop preserves the prefix.
fn collect(stop: bool) -> (Result<u16, u8>, u8) {
    let mut sum = 0u8;
    let answer = handle { produce() } with {
        Stream.emit(value) => {
            sum = sum.saturating_add(value);
            if stop { None } else { Some(()) }
        },
        Stream.offset() => Some(40),
        return output => Ok(output),
        cancel => Err(1),
    };
    (answer, sum)
}

fn main() -> u8 {
    match collect(false) {
        (Ok(42), 42) => (),
        _ => return 1,
    }
    match collect(true) {
        (Err(1), 40) => (),
        _ => return 2,
    }
    0
}
```

The first call finishes and returns `(Ok(42), 42)`. The second handler
records the first item before canceling, so it returns `(Err(1), 40)`.
All operation clauses in that block share a single exit. Where inference
needs help, use `return total: u16 -> Result<u16, u8> => Ok(total)`.
The first type names the completed value and the second names the answer
of either exit. Both exit expressions can themselves request operations
from enclosing handlers.

### Nest and forward requests

A suspension boundary handles individual operations. An operation it
does not cover can reach the enclosing scope, even another operation
of the same effect. Two nested boundaries with default exits can
therefore produce `Some(None)` when only the inner one cancels.
Canceling the outer one produces `None`.

For a per-request choice, import `resumable::Route` and write a clause
such as the following inside a suspended handler. Here `hits` is a
mutable byte reference, `stop` is a Boolean and the outer scope
provides `Lookup.get`.

```rattle
forward Lookup.get(id) => {
    if id == 1 {
        *hits = hits.saturating_add(1);
        Route::Reply(20)
    } else if stop {
        Route::Cancel
    } else {
        Route::Forward(id)
    }
},
```

`Reply` handles the request locally. `Cancel` abandons this boundary.
`Forward` sends the payload to the enclosing handler and waits for
its decision. Keep direct instance bindings and suspended operation
clauses in separate nested blocks, as in the parser.

### Require one reply or explore two choices

Use `Ask.ask(input) once k => k.resume(input)` when an operation clause
must supply one reply on normal return. The reply right has neither
`Copy` nor `Drop`. Consuming it produces a receipt for the driver.
`k.resume` does not synchronously return the result of the remaining
computation. An enclosing task can still cancel. A `once` clause cannot
also forward.

For bounded search, a single reply can carry two candidate values. The
`resumable::branches` macro runs an explicit suffix twice. In the
following fragment, `Pick.choose` returns a droppable tuple struct
`Replies(bool, bool)` and `config` is a shared Boolean reference.

```rattle
branches! {
    shared let branch: bool = perform Pick.choose();
    if *config { !branch } else { branch }
}
```

The prefix and request run once. The result is a pair of answers.
`shared` uses `Fn` access. `sequential` uses `FnMut` and the second
call can observe mutations made by the first. Shared access alone does
not rule out interior mutation. With `--suspend --infer-branches`, use
`infer let` to have the checker try shared access where possible.
Neither mode copies a suspended stack or gives two independent snapshots.
A suffix that consumes a captured linear value cannot simply run twice.

## Migrating an existing Rattle module

Start with a private helper that forwards a dependency but does not use
it directly. For example, an existing clock API might have the signature
`fn expired<C: Clock>(clock: &C, deadline: u8) -> bool`.

1. Keep a passing caller for the existing implementation. Record its
   contracts, permissions, cancellation behavior and expected results.
2. Introduce an `effect Clock` with the same methods and contracts.
   Implement it with `handler Clock for Fixed`. Keep a mutable receiver
   for operations that require exclusive access.
3. At the leaf, replace `clock.now()` with `perform Clock.now()`. Remove
   the clock argument and bound from helpers that only forward it. In
   the example the caller now writes `expired(10)`.
4. Install the clock where it is chosen. If a public API already takes
   a clock, keep that parameter and bind `Clock => clock` around the
   private call. This avoids exporting a new requirement. If you leave
   it open, inspect the generated signature and recheck downstream
   callers. Explicit permission lambdas may need parameters for the
   generated handler references.
5. Check a second implementation and a failing case. A handler that
   violates the operation contract should fail its own proof. An
   unhandled operation must still be visible to the caller. Inspect
   public signatures and rerun ownership and budget checks before
   deleting the old implementation.

An explicit trait is usually simpler for a single fixed implementation
or an API that already exposes a meaningful receiver. Existing
`handle!` macros capture a lexical suffix. Keep that spelling if the
handler must directly call a closure and use its result. The direct
`handle` form supplies receivers. The suspended form delegates control
to a polling driver. Neither is a mechanical rename of `handle!`.

## Syntax reference

Version 1 fixes the spellings and scoping rules below. Code using these
forms is the compatibility baseline for future revisions. Generated
variable names, serialized summaries, diagnostic wording and optimization
choices can change. Regenerate summaries from source when updating the
compiler.

The examples use the following forms. Here `E` is an effect, `op` an
operation and `body` a Rattle expression. A direct installation supplies
an implementation for an instance. A suspended handler supplies decisions
for individual operations.

| Form | Meaning |
|---|---|
| `effect E { fn op() -> u8; }` | Declare a direct operation. An omitted receiver means shared access. |
| `handler E for T { fn op() -> u8 { 42 } }` | Implement the operation for a Rattle type. The implementation must meet the declared contract. |
| `instance I: E;` | Name another instance with the same operation signatures. |
| `perform I.op()` | Request the operation of that instance. A call to a function that needs it carries the same requirement. |
| `handle { body } with { I => &value }` | Install a shared receiver for the duration of the body. Use `&mut value` for exclusive access. |
| `handle { body } with { I => forward J }` | Use the interpretation of `J` in the enclosing scope. |
| `suspend effect E { fn op(x: u8) -> u8; }` | Declare a request that may park its caller. |
| `handle { body } with { E.op(x) => Some(x) }` | Reply with the payload. A decision of `None` cancels this scope. |
| `E.op(x) once k => k.resume(x)` | Require the clause to use the reply right on normal return. |
| `forward E.op(x) => Route::Forward(x)` | Pass this request to the next enclosing handler. |

The same `perform` syntax works for both kinds of operation. The
declaration determines whether the call can suspend. Use `--suspend`
when either the current crate or a scoped dependency needs that support.

## Troubleshooting

| Diagnostic or symptom | What to check |
| --- | --- |
| `unhandled provider::Tap via main -> read -> provider::relay -> inspect -> Tap.observe` | Follow the path from the application to the request. Install the provider's instance around the call, or expose the requirement to a caller that can supply it. |
| `stale or altered scoped export` | Recheck the provider and pass its matching source and summary in dependency order. |
| `mutably borrowed while it is already borrowed` | Look for two bindings or callbacks capturing the same resource. Shorten a scope or supply distinct storage. |
| `a borrowed value doesn't live long enough` | A result may borrow the handler. Keep the handler alive for every use of the result. |
| `has goals` | Inspect the named obligation. `requires` concerns a call's precondition, `allowed` its permissions, `ends` its termination and `canceled` its cleanup. A failed tactic may need a stronger invariant. |
| `which may do any IO` | Check confinement separately from the permission ceiling. Choose a confined implementation where the caller must remain confined. |
| `recursive suspension through … needs indirection` | Break the recursive future layout with `boxed descend(...)` on a recursive edge or use an explicit work stack. Boxing adds storage and needs the supporting library. |
| `choose a new output directory` | Use a fresh child of the temporary directory. Failed checks publish no replacement. |

## Limits of this version

The scoped pass works on free functions in single-file crates. Direct
programs can use inline modules. Prefer qualified paths and individual
imports when crossing crates. The pass has a smaller resolver than
Rattle's. Do not rely on it to discover requests hidden in macros,
external module files, arbitrary closures or complex binding patterns.
Keep unsupported portions behind explicit Rattle interfaces.

Suspended declarations take no argument or one named payload. Use a
simple named type for the payload and reply, or omit the reply for unit.
The channel requires droppable payloads and replies. Put contracts on
the surrounding functions. The pass generates the asynchronous functions
for you. Keep the crate name `resumable` free for its channel library. Operation callbacks are synchronous. The local polling driver
expects locally serviced waits. Use an executor and the channel API for
external wakeups. `--infer-allowances` cannot be combined with
`--suspend`.

The emitted Rattle is what the compiler verifies. The direct checker
compares resolved calls against a projection of compiler IR. For
suspended calls, `frames.json` records static checks on generated
constructors, polls and finishes. A scoped native verdict also checks
call targets and argument locals against the linked program. For a generated
poll method it rebuilds the resume switch from the initial body. The
checker records the proof in `checked/Lib.antt`. These checks can catch
missing calls and incorrect resume targets.
They cannot establish the equivalence of every source program and its
translation, the order of every runtime operation or progress of an
external scheduler. Review the emitted source and the assumptions of
each contract before relying on a result.

## Further reading

* [Scoped checker and metadata](../../rattle/compiler/cli/scoped/README.md)
* [Suspension and cancellation examples](../../rattle/tests/native_effects/resumable/README.md)
* [Verification boundaries](COMPOSABLE-VERIFICATION.md)
