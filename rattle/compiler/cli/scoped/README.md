# Scoped calls

Run from `rattle/` with the matching `build/effects` development compiler and
`//tests/native_effects/bench:inputs` built using `--//bazel:rattle=//:native_effects`.
Each invocation takes a new output directory. Dependencies come first.

```sh
cases=tests/native_effects/scoped
python3 -B compiler/cli/scoped/check.py --core -o checked-clock app=$cases/clock.rt
python3 -B compiler/cli/scoped/check.py --core -o checked-client \
    provider=$cases/provider.rt app=$cases/client.rt
bash "$cases/check.sh"
```

The driver elaborates each source once and passes its summary to later crates.
It preserves sibling AnTT proof and spec trees for a conventional crate with
a root under `src/`. With no proofs directory it uses the core automatic tactic.
The normal path checks each theorem and typing. For a linked executable use
`--policy tests/native_effects/scoped/observe.json` on the client command after
building the native verdict dependencies and request extractor. A failed check
publishes no directory. Inspect generated Rattle in each crate's `src/` and the
outstanding row and operation offsets in `effects.json`.

Open `routes.json` to trace a direct handler argument. Each entry records its
source offset, requested key and receiver variable observed in generated
Rattle. Frames run from the innermost handler to the function parameters.
Each binding gives the key, optional forwarding target and optional local.
A forwarding target starts its search one frame out, so two keys can swap
handlers. The `--native` and `--policy` paths check each lookup by reduction
in `checked/Lib.antt` as `lexical_receiver_N`, using the zero-based entry
index. Operations take their receiver first. Ordinary calls take hidden
arguments at the end, so a negative slot counts from the right.

For a direct parameter or a local installation, `linked_receiver_N`
compares the same lookup with the origin of the corresponding operand
in the linked function. The checker numbers calls in structured traversal
order. It follows plain local edges, forgets overwritten locals and resets
at control boundaries. It also visits loop bodies. Each iteration can
make a request, so a static site count gives no dynamic bound.

For an installation, `binding_byte` locates the generated identifier in
the UTF-8 file. The extractor reads its declaration and local index from
the compiler’s typed body. The trace stops at that local, so two borrows
of the same value still identify different installations.
`installed_receiver_N` checks for a single static definition in the trace
and checks that it precedes the use in traversal order. Rattle checks
initialization and ownership along actual paths.

For a direct callback adapter, `captured_receiver_N` checks the named
closure constructor in the parent and follows the corresponding field
through the adapter to its target argument. This covers generated single-call
`Fn`, `FnMut` and `FnOnce` adapters. For `FnOnce` the adapter takes
the closure by value. A callback moved into a coroutine still has
separate lexical and linked checks.
The frontend still identifies sites, spells their keys and collects frames.

The [body check](bodycheck.py) walks the original free functions and their
emitted counterparts in declaration order. It reconstructs the permitted
changes to operations, calls, callback adapters and handle blocks without
using the emitter’s edit list. Every other body token must still match.
For example, swapping two results or changing the argument to an operation
fails even if all the same handlers receive calls in the same order.
The check shares the lexer and scope analysis with the frontend and runs
before the coroutine pass. It does not prove the semantics of raw Rattle
or validate a later rewrite by the suspension backend.

## What is inferred

A request contributes one effect instance. Every direct call contributes its
callee's requirements except those supplied locally. A mutable operation needs
an exclusive handler, and exclusive access subsumes shared access. Starting
from empty requirements, each pass only adds instances or upgrades access.
There are at most two such changes per function and instance, even on a cycle.
The innermost binding wins. A handler expression is evaluated once on entry.
Use `Clock => &clock` to borrow or `Store => &mut store` for exclusive access.
Use `instance Source: Store;` to distinguish two stores.

The compiler checks the resulting generic trait bounds, operation contracts,
ordinary permissions, moves and borrows. The source translation and its name
resolution are trusted. A verdict concerns the generated program. Inspecting
or running `lower.py` alone never constitutes a proof.

