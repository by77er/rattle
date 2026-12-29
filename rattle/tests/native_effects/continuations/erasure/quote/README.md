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

The quoted functions can take lifetime and type arguments with direct
`Drop` bounds. They can call written functions with type arguments across
crate boundaries. The reader
also looks up generated closure and coroutine items local to the function.
It handles named types, references, tuples, safe function types, a few
scalars, direct impl witnesses and built-in markers.
For `parse`, the quotation retains the outlives bound between the mutable
borrow and the channel lifetime. Marker witnesses stay in the source type
table even though they need no MIR term. The method table only covers the
quoted witnesses. There is no intrinsic expansion. Unsupported forms such
as indirect calls, const parameters and higher-ranked bounds are rejected.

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

The reservation fixture checks `reserve`, `classify` and the three handler
blocks in `transaction`, `admission` and `mandatory`. It exercises writes
through a guard's fields and a `u32` result. The library adds `Port::request`
and `Port::request_counted`. Each takes two inherited type parameters and
their `Drop` witnesses. Canceling before the first poll must drop the
unpublished argument, so both quotations include a separate initial
cancellation path.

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

## Checking language items and method dispatch

Run the following with matching compiler contracts and interfaces. If
`base.rti`, `types.rti`, `mir.rti` and their `.rtc` files are in a separate
directory, pass that directory with `--headers`.

```sh
python3 -B tests/native_effects/continuations/erasure/quote/lang_link.py --negative
```

Pass `--kernels` to recheck the typed body, language item, method slot and
state machine equalities plus the generic storage lemmas in both AnTT
kernels. Set `ANTT_CORE` if the checker lives outside
`build/cargo/release/antt-core`.

The reader reports which trait each impl implements, the declared
method names in order and each impl's set of members. The check uses this
information to construct a finite `Known`. For each declared slot it derives
the candidate member with the compiler's `child_id` and tests membership.
An absent member selects the trait default.

For all fourteen bodies AnTT checks the language items computed by
`Lang.lang_of`, the answer for every declared method slot of each quoted
impl and the complete result of `Lowers.coroutine_lowering` against the
standalone renderer. The negative test puts `finish` in the renderer's
`poll` slot and requires the slot equality to fail. This still relies on
the extracted headers and covers only the items visible to these bodies.
