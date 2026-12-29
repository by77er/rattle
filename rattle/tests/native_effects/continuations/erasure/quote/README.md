# Typed coroutine quotation

Run from the Rattle workspace.

```sh
bazel build //tests/native_effects/continuations/erasure/quote:typed_body_quote
python3 -B tests/native_effects/continuations/erasure/quote/verify.py
```

The check uses `build/antt`, `build/effects` and the core interfaces under `bazel-bin`.
`TYPED_QUOTE` can select a separately built reader. The test quotes
`correspondence/loans.rt` and the generated `parse` coroutine from
`resumable/input.rt`, using a fresh interface for the resumable library.
It checks that declarative lowering returns a state machine for each body
and rejects a field that names a nonexistent variable.

The ordinary prover quotes MIR after erasure. By that stage differently
borrowed types can share a term. This reader uses `Session.try_typed_bodies`
and `RangedCoroutine` to retain the distinctions, including borrow access,
typed places, site names, suspension witnesses and both cancellation paths.
It emits an intermediate listing for `render.py`. Its source table order
follows `compiler/lower/specs/Order.antt` for the supported fragment, with
terms needed for erasure first and unused terms in their original order.
The result contains `Syntax.Coroutine` and `Erasure.LangItems` definitions
which the companion can lower and compare to the linked program.

The supported functions can take lifetime arguments and call written
functions across crate boundaries. The reader handles simple named types,
references, a few scalars, direct impl witnesses and built-in `Copy` markers.
For `parse`, the quotation retains the outlives bound between the mutable
borrow and the channel lifetime. Marker witnesses stay in the source type
table even though they need no MIR term. The method table only covers the
quoted witnesses. There is no intrinsic expansion. Unsupported forms such
as indirect calls and type parameters are rejected.

The quotation remains a proposed input to the checked lowering. Even equality
to every linked method cannot establish which of two erased lifetimes was
written. Closing that gap needs a checked relation to the elaborated body,
including the type table numbering in `Lowers.typed_coroutine_with`. That
function takes generated compiler contract types outside the standalone
specification modules used here.