Before checking MIR, [a receiver audit](receivers.py) walks the original
scope intervals again. It derives the smallest receiver requirements by
propagating requests and imported requirements back to callers. Local
installations stop propagation. Each receiver needs a shared borrow until
some reachable request requires exclusive access. A recursive cycle alone
cannot justify adding a receiver. The audit compares the initializer tokens and the ordered
handler uses in emitted direct code. This catches a callback that captures
the wrong same-typed port even when the projected MIR exposes only its
callee. Forwarding walks out of the entire installing scope, so a sibling
cannot capture the forwarded operation. The audit shares the lexer, name
resolution, site list and inferred signatures. It runs before the coroutine
transform in a mixed program. It does not check every expression or prove
the native layout of closure fields.

## Scope

This optional stage operates on free functions in single-file crates, including inline modules.
Use qualified dependency paths. It does not have the native resolver's view of
macros, external module files, destructuring patterns or closure parameters. Simple let bindings and function arguments mask free function names. The prototype
does not infer arbitrary higher-order rows. Explicit Rattle permission clauses
on functions that acquire extra parameters must account for those parameters.
The development compiler itself has no release verification verdict.

## Passing a function to middleware

In [higher.rt](../../../tests/native_effects/scoped/higher.rt) the function
`traced` calls a callback and logs an event. Its generic `F: Fn() -> u8` bound
keeps the callback's permissions open. The caller writes `traced(&read)`.
The elaborator supplies a closure capturing the clock required by `read`.
The enclosing block handles logging, leaving just the clock to the caller.
The type checker still has to approve the closure's captures and bounds.

This rule covers statically named free functions with simple parameter types
passed to explicit generic callable parameters. It captures the interpretation
at the argument site. A wrapper cannot rebind the closure's captured handlers.
`effects.json` lists callable parameters separately from direct requirements.
Use one qualified import per item when writing `use provider::inspect as go;`.
The checked driver constructs metadata from the source on every invocation.
Treat raw `--dep` files passed to the development printer as trusted source.

## Nested requests

In `perform Fee.add(perform Fee.add(x))`, the inner request supplies the
outer payload. The coroutine backend evaluates that payload into a typed
local before borrowing the outer port and its counter. The first borrow
ends when the inner request returns. If the handler cancels it, the outer
request never starts. A suspending helper used as a payload follows the
same rule. Both awaits retain their original source spans.

## A direct handler across a suspension

The `--suspend` backend accepts direct handlers as well. Install the two kinds
in separate scopes. For example, [mixed.rt](../../../tests/native_effects/scoped/mixed.rt)
requests a byte, then inspects a clock after the enclosing function resumes.

```sh
python3 -B compiler/cli/scoped/check.py --core --suspend --native \
    -o checked-mixed app=tests/native_effects/scoped/mixed.rt
checked-mixed/checked/app
```

The first pass supplies the clock as a borrowed parameter. The second makes
the request and its callers suspend on a typed port. Rattle checks that the
borrow remains valid across the await. Direct and suspended requirements
have separate sections in the exported summary. Use one backend for all
sources in an invocation. The driver reserves `resumable` for the channel
library and rejects conflicting crate names.

The [mixed example with local scopes](../../../tests/native_effects/scoped/mixed_ordinary.rt)
also calls a direct helper before and after the suspended block. The driver
relocates those argument tokens across the suspension edits. It records
both offsets when a binding moves. `direct_binding_byte` gives the offset
before suspension and `binding_byte` gives its final position. The driver
checks five ordinary uses against linked operands in this example. Three
uses captured inside suspended code require separate checks.

With `--suspend`, open `suspensions.json` to find the call that introduced
a port. Each crate lists its operations and the declarations behind their
instance names. Each function lists its calls, nested scopes and exits.
The character and UTF-8 byte offsets refer to the suspension pass input,
after direct handler expansion and any branch inference. The driver
rebuilds this inventory from the supplied crate sources in dependency
order and compares the emitted text with the staged file. The inventory
doesn't describe ordinary awaits or prove where the compiler stores a
local in the linked frame.

