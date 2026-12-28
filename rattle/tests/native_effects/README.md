# Effect inference in the native compiler

This experiment changes the Rattle parser, type-aware contract generation and proof frontend. No source translation step is involved. To try it, start in the Rattle subdirectory of the fork with the ordinary bootstrap compiler installed at build/rattle.

```sh
bazel build //compiler/cli/rattle:rattle.effects_dev --jobs=4 --output_groups=default
install -m755 bazel-bin/compiler/cli/rattle/rattle.effects_dev build/effects
flag=--//bazel:rattle=//:native_effects
bazel build "$flag" //tests/native_effects/app //tests/native_effects/rows:inferred_rows //tests/native_effects/callbacks //tests/native_effects/exclusions //tests/native_effects/frames //tests/native_effects/reservations //tests/native_effects/replay //tests/native_effects/retry //tests/native_effects/capture
tests/native_effects/capture/rejections.sh
tests/native_effects/variants.sh "$flag"
```

The two stages keep the bootstrap compiler separate from the compiler used for the examples. The development executable has no compiler correctness verdict. Building new client proofs does not establish the new parser or compiler correct. In particular, changes to grammar definitions need corresponding proofs and a full bootstrap review before release.

## Read the example in dependency order

1. [requests](requests/src/lib.rt) defines an operation with a value law. The ordinary free function inspect forwards the request through its argument. Its inferred limit depends on that specific receiver and byte. It need not mention a file descriptor.
2. [adapters](adapters/src/lib.rt) supplies two implementations. Silent promises no restricted effects. Trace may write to descriptor 2. Both must return their input. The two wrappers pin these permissions independently, so a change from Silent to Trace in production has a proof cost at the call site.
3. [app](app/src/main.rt) combines the wrappers. [Guarantee](app/proofs/Guarantee.antt) checks the exported limit by definitional equality. It permits a write, without guaranteeing that one succeeds. Panic and termination are separate fields.
4. [rows](rows/src/lib.rt) exercises receiver unions, repeats, Boolean guards and a variable descriptor. Repeated permissions are idempotent. They cannot express call count, order or liveness.
5. [callbacks](callbacks/src/lib.rt) projects the allowances of shared `Fn`, exclusive `FnMut` and owned `FnOnce` parameters. [Mutation tests](callbacks/variants.sh) run in the direct mode described in variants.sh.
6. [exclusions](exclusions/src/lib.rt) checks no-panic limits separately from conditional termination. A write can meet a no-panic limit. An arbitrary callback requires a premise.

The contextual words effect, handler and perform build trait, impl and method-call syntax. The supported request form is `perform receiver.operation(args)` with a named receiver. A handler is passed explicitly. Resolution follows ordinary method lookup, so perform does not by itself enforce membership in a distinct class of operations. A reply returns directly. See [continuations](CONTINUATIONS.md) for the additional work needed to capture a caller.

## Lexically delimited capture

[The capture example](capture/src/main.rt) imports the [handle! macro](../../effects/src/lib.rt) from //effects. It consumes the leading request and binds the remaining tokens as a closure. Normal closure inference selects the captured variables. Each handler signature restricts what can be done with the closure. The macro accepts a named handler, a method with positional arguments, and a typed reply binding. Nest another block to delimit a second request. Return and ? inside a suffix return from the closure. Break and continue cannot target a surrounding loop outside the closure. A move capture can transfer ownership even when the handler cancels.

The executable tests ownership, shared and exclusive re-entry, nested delimiters and cancellation. The rejection script checks that calling a one-shot continuation twice, silently losing it, and promising shared access to an exclusive update fail. The runtime checks of returned values are separate from the proof of safety. The macro has no inference rule for its whole block yet, so pin a limit explicitly when a client needs one.

## Authoring contracts

* The compiler tries inference on ordinary functions and inherent methods. The resolver’s existing `claims_to_be_library` check identifies the reserved runtime crates whose low-level proofs rely on the original contracts. The old `#![infer_effects]` mark is accepted for compatibility and has no effect.
* Ordinary requires and ensures survive. In a crate with inherited total or never-panics guarantees the pass only tries functions with a postcondition. Explicit function marks, async functions, trait methods, foreign declarations, assembly and custom contracts retain existing rules. Interfaces without bodies still need their own promises.
* Write `effects {}` to pin an empty allowance, `effects { call_on "write" 2 }` for a constant or an explicit lambda for a dependent allowance. Empty excludes chargeable operations. Ordinary state changes can still occur.
* An explicit limit wins over the default. Keep one at a boundary where widening would break a security or compatibility promise. Inference alone can move with the implementation.

