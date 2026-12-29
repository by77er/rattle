# Typed coroutine quotation

Run from the Rattle workspace.

```sh
bazel build //tests/native_effects/continuations/erasure/quote:typed_body_quote
python3 -B tests/native_effects/continuations/erasure/quote/verify.py
```

The check uses `build/antt` and the core interfaces under `bazel-bin`.
`TYPED_QUOTE` can select a separately built reader. The test quotes
`correspondence/loans.rt`, checks that declarative lowering returns a state
machine for each body and rejects a field that names a nonexistent variable.

The ordinary prover quotes MIR after erasure. By that stage differently
borrowed types can share a term. This reader uses `Session.try_typed_bodies`
and `RangedCoroutine` to retain the distinctions, including borrow access,
typed places, site names, suspension witnesses and both cancellation paths.
It emits an intermediate listing for `render.py`. Its source table order
follows `compiler/lower/specs/Order.antt` for the supported fragment, with
terms needed for erasure first and unused terms in their original order.
The result contains `Syntax.Coroutine` and `Erasure.LangItems` definitions
which the companion can lower and compare to the linked program.

This prototype covers core-only, monomorphic functions like `tick` and
`choose`. It supports simple named types, references, a few scalars, direct
impl witnesses and nullary calls to written functions. It only supplies
method entries for those witnesses. There is no intrinsic expansion. It
rejects unsupported forms such as indirect calls and type parameters.

The quotation remains a proposed input to the checked lowering. Even equality
to every linked method cannot establish which of two erased lifetimes was
written. Closing that gap needs a checked relation to the elaborated body,
including the type table numbering in `Lowers.typed_coroutine_with`. That
function takes generated compiler contract types outside the standalone
specification modules used here.
