# Scoped calls

Run from `rattle/` with the matching `build/effects` development compiler and
`//tests/native_effects/bench:inputs` built using `--//bazel:rattle=//:native_effects`.
Each invocation takes a new output directory. Dependencies come first.

```sh
cases=tests/native_effects/scoped
python3 -B compiler/cli/scoped/check.py --core -o checked-clock app=$cases/clock.rt
python3 -B compiler/cli/scoped/check.py --core -o checked-client \
    provider=$cases/provider.rt app=$cases/client.rt
bash "$cases/check.sh"
```

The driver elaborates each source once and passes its summary to later crates.
It preserves sibling AnTT proof and spec trees for a conventional crate with
a root under `src/`. With no proofs directory it uses the core automatic tactic.
The normal path checks each theorem and typing. For a linked executable use
`--policy tests/native_effects/scoped/observe.json` on the client command after
building the native verdict dependencies and request extractor. A failed check
publishes no directory. Inspect generated Rattle in each crate's `src/` and the
outstanding row and operation offsets in `effects.json`.

## What is inferred

A request contributes one effect instance. Every direct call contributes its
callee's requirements except those supplied locally. A mutable operation needs
an exclusive handler, and exclusive access subsumes shared access. Starting
from empty requirements, each pass only adds instances or upgrades access.
There are at most two such changes per function and instance, even on a cycle.
The innermost binding wins. A handler expression is evaluated once on entry.
Use `Clock => &clock` to borrow or `Store => &mut store` for exclusive access.
Use `instance Source: Store;` to distinguish two stores.

The compiler checks the resulting generic trait bounds, operation contracts,
ordinary permissions, moves and borrows. The source translation and its name
resolution are trusted. A verdict concerns the generated program. Inspecting
or running `lower.py` alone never constitutes a proof.

## Scope

This optional stage operates on top-level direct calls in single-file crates.
Use qualified dependency paths. It does not have the native resolver's view of
macros, modules, local aliases, or shadowed function names. The prototype
does not infer arbitrary higher-order rows. Explicit Rattle permission clauses
on functions that acquire extra parameters must account for those parameters.
The development compiler itself has no release verification verdict.

## Passing a function to middleware

In [higher.rt](../../../tests/native_effects/scoped/higher.rt) the function
`traced` calls a callback and logs an event. Its generic `F: Fn() -> u8` bound
keeps the callback's permissions open. The caller writes `traced(&read)`.
The elaborator supplies a closure capturing the clock required by `read`.
The enclosing block handles logging, leaving just the clock to the caller.
The type checker still has to approve the closure's captures and bounds.

This rule covers statically named free functions with simple parameter types
passed to explicit generic callable parameters. It captures the interpretation
at the argument site. A wrapper cannot rebind the closure's captured handlers.
`effects.json` lists callable parameters separately from direct requirements.
Use one qualified import per item when writing `use provider::inspect as go;`.
The checked driver constructs metadata from the source on every invocation.
Treat raw `--dep` files passed to the development printer as trusted source.