In each crate’s `frames.json`, `delimiters` connects a handler’s source
offset to its async block constructor and the function that calls it.
For example, in `resumable/nested.rt`, `test` constructs the outer block.
Its poll function constructs the inner block, where `combine` runs.
Swapping the two await spans would preserve their enclosing function
and still put them in the wrong blocks. The driver checks the constructor
chain against the active handlers at each site. A partial handler’s
own await belongs to the parent block. To distinguish sibling handlers,
the driver checks the typed constructor call’s parent and exact UTF-8
span against the generated `async` block. Rebuild the request extractor
to supply these `creation` rows. The compiler’s macro trace supplies the
original span when a macro expands the surrounding item. At an ordinary
closure, the driver checks which closure expression encloses the block
before macro tracing. The constructor caller must be that closure’s
`Fn`, `FnMut` or `FnOnce` method. The `closure_owner` row records the
definition’s native byte range and method identities. Rebuild the extractor
to supply this row too. The chain stops at `closure_boundary` because a
closure can escape, run repeatedly or be called under a different handler.

The native verdict checks an independent handler inside a closure from
the closure method that splits the channel. For example, two closures
can install different answers to the same operation. Calling them in
reverse order or calling one twice leaves both channel proofs unchanged.
A closure nested in another handler can borrow ordinary state and
install its own handlers. The checker starts that closure with no
known channels. It proves that each send operand comes from its
own local installer.

A `move || async move { perform E.get() }` closure can transfer an
outer port to a future. For this form the checker requires one direct
`FnOnce` call in the enclosing poll. It matches both expressions by
their byte ranges. The linked proof follows the actual receiver argument
into the closure, the resulting fields into the future constructor,
and the send operand back to the original channel split. An indirect
call or an untraceable capture fails certification.

[The polling example](../../../tests/native_effects/correspondence/moved_poll.rt)
compares dropping the future with awaiting it immediately inside a handler.

```rust
(move || async move { perform E.get() })().await
```

The outer await drives the child. The native proof checks the closure
result goes into the same slot that the parent polls and finishes at the
typed resume label. The example adds a request counter and a mandatory
reply. It proves the result is `Some` and the counter is exactly one.
Dropping the future before polling it gives a verified upper bound of one.
The executable checks the exact reply of 42 and observes zero requests
when the future is dropped. Other user-written waits remain unsupported.
[Run the test](../../../tests/native_effects/correspondence/moved_poll.py)
to check that a zero budget or the wrong child poll fails verification.

In `routes.json`, `suspension: true` marks a port use. Its source offset
refers to the input of the suspension pass. Before checking routes, the
driver reads the suspended declarations again, including the payload,
reply and counter of each instance. It checks imported rows in the
producer’s argument order against the supplied summaries. This catches
a missing charge even if the lowered signature and every call agree on
the same omission. The driver checks the channel
split, borrowed port, handler clause and forwarding destination. For a
relay the lookup starts outside the forwarding scope. AnTT checks each
projected lookup.

For a use marked `parameter_use`, the native proof also checks which
incoming argument supplied the port. For example, the first two
requests in `collect` in the resumable instances example have identical
types. The first must use debit and the second credit. The driver
selects calls in evaluation order. Each `port_operand_N` equation
follows a call operand back through the initial poll's field loads to
the constructor argument. An elided forwarder uses its argument directly.
Inside a handler, `channel_pair_N` follows the port through the
captured fields of its async blocks. It checks that the call argument
and the handler come from the same channel split. `channel_input_N`
checks a port borrowed from an enclosing function, including a relay's
parent. These are static checks on the initial poll body. They do not
establish the contents of fields on later polls.

`--native` asks for a linked executable and rejects conditional verdicts.
`--policy` additionally checks request costs. It always requires a native
verdict. Neither option proves the Python translation correct.

## Which annotations can go away?

Consider [identity](../../../tests/native_effects/scoped/annotations.rt).
Its empty permission ceiling lets a caller prove panic freedom. Change the
caller to promise termination too and the call leaves a progress goal.
A computation can loop forever without performing any operation.