The generator in compiler/types/src/effects.rt inspects a restricted fragment. It recognizes some direct calls through a unique generic bound, simple IO forwarding, quiet expressions and Boolean branches. It does not solve arbitrary call graphs or infer principal polymorphic rows. If any reachable expression is unsupported, the whole proposal is discarded and the existing default applies. A direct Boolean equality in requires can exclude one branch from the proposal. The body proof still checks the entire conditional. The ordinary empty-limit path requires scalar or reference inputs. For helpers with postconditions, two additional paths handle whole-value construction and integer calculations. Moving an owned value to a local can invoke a destructor at scope exit. A failed proof never triggers fallback. A proposed bound for an operator, shadowed name or destructor still needs an ordinary proof. The frontend builds an AnTT limited_to term and follows the existing contract machinery. This design removes duplicated spelling while retaining a check on the generated candidate.

See [scoped callback inference](../../../docs/effect-design/evidence/scoped.md) for higher-ranked callbacks, consuming trait methods, private loans and library benchmarks. Run `bash tests/native_effects/scopes/variants.sh` with the same direct-mode environment as the callback tests.

[Explicit suspension forwarding](../../../docs/effect-design/evidence/forwarding.md) composes consuming frames across crates. Run `bash tests/native_effects/forwarding/variants.sh` for the protocol and `bash tests/native_effects/guards/variants.sh` for ordered cancellation IO.

[R5 settlement](../../../docs/effect-design/evidence/settlement.md) applies consuming handoffs to order-wide quotas, cancellation and reconciliation. Run `bash tests/native_effects/settlement/variants.sh` for the order and worker proofs.

## Composition checks

Build the extractor with the development compiler before switching to native artifacts. Run the composition suite after the build has finished, since Bazel can refresh external logic links while direct checks are running.

~~~sh
bazel build --jobs=3 --output_groups=default //compiler/cli/rattle:rattle.effects_dev //compiler/cli/requests
install -m755 bazel-bin/compiler/cli/rattle/rattle.effects_dev build/effects
bazel build --jobs=4 --//bazel:rattle=//:native_effects //tests/native_effects/app //tests/native_effects/lifecycle
bash tests/native_effects/check-composition.sh
~~~

The suite includes [reviewed source policies](../../compiler/cli/requests/README.md#build-from-a-policy), [generated frames](generated_frames), [open rows](polymorphic), [a mutex history](history) and [the lifecycle application](lifecycle/src/main.rt). Pass the log directory printed by [compare.sh](../../../docs/effect-design/evidence/compare.sh) to include the separately compiled service span consumer.

## Automatic permission proofs

The retry target checks a changing mutable receiver with only the default tactic in Lib.antt. The last group in variants.sh checks shared receivers, a guarded read and a callback with a fixed receiver. The negative cases demand a failure at the specific call when the program changes the operation, reads at zero or enables a callback in a silent client.

For a call through a generic bound the proof generator recognizes a method allowance missing its final argument under `at_some`, optionally guarded by `only_if (Lift ...)`. It suggests the actual argument and uses `grind_qf` for the guard. The generated term must still prove `DoesNoMore`, including any applicable panic condition. Other shapes use the ordinary proof path. Explicit proofs remain available.

## Proof boundary

An abstract operation's result law and permission projection are independently useful. A client can prove its property once relative to both. Each implementation must meet the law and discharge its own concrete bound. At composition the caller must show the instantiated permission fits its budget. A concrete root limit keeps that last proof from becoming vacuous. A broader inferred limit can still pass if nobody pins the boundary.

A source theorem, a checked executable verdict, and a proof of the modified compiler are different claims. The prototype leaves the machine model and runtime unchanged. Trust in the compiler's reading of the new syntax remains an additional assumption. A production implementation should prove the new parser productions and the correspondence between source bounds, generated statements and exported descriptions, then reproduce the compiler verification and bootstrap checks. OS behavior and foreign implementations remain subject to their existing assumptions.

## Whole-value construction and integer calculations

[Reservations](reservations/src/lib.rt) checks a linear generic request returned in a struct and a small arithmetic helper. Its clients pin the empty allowance. Cancellation returns the original request and preserves the spent count. The example models local state only. A caller can supply a new count, so this is no persistent retry guarantee.

For the construction rule, the only statement must be a returned struct literal. Each input must appear once, directly or inside a single Some. None may initialize other fields. These names suggest a candidate. The verifier still checks the actual callee when a function shadows Some. All projections, updates and calls outside this fragment retain their existing rules.

The integer rule tracks named integer parameters and new unannotated locals without shadowing. It visits both arms of a value conditional. Field accesses, calls, arbitrary constants and non-integer parameters are excluded. An explicit specification still wins. A failed proof of a candidate is an error.

Run [the two-library comparison](../../../docs/effect-design/evidence/compare.sh) after building with the native compiler. It tests the explicit control and inferred variants, including separately compiled clients.
