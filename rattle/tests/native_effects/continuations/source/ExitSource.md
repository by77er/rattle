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
The two forms are `return n => n, cancel => K` and
`return n: u16 -> bool => n == K, cancel => B`, where K is a decimal
byte literal and B is a Boolean literal. The operation returns
`Some(byte)` or `None`. One scope handles one call. The witness fixes
the formatting, the binder name and the absence of a runtime counter.

Run `python3 -B tests/native_effects/continuations/source/exits.py` from
`rattle/` with the same tools as the [inventory](coverage/README.md),
plus `build/antt` and `build/cargo/release/antt-core` (overrides
`ANTT` and `ANTT_CORE`). The script checks local MIR, asks both kernels
to replay the quotations and observations, and requires twelve altered
claims to fail elaboration. The [results](exit-evidence.txt) include
the selected statement hashes.

| Witness | Reply | Exit expression applied | Modeled main status |
| --- | --- | --- | --- |
| Kept | 41 | retain 42 | 0 |
| Refused | none | fallback 42 | 0 |
| Predicate | 255 | 256 == 42 | 1 |
| Recovered | none | fallback true | 0 |

The first two cases show why an exit status alone cannot certify the
trace. These observations concern the one-shot semantics. Connecting
the new exit branches to linked MIR execution remains open. The
grammar also leaves out nested handlers, calls in exits and arbitrary
expressions. The Python reader proposes witnesses. Checking their
indices in AnTT is essential for the text equality guarantee.