| Information available | What follows | What still needs evidence |
|---|---|---|
| Direct requests and calls | Which handlers to pass and how to borrow them | Contracts on each implementation |
| A named callback | Which handlers its closure captures | The middleware's callable bound and permission ceiling |
| An empty primitive ceiling | Panic exclusion | Progress and the returned value |
| Permission to write | An upper bound on permitted writes | Whether the implementation needs unconfined access |
| An operation signature | The response type | Domain invariants and request counts |

The empty body of `permitted` illustrates the fourth row. Its contract allows a
write and a confined caller can still use it. Adding `#[unconfined]` makes
that same call fail. Inferring the attribute from the permission would
therefore break an existing client. The scoped suite checks both versions.

Use `--infer-allowances` for a direct program to try a primitive ceiling on
simple helpers. In [dispatch](../../../tests/native_effects/inference/provider.rt),
the audit handler has two methods. Only `record(value)` is called. The
proposal uses the actual handler and value, plus the permissions for
`first(value)` and `second(value)`. The [client](../../../tests/native_effects/inference/client.rt)
installs a silent handler. Its explicit ceiling still needs both callbacks
because either branch can run. Calling `reset` would require an additional
permission. Changing only the guard's destructor to allow panic also fails
the proof even though the source contains no explicit call to `drop`.

This projection handles direct shared methods with scalar parameter
arguments and shared `Fn` calls with zero or one such argument. For
indirect calls the proposal can cover every method and argument on the
required local handlers. Inspect `inference.json`. A `candidate` records
the generated clause. An `explicit` contract remains intact. An `unknown`
entry leaves the decision to native Rattle and makes no claim of purity.
The checker prints the proposed clause and original body location before
checking. A failed proof stops publication.

## Borrowing from a generic handler

In [generic.rt](../../../tests/native_effects/scoped/generic.rt),
`instance Octet: Lookup<u8>;` selects the type of value supplied by the
table. The declaration contributes a `Lookup<u8>` bound to callers that
need the instance. Its type arguments travel in the crate summary. This
prototype accepts primitive type arguments whose names are stable across
crates. `inspect` borrows from the sole input added by elaboration. Rattle
checks how long that borrow may live. A function that constructs the table
locally cannot return a static reference to its entry.

In [pair.rt](../../../tests/native_effects/scoped/pair.rt) the middleware
compares two callback results. A [separate client](../../../tests/native_effects/scoped/compare.rt)
uses the same function to compare two different sources and to compare one
source with itself. A local handler supplies tracing. The two shared reads
of the same source need only one binding. A missing binding reports the
source line and column of the original request, including when the request
is inside another crate. The `reasons` table in `effects.json` records one
witness path per requirement with offsets into the original source text.

The callback translation specializes named function arguments at the point
of use. Rattle checks their ordinary callable contracts. This leaves open
general inference of row variables on arbitrary trait methods and closures.

[Logging](../../../tests/native_effects/scoped/log.rt) illustrates how
permission flows through a handler. Both boundaries call `event()`.
Installing `Silent` permits the quiet boundary to prove `effects {}`.
Installing `Stderr` adds a write on descriptor 2. Even an outer silent
handler cannot hide that write when the inner handler services the request.
The native test checks the byte and the descriptor. Changing the quiet
boundary to use the writing handler fails its proof.

[The counter](../../../tests/native_effects/scoped/install.rt) installs a
mutable handler that borrows a local variable. The two calls to `tick` in
the outer scope share the same counter. A nested handler temporarily uses
another variable. The executable checks the final values and that each
initializer ran exactly once.

## Calls through a cycle

[The recursive provider](../../../tests/native_effects/scoped/recur.rt)
uses two operations. A read needs a shared handler and increment needs
exclusive access. `odd` acquires the exclusive requirement by calling
`even`, even though it has no increment of its own. Both functions export
the same pair of requirements. The [client](../../../tests/native_effects/scoped/recur_client.rt)
supplies them once and defines how the depth decreases through a trait.
The example exercises finite inputs. Inference terminates on the call graph
independently of whether the user program terminates.

[The shadowing case](../../../tests/native_effects/scoped/shadow.rt) defines
a top-level `read` that needs input. The local closure and the callable
argument named `read` refer to different values. Neither asks for input.

## Inspecting a separate export

