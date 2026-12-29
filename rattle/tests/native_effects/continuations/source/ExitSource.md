# Returning or canceling a local reader

The [provider](../../resumable/input.rt) reads a byte and adds one in
`u16`. In the [client](../../resumable/handled.rt), a handler can decide
what the caller sees on refusal. For example, with this replacement
for the binding, even a caller expecting a Boolean can use the parser.

```rust
let result = handle { input::parse() } with {
    input::Input.read() => None, return n: u16 -> bool => n == 42, cancel => true,
};
```

The caller sees `true` without a reply. The parser never adds one.
[ExitRun.checked](ExitRun.antt) proves that one request is charged
in either case. On success the trace publishes and replies with the
original byte. On refusal it publishes and cancels. The proof uses
[one-shot preservation](OneShot.antt) and covers all replies from
0 through 255 as well as refusal.

[ExitSource.Pair](ExitSource.antt) relates the provider and caller to
their local translations. Its indices include all four texts, both
inventories and both exit expressions' source and output byte ranges.
The supported arms are
`return n => n, cancel => K`,
`return n => n.saturating_add(J), cancel => K`, and
`return n: u16 -> bool => n == K, cancel => B`, where J and K are
decimal byte literals and B is a Boolean literal. The parser returns
at most 256, so the addition in `u16` cannot saturate. The
`incremented` lemma checks this for all reply bytes and addends. The operation returns
`Some(byte)` or `None`. One scope handles one call. The witness fixes
the formatting, the binder name and the absence of a runtime counter.

Run `python3 -B tests/native_effects/continuations/source/exits.py` from
`rattle/` with the same tools as the [inventory](coverage/README.md),
plus `build/antt` and `build/cargo/release/antt-core` (overrides
`ANTT` and `ANTT_CORE`). The script checks local MIR, asks both kernels
to replay the quotations and observations, and requires thirteen altered
claims to fail elaboration. The [results](exit-evidence.txt) include
the selected statement hashes.

| Witness | Reply | Exit expression applied | Modeled main status |
| --- | --- | --- | --- |
| Kept | 41 | retain 42 | 0 |
| Increment | 41 | 42.saturating_add(1) | 0 |
| Refused | none | fallback 42 | 0 |
| Predicate | 255 | 256 == 42 | 1 |
| Recovered | none | fallback true | 0 |

## Linking an exit to the machine history

Kept and Refused both return status zero. They even compile to
**byte-for-byte identical executables**. Keep the Refused application
theorem, types and MIR fixed, but supply Kept's scoped witness. The
linked checker rejects just the trace comparison. It expected a reply
of 41 and found cancellation. The native result could not tell those
cases apart.

[ExitThread](ExitThread.antt.in) checks each crate's complete inventory
and compares the lowered typed bodies with the functions in the native
verdict. It checks the selected dictionary and reader publication,
replays calls and memory operations, then constructs a machine execution
from the program's initial state to the status predicted by the
one-shot computation. [ExitHistory](ExitHistory.antt) scans the call
stack of *that execution*. It requires exactly one dispatch inside a
parser invocation and decodes the adapter's result. For a reply it
checks that the parser returns the word one greater than the byte.
For a refusal it checks that the parser propagates the unit error.
The observed events must agree with the source and charge one request.

With `build/effects`, the checked core library, Linux logic and the
[typed body extractor](../erasure/quote/) available, run from `rattle/`

```sh
work=$(mktemp -d)
python3 -Bu tests/native_effects/continuations/source/exit_link.py "$work/run" --mutations
```

Set `TYPED_QUOTE` to select the extractor executable. Use `--case Predicate`
to check a single example. Add `--kernels` for separate rechecks of the
large linked caches. The [linked results](exit-link-evidence.txt)
record the native checks and controls separately from the smaller
source kernel replay above.

These are witnesses for four executions with particular allocation
choices. They leave other legal schedules and allocations open. The
proof does not establish general frontend correctness. The harness
reads the scoped units, checks that their emitted bytes are the files
used for quotation and compilation, and supplies typed bodies. The
kernel checks the quotation indices and the bodies' lowering against
the linked program. The grammar still leaves out nested handlers,
calls in exits and arbitrary expressions.
