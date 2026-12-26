# Effect inference in the native compiler

This experiment changes the Rattle parser, type-aware contract generation and proof frontend. No source translation step is involved. To try it, start in the Rattle subdirectory of the fork with the ordinary bootstrap compiler installed at build/rattle.

```sh
bazel build //compiler/cli/rattle:rattle.effects_dev --jobs=4 --output_groups=default
install -m755 bazel-bin/compiler/cli/rattle/rattle.effects_dev build/effects
flag=--//bazel:rattle=//:native_effects
bazel build "$flag" //tests/native_effects/app //tests/native_effects/rows:inferred_rows //tests/native_effects/frames //tests/native_effects/replay //tests/native_effects/retry //tests/native_effects/capture
tests/native_effects/capture/rejections.sh
tests/native_effects/variants.sh "$flag"
```

The two stages keep the bootstrap compiler separate from the compiler used for the examples. The development executable has no compiler correctness verdict. Building new client proofs does not establish the new parser or compiler correct. In particular, changes to grammar definitions need corresponding proofs and a full bootstrap review before release.

## Read the example in dependency order

1. [requests](requests/src/lib.rt) defines an operation with a value law. The ordinary free function inspect forwards the request through its argument. Its inferred limit depends on that specific receiver and byte. It need not mention a file descriptor.
2. [adapters](adapters/src/lib.rt) supplies two implementations. Silent promises no restricted effects. Trace may write to descriptor 2. Both must return their input. The two wrappers pin these permissions independently, so a change from Silent to Trace in production has a proof cost at the call site.
3. [app](app/src/main.rt) combines the wrappers. [Guarantee](app/proofs/Guarantee.antt) checks the exported limit by definitional equality. It permits a write, without guaranteeing that one succeeds. Panic and termination are separate fields.
4. [rows](rows/src/lib.rt) exercises receiver unions, repeats, Boolean guards and a variable descriptor. Repeated permissions are idempotent. They cannot express call count, order or liveness.

The contextual words effect, handler and perform build trait, impl and method-call syntax. The supported request form is `perform receiver.operation(args)` with a named receiver. A handler is passed explicitly. Resolution follows ordinary method lookup, so perform does not by itself enforce membership in a distinct class of operations. A reply returns directly. See [continuations](CONTINUATIONS.md) for the additional work needed to capture a caller.

## Lexically delimited capture

[The capture example](capture/src/main.rt) imports the [handle! macro](../../effects/src/lib.rt) from //effects. It consumes the leading request and binds the remaining tokens as a closure. Normal closure inference selects the captured variables. Each handler signature restricts what can be done with the closure. The macro accepts a named handler, a method with positional arguments, and a typed reply binding. Nest another block to delimit a second request. Return and ? inside a suffix return from the closure. Break and continue cannot target a surrounding loop outside the closure. A move capture can transfer ownership even when the handler cancels.

The executable tests ownership, shared and exclusive re-entry, nested delimiters and cancellation. The rejection script checks that calling a one-shot continuation twice, silently losing it, and promising shared access to an exclusive update fail. The runtime checks of returned values are separate from the proof of safety. The macro has no inference rule for its whole block yet, so give that function an explicit limit in an opted-in crate.

## Authoring contracts

* Without `#![infer_effects]`, omitted limits retain their old meaning.
* With the mark, omission on eligible free functions asks the compiler for a candidate. Ordinary requires and ensures survive. Async functions, methods, foreign declarations, assembly, certain marks, and custom contracts retain existing rules. Interfaces without bodies still need their own promises.
* Write `effects {}` to pin an empty allowance, `effects { call_on "write" 2 }` for a constant or an explicit lambda for a dependent allowance. Empty excludes chargeable operations. Ordinary state changes can still occur.
* An explicit limit wins over the default. Keep one at a boundary where widening would break a security or compatibility promise. Inference alone can move with the implementation.

The generator in compiler/types/src/effects.rt inspects a restricted fragment. It recognizes some direct calls through a unique generic bound, simple IO forwarding, quiet expressions and Boolean branches. It does not solve arbitrary call graphs or infer principal polymorphic rows. An unsupported eligible body fails synthesis. A proposed bound for an operator, shadowed name or destructor still needs an ordinary proof. The frontend builds an AnTT limited_to term and follows the existing contract machinery. This design removes duplicated spelling while retaining a check on the generated candidate.

## Proof boundary

An abstract operation's result law and permission projection are independently useful. A client can prove its property once relative to both. Each implementation must meet the law and discharge its own concrete bound. At composition the caller must show the instantiated permission fits its budget. A concrete root limit keeps that last proof from becoming vacuous. A broader inferred limit can still pass if nobody pins the boundary.

A source theorem, a checked executable verdict, and a proof of the modified compiler are different claims. The prototype leaves the machine model and runtime unchanged. Trust in the compiler's reading of the new syntax remains an additional assumption. A production implementation should prove the new parser productions and the correspondence between source bounds, generated statements and exported descriptions, then reproduce the compiler verification and bootstrap checks. OS behavior and foreign implementations remain subject to their existing assumptions.