The proof driver always starts with fresh summaries. To inspect the direct
translation alone, supply the dependency name, its source and the exact
summary file in dependency order. Use an empty working directory for output.

```sh
dir=tests/native_effects/scoped
cli=compiler/cli/scoped/lower.py
out=$(mktemp -d)
python3 -B "$cli" --crate provider "$dir/provider.rt" \
    --summary "$out/provider.json" -o "$out/provider.rt"
python3 -B "$cli" --dep provider "$dir/provider.rt" "$out/provider.json" \
    "$dir/client.rt" -o "$out/client.rt"
```

Both the direct and suspension CLIs recompute the canonical summary and compare it with the
file. The source digest includes operation contracts, so a contract edit
invalidates the file even when all names and types are unchanged. This
checks consistency with the supplied source. It does not authenticate
the source, the external proof tree or compiled objects. The in-process
Python constructor accepts trusted summaries. Use the proof driver for
program checks.

## Comparing direct requests with MIR

Build `//compiler/cli/requests` before using the direct proof driver.
Each crate in a successful direct check now contains `resolved.json`.
For example, the provider's `inspect` function has one ordinary argument
and one handler. The request for `provider::Tap::observe` must use parameter
1, counting from zero. `relay` must pass its own parameter 1 to `inspect`.

The driver reads the compiler's MIR projection with the same source and
interfaces as the proof. It compares the trait identifier and method slot
across crates, checks the order of added parameters, and compares static
counts grouped by caller, operation and forwarded parameter. It follows
copies and reborrows inside a straight-line body. A direct call to an
implementation method is matched through its trait entry. For a request
policy the driver reuses the projections from the policy run and compares
the selected slots with the published receipt.

A null parameter in `resolved.json` means the source supplies a handler
locally. The count comparison groups these values together. The native
lookup equations distinguish them by declaration and local index. The independent lexical
[route audit](../../../tests/native_effects/semantics/README.md) checks
nearest bindings on a smaller subset. The MIR comparison covers direct
free functions. It does not relate closure bodies or suspension frames
to source, establish control-flow equivalence, or prove a dynamic bound.
Instance type arguments and source offsets in the report are source
metadata. A mismatched projection stops publication of the whole bundle.

Run `python3 -B tests/native_effects/scoped/mir.py` from `rattle/` to test
the comparison. The compiler accepts a redirected call between two handlers
of the same trait. The comparison rejects it because the original source
requested the other instance.

## Forwarding to an outer instance

[Two counters](../../../tests/native_effects/scoped/forward.rt) illustrate
the distinction between installing a new handler and passing a request to
one already in scope.

```rattle
fn reverse() -> (u8, u8) {
    handle { pair() } with { Left => forward Right, Right => forward Left }
}
```

Each target refers to the enclosing scope. The first binding cannot change
the meaning of the second. The two arguments passed to `pair` are reversed
and the caller's own bindings stay in place. The MIR report records the
permutation as `[1, 0]`. A helper without a local binding acquires the
forwarded requirement in its own row.

Forwarding requires the same effect and instance type arguments. It
preserves exclusive access. Forwarding both counters to one variable
would require two overlapping mutable borrows during `pair`. Rattle
rejects the call. A shared read can use the same receiver twice.

## Same name, different operation

In [modules.rt](../../../tests/native_effects/scoped/modules.rt), both
`a` and `b` declare a generic `Source` effect with an operation called
`read`. Each uses a local instance called `Here`. A third module imports
the two helpers under different names. Its inferred requirements keep
both `crate::a::Here` and `crate::b::Here`.

[The client](../../../tests/native_effects/scoped/modules_client.rt) imports
the instances as `Left` and `Right`. Both handlers use the same concrete
type. One read returns 41 and the other returns 42. The names in the client
can change without changing the identities of the traits or method slots.

Use one qualified import per declaration. Inline modules can refer to
siblings through `crate::`. The exported instance labels identify required
bindings. They do not grant access to a handler or bypass trait visibility.
An instance import disappears during translation. A trait or function
import remains subject to Rattle's ordinary checks. Public re-exports of
erased instance labels and multi-file scoped modules are unsupported.

