# From a stored coroutine to a linked program

A caller can borrow a port, pass it to another crate and wait for a reply.
After lowering, two references with different lifetimes can have identical
machine types. Checking the generated executable cannot distinguish those
lifetimes. Checking the source alone cannot tell us which method the
executable selects. This test compares the same typed body with both sides.

## Run the cross-crate example

Run from `rattle/` with the compiler and checked core available. The
compiler contract check also uses the front-end logic and contracts for
the compiler's body and MIR dependencies. The compiler interfaces must
match `build/effects`. Pass `--headers DIR` to use a flat directory of
matching `base`, `types` and `mir` interfaces and code generation interfaces.
Set `TYPED_QUOTE` to select an already built quotation reader.

```sh
bazel build //tests/native_effects/continuations/erasure/quote:typed_body_quote
b=$(mktemp -d)/program
python3 -B compiler/cli/scoped/check.py --core --suspend --native -o "$b" \
    input=tests/native_effects/resumable/input.rt \
    app=tests/native_effects/resumable/handled.rt
python3 -B tests/native_effects/continuations/erasure/bundle.py "$b" --kernels
"$b/checked/app"
```

The client handles a byte read with 41. The provider adds one. The client
exits successfully only for `Some(42)`. The bundle includes two generic
requests in the runtime, the provider's `parse` and the caller's handler
block. The test requires the new verdict to produce exactly the original
executable bytes. It does not execute arbitrary bundles.

## What is checked

1. [The bundle reader](bundle.py) checks the emitted source digest and
   preceding import summaries. It collects fresh compiler facts for each
   crate, including the runtime. The creator census, parameter and cleanup
   ranges, variables, fields, shared slots, flags and complete await rows
   must agree with the recorded frame projections.
2. [The compiler check](quote/lang_link.py) reconstructs the stored bodies
   and the compiler environment. It checks typed equality before erasure,
   method slots and full lowering, including the labels used by dispatch.
3. [The linked check](correspondence.py) uses the same quotation with
   module paths adjusted for the application verdict. It locates the
   frame and the entire method sequence, verifies poll local types and
   checks entry, restoration, dispatch and cancellation. The two checks
   share the compiler's definitions of source names.
4. [FromStored](FromStored.antt) proves how a successful placement and
   verified program combine with the compiler equalities. Each generated
   `checked_` statement specializes this implication to one stored body.
   [StorageLink](StorageLink.antt) also derives method placement from the
   compiler's lowering contract when subsequent output only grows and
   the producing crate is in the verified program.

`--kernels` rechecks both sets of statements. The compiler and application
are separate AnTT projects. They check the two sides of the implication
separately. The Python driver supplies the matching quotation and module
renaming. The proof still relies on the front end, extraction of bodies
and headers, reconstruction of backing arrays and the finite item
environment. This test starts from scoped output and does not prove the
scoped source transformation or execution of the selected arms. A form
outside the reader's [supported fragment](quote/README.md) fails the test.
An ordinary native verdict alone does not imply that this test ran.
