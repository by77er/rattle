# P1 coverage of scoped source

**The frontend accepts more programs than the checked source grammars
can express.** The [matrix](MATRIX.md) records 33 syntax families.
Of 81 tested combinations of clients and lowering modes, 77 reached
MIR and four met a documented local-backend restriction. These are
coverage witnesses for prioritizing P1, not a percentage of language
constructs proved sound.

Two probes track where the proof readers stop accepting valid programs.

* **literal** changes the unused result of `get_zero` in
  [nested.rt](../nested.rt) from 0 to 2. **sum** uses `1u8 + 1u8`.
  **method** uses `1u8.saturating_add(1)`. Direct MIR accepts all three.
  The [quotation parser](../check.py) accepts the literal and the sum
  and rejects the method call.
* **transformed** adds `return n => n, cancel => 0` to the
  [cross-crate reader](../../../resumable/handled.rt) and tests the
  transformed value directly. **predicate** compares a parsed 256
  with 42 and returns a Boolean. **increment** changes the return
  expression to `n.saturating_add(1)`. **multiply** changes it to
  `n.saturating_mul(2)`. Both backends reach MIR on all four. The
  [local exit reader](../exits.py) accepts the first three and rejects
  the multiplication.

## Reading the matrix

D is the direct translator. I adds permission candidates. A is the
combined coroutine backend. B replaces explicit branch modes with
`infer` and runs the actual MIR probes. L uses local one-shot actions.
The `where` case moves the bound on `T` in [offers.rt](offers.rt) to
a where clause. Input links point to the original files before each
of these in-memory edits.

Each row identifies the closest evidence for **that example**.

* **Direct** uses [Projection.Complete](../Projection.antt) and
  [DirectRun.same_trace](../DirectRun.antt) for ordered, shared byte
  readers, earlier helpers and nested single installations.
* **Named** checks [the two named slots](../Named.antt), including
  parameter permissions, receiver order and the read followed by a write.
  See [the copy example](../README.md#copying-between-named-instances).
* **Swap** checks [simultaneous forwarding](../Swap.md) and all twelve
  receiver operands against both texts. Two starting states exercise
  distinct and repeated replies.
* **Reader** uses [StackSource.Pair](../StackSource.antt) and
  [OneShotRead.checked](../OneShotRead.antt) for the specific local
  reader ABI, including nested overrides and a counted variant.
  [Preservation](../Preservation.md) states the extra machine premises.
* **Exit** checks [both translations and their pure exits](../ExitSource.md)
  against exact texts and inventories, plus the local one-shot result,
  trace and charge. See the [linked results](../ExitSource.md) for
  schedule coverage on each client.
* **Cache** checks a particular forwarding grammar and three decisions
  against a [local machine execution](../forward/README.md).
* **Freight** checks [both source texts](../FreightGrammar.antt),
  [abstract orders](../mixed/README.md) for all byte quantities and
  [a linked run](../freight.md) for three quantities.
* **Contract** covers [receipt ownership](../../mandatory/README.md)
  or [a moved child poll](../../../correspondence/moved_poll.py) in
  selected programs. The scoped translation itself remains open.
* **Open** means this audit found no applicable proof of translation
  from the original source through the linked invocation. Some rows
  have separate ownership, routing, application or model results.

## What to generalize first

1. **Expressions, typed arguments and exits.** Cover the method calls
   above, ordinary control flow, nested payloads, general answer changes
   and both exit environments. [quantity.rt](quantity.rt) exposed a
   real evaluation-order problem. The coroutine emitter used to borrow
   the outer port before evaluating a second request on the same port.
   After `e5837ade6`, both generated programs pass the native verdict
   and their executables record payload digits 12. A count of two by
   itself would miss reversed order.
2. **Receiver and callback binding.** Carry nominal instances, alias
   resolution, simultaneous forwarding, mutable borrows and closure
   capture through the same typed syntax. Check bindings at capture
   and invocation separately. [opaque.rt](opaque.rt) has no inferred
   concrete callback row. [offers.rt](offers.rt) makes a direct call
   inside a synchronous operation clause.
3. **Suspended control and storage.** Connect partial handlers,
   forwarding, typed answer transforms and cancellation to the actual
   poll and cleanup labels. Then cover recursion through indirection,
   moved futures and replay modes. A parked request must retain its
   receiver, outstanding charge and live resources through every cut.

## Run and review changes

From `rattle/` with `build/effects` and matching core and standard library
interfaces built, run

```sh
dir=tests/native_effects/continuations/source/coverage
python3 -B "$dir/inventory.py"
```

The script reads solved direct rows, callback substitutions, suspension
plans, scopes, exits and replay selections. It checks generated MIR for
the last crate and builds interfaces in dependency order for providers.
The Python driver also rebuilds coroutine source inventories. It checks
proof declaration names for drift without running their kernels.
This samples syntax recognized by the scoped passes. Native Rattle
expressions and macros copied through these passes are an open set.
No claim of exhaustive acceptance or verification follows from sampling.

[The snapshot](snapshot.json) binds the normalized AST of each scoped
Python module and hashes the inputs, generated files and plan snapshots.
A change anywhere in these modules asks for review, including a change
that leaves the fixtures unchanged. The controls remove a frontend
module, corrupt an input, output and plan digest, lose an exit request,
and point to a missing proof. Both translators must also reject
[an attempted suspension inside an operation clause](../clause/README.md).
After reviewing a change, add or adjust witnesses and proof references,
run `inventory.py --write`, inspect the diff and run the default check
again.

To repeat the [native probe](evidence.txt) with the checked resumable
library from a fresh scoped bundle, run

```sh
work=$(mktemp -d)
python3 -B compiler/cli/scoped/check.py --core --suspend --native \
    app=tests/native_effects/resumable/gates.rt -o "$work/bundle"
python3 -B "$dir/quantity.py" "$work/bundle/resumable/resumable"
```

Set `RATTLE` to override the compiler. The probe checks each translated
application theorem and rejects conditional verdicts. The two binaries
check the order at run time. It does not prove general evaluation order
or recheck the linked verdict independently in both kernels.
