# Rattle experiments with algebraic effects

This fork of [Anthropic’s Rattle](https://github.com/anthropics/rattle) explores a question about verified systems programming. Can a library describe the operations it needs in its own vocabulary, while a caller still proves which system calls the executable may make?

The experiment lives in the Rattle compiler. It adds operation declarations, explicit handlers and inferred effect limits. It uses the existing AnTT proof machinery to check those limits. There is no source translation step.

> [!WARNING]
> This is a research prototype. Rattle has not been security audited. Do not use it for deployment or to verify untrusted code.

## One operation, two implementations

The [request library](rattle/tests/native_effects/requests/src/lib.rt) asks to observe a byte. The operation must return that same byte.

```rattle
#![infer_effects]

pub effect Tap {
    fn observe(&self, byte: u8) -> u8
        ensures { result ≡ byte };
}

pub fn inspect<H: Tap>(tap: &H, byte: u8) -> u8
    ensures { result ≡ byte }
{
    perform tap.observe(byte)
}
```

The compiler infers that `inspect` needs the permissions of the chosen handler’s `observe` operation on that byte. The request library never mentions Linux.

The [adapter library](rattle/tests/native_effects/adapters/src/lib.rt) supplies two handlers. Both must prove the return law.

| Handler | Written limit | What a caller can rely on |
| --- | --- | --- |
| `Silent` | `effects {}` | No restricted operations. Ordinary memory changes are still possible. |
| `Trace` | `effects { call_on "write" 2 }` | Writes may target standard error. The limit says nothing about how many writes succeed. |

The production wrapper promises an empty allowance. Replacing its silent handler with the tracing handler fails a permission proof. Making the silent handler return zero fails a different proof, the operation’s return law. Both changes are [regression tests](rattle/tests/native_effects/variants.sh).

## When to write a limit

Use `#![infer_effects]` once per crate to infer omitted limits on eligible free functions. Existing crates keep their defaults. Ordinary preconditions and postconditions still apply. See [the examples](rattle/tests/native_effects/rows/src/lib.rt) for conditional permissions, repeated requests and descriptor forwarding.

Write a limit when a change in permissions should break the build. An inferred contract can broaden with its implementation. A caller with a fixed budget can catch that change even when the library still verifies on its own.

[The inference pass](rattle/compiler/types/src/effects.rt) handles a small fragment of Rattle. It proposes bounds for simple forwarding, expression sequences and Boolean branches. Unsupported eligible bodies require explicit limits. Methods, async functions and custom contracts have separate rules.

## What is verified?

The [example program](rattle/tests/native_effects/app/src/main.rt) calls both handlers. Its [guarantee proof](rattle/tests/native_effects/app/proofs/Guarantee.antt) pins the entry point’s allowance to writes on descriptor 2. The executable verdict passed on x86-64 Linux. In one run the program wrote `R` to standard error and exited successfully.

Rattle checks program obligations over MIR. Its backend connects those proofs to executable bytes under the [upstream assumptions](rattle/docs/THREAT_MODEL.md). The source-to-MIR translation is trusted. An executable verdict does not prove the modified compiler correct.

A second [executable example](rattle/tests/native_effects/retry/src/main.rt) bounds the number of attempts and stops at the first success. Its explicit loop issues a fresh request on each attempt. The [loop invariant](rattle/tests/native_effects/retry/proofs/Invariants.antt) accounts for each call, a property that an effect set alone cannot express.

## Capturing the rest of a block

The [effects library](rattle/effects/src/lib.rt) exports a native Rattle macro. Its first statement names a request. The compiler captures the remaining statements as a move closure and passes it as the final argument to the handler.

```rattle
handle! {
    let reply: bool = perform h.feed();
    let previous = *slot;
    *slot = reply;
    previous
}
```

In [the executable](rattle/tests/native_effects/capture/src/main.rt), the handler supplies true, then false. The second invocation sees the first write. The handler's bound determines how it may use the captured state.

| Bound on the continuation | Example |
| --- | --- |
| `FnOnce` without `Drop` or `Copy` | Consume the continuation on a returning path and invert the answer |
| `FnOnce + Drop` | Cancel by dropping the frame, or invoke it once |
| `FnMut + Drop` | Reuse an exclusive loan sequentially |
| `Fn + Drop` | Explore two replies with a shared configuration |

These examples also require `Unconditional`, which permits invoking the closure without a precondition. The bounds control access. They do not promise that outputs are deterministic or that each branch sees the same snapshot.

## Current scope

Effect declarations use trait machinery, handlers use implementations, and `perform` uses method resolution. The caller supplies the handler explicitly. Ordinary requests return directly. The explicit handle! form captures one lexical suffix. It cannot suspend through arbitrary callers or discover handlers implicitly. A [hand-written replay example](rattle/tests/native_effects/replay/src/lib.rt) proves repeated use of a shared input with a fresh exclusive output borrow on each call. The [continuation study](rattle/tests/native_effects/CONTINUATIONS.md) describes what would need to change in lowering, ownership and cancellation.

## Try it

Follow [the build instructions and example walkthrough](rattle/tests/native_effects/README.md). Keep a bootstrap compiler in `rattle/build/rattle`. The experimental compiler goes in `rattle/build/effects`.

The [original project overview](UPSTREAM.md), [language guide](rattle/README.md), [AnTT documentation](antt/README.md) and [x86 model](x86-model/README.md) describe the underlying system. See [LICENSE](LICENSE) and [NOTICE](NOTICE) for licensing and attribution.