## Calling a generic callback

The [middleware](../../../tests/native_effects/scoped/middleware.rt)
chooses a callback by consulting a gate. The [caller](../../../tests/native_effects/scoped/tails.rt)
supplies two generic functions. Each returns its argument and records a
hit. The caller supplies logging locally. Its own caller supplies the two
hit counters. Rattle infers the type of the generic argument at the call
site, so a type name private to the callback definition cannot leak into
the generated closure signature.

In `effects.json`, `callbacks` lists the open positions and their callable
bounds. Each entry in `applications` instantiates those positions at a call.

* `parameter` passes through a callable parameter of the enclosing function.
* `function` supplies a named function. Its residual map lists the instances
  that still need a binding after interpreting the local handlers.
* `opaque` leaves an expression such as a local closure to Rattle. It does
  not certify any bound on that callback.

Two reads can share a receiver. In [exclusive.rt](../../../tests/native_effects/scoped/exclusive.rt)
the two callbacks borrow different counters mutably. Passing the same
callback twice would capture two overlapping exclusive loans. Ordinary
Rattle borrow checking rejects the call before it can mutate either counter.
The compiler checks the callable preconditions even when both residual maps
are empty. Captures are lexical. A handler installed inside the middleware
does not rebind a previously captured function.

## Inspecting a suspended call

Run the checker with `--suspend` and open the caller's `frames.json`.
Each suspended function has a constructor, a poll method and a finish
method. The report gives their native identifiers and the argument
positions of the generated ports. For each enclosing function, the
checker compares the expected calls with the compiler's MIR projection.
In [mixed.rt](../../../tests/native_effects/scoped/mixed.rt), returning
41 in place of the input request leaves the result unchanged. It removes
the request future and its poll and finish calls, so the check fails.

The comparison groups nested futures and closures under their enclosing
function. It counts static sites. It cannot detect every permutation of
same-typed ports or prove which path runs, how often it runs, or which
values survive suspension. Keep manual uses of the channel operations
outside translated functions. Extra calls to those runtime methods
count as unexpected sites.

## Checking an exported dependency

A provider can ship its source and the `effects.json` from an earlier
check. To check a client against that exact export, run from `rattle/`

```sh
dir=tests/native_effects/scoped
python3 -B compiler/cli/scoped/check.py --core \
    provider="$dir/provider.rt" -o /tmp/provider
python3 -B compiler/cli/scoped/check.py --core \
    --dep provider "$dir/provider.rt" /tmp/provider/provider/effects.json \
    app="$dir/client.rt" --policy "$dir/observe.json" -o /tmp/client
```

Use fresh output paths. Repeat `--dep` in dependency order. The checker
recomputes the canonical export from each source before it uses the
export to resolve calls in the next crate. An unhandled requirement
reports the provider location and the path from the client. An edited
export stops the build before native checking.

The generated handler arguments carry those requirements into Rattle's
interfaces, typing, proofs and the request checker. The driver compares
the resulting MIR and policy selectors before publishing. Native Rattle
still reads ordinary Rattle interfaces. It never trusts a supplied JSON
file as a proof or accepts it in place of dependency source.

## Binding a callback before installing a handler

In [aliases.rt](../../../tests/native_effects/scoped/aliases.rt),
`let a = first;` binds a computation that reads `Local`. The adapter
borrows its handler at this binding. A later `handle` around the call
to `pair::equal` changes the meaning of new requests for `Local`.
It cannot change the reference already captured by `a`.

An application in `effects.json` shows the substitution for each
callback position. Its `required` field combines the callee's own row
and the callback captures. A repeated parameter contributes one open
variable. Two uses of the same instance contribute one requirement,
exclusive if either use needs exclusive access. Rattle still checks
whether those loans can coexist. An opaque argument stays listed even
when the other lists are empty. The checker compares each substitution
with the inferred caller requirements.

In `resolved.json`, `callbacks` lists the actual closure methods in
source order and the named functions they call. This detects a changed
callee. The MIR projection lacks the captured fields, so it cannot by
itself detect two references swapped inside a closure.
