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

The quoted functions can take lifetime arguments and call written
functions with concrete type arguments across crate boundaries. The reader
also looks up generated closure and coroutine items local to the function.
It handles named types, references, tuples, safe function types, a few
scalars, direct impl witnesses and built-in markers.
For `parse`, the quotation retains the outlives bound between the mutable
borrow and the channel lifetime. Marker witnesses stay in the source type
table even though they need no MIR term. The method table only covers the
quoted witnesses. There is no intrinsic expansion. Unsupported forms such
as indirect calls and type parameters on the quoted function are rejected.

## Checking how the compiler reads the body

A lifetime can change without changing a single MIR term. To test the
quotation before erasure, run the following with existing front-end
contracts and checked logic under `bazel-bin`.

```sh
python3 -B tests/native_effects/continuations/erasure/quote/compiler_link.py --negative
```

The fixtures include `tick`, `choose`, the generated `input::parse` and
the async block in its `handled.rt` caller. The caller captures the channel
borrow in a closure field and awaits the imported provider. The nested
handler fixture adds three coroutines. The two async blocks await one child
each. The body of `combine` awaits three requests that share storage. Its
quote retains the distinct cancellation paths and which variables each
suspension keeps.

This checks one temporary crate against the compiler's body, types, limits
and base contracts. It takes the definitions of `listing`, `numbering` and
`typed_coroutine_with` from `compiler/lower/specs/Lowers.antt` along with
their source dependencies. For each coroutine, `stored.py` packs the reader's
facts into the compiler's storage representation with the original type
indices. AnTT checks the storage, frame plan and kept variables. The proof
`link_<creator>` then checks that `typed_coroutine_with` with no spare terms
produces the same typed body as the separate renderer. Changing an inferred
lifetime in that renderer still allows lowering but fails this equality.

The check starts at the emitted facts. It trusts the reader and the
reconstruction of the backing arrays for names and slices. It uses a
restricted `Known` with the recorded language items and marker information.
It does not prove that this record equals the compiler session's entire
item environment. The compiler interprets names through an opaque
`text_of`, so this test quotes names as `text_of (codes "name")`. The
standalone lowering and placement checks use literal names. These checks
do not establish a verified path from source text to the final program.
