# Checking the frame emitter

At `b206d8f48`, the lowerer passes a restart label and its borrowed list of
live variables together as a [FrameSite](../../../../../compiler/lower/src/emitter/frame.rt).
The contract of `at_await` ties both fields to the same typed await. The
proofs of `resume_at` and `suspend_at` still target the existing restore
and save equations. The proof of `drop_body` uses the label from the same
site whose variables `cancel` restores. The initial site has label zero
and keeps the parameters.

These commands target the frame emitter and its callees. The quick trial
checks obligations while editing. It does not produce a theorem.

```sh
# From rattle/
export RATTLE_DEV_STATE=$(mktemp -d)
bazel run --jobs=1 //compiler/lower:lower.dev -- --only emitter-frame- --no-callees
bazel run --jobs=1 //compiler/lower:lower.dev -- --only emitter-frame-
```

## Theorem and typing

Use a development compiler in `build/effects`. The dependency interfaces,
contracts, their auxiliary files and the checked front-end logic must all
match that compiler. The first command prepares these inputs. The query
reads the build graph without executing the proof actions. Use the same
Bazel configuration for both commands.

```sh
suite=tests/native_effects/continuations/async/emitter
out=$(mktemp -d)
bazel build --jobs=1 --//bazel:rattle=//:native_effects //compiler/lower:lower.dev
bazel aquery --//bazel:rattle=//:native_effects --output=jsonproto \
    'mnemonic("Rattle(Contracts|Theorem|Typing)", //compiler/lower:lower)' > "$out/actions.json"
python3 -B "$suite/verify.py" "$out/actions.json" "$out/proof"
ANTT=build/antt ANTT_CORE=build/cargo/release/antt-core \
    python3 -B "$suite/recheck.py" "$out/proof"
```

`verify.py` runs the three commands from the local query with the specified
compiler and thread count, redirecting outputs to a fresh directory.
It adds `--only emitter-frame-` to the theorem command. The typing step
uses that theorem, including the actual MIR, and the transitive dependency
contracts. To avoid rebuilding shared inputs, `--overlay DIRECTORY` lets
a private tree supply files at the same paths relative to `bazel-bin`.
Each command is recorded in the output directory. The Bazel actions use
`--untracked`, so keep the checkout and dependency artifacts unchanged
through verification.

`recheck.py` loads the front-end logic, dependency contracts and all three
fresh proof caches in order. It checks both kernels and asks for the
statement hashes and assumptions of the six edited functions, the crate
link theorem and the typing table proof. The kernels allow the standard
native extensions for naturals, characters and strings. The library
declares choice and excluded middle. The script checks that none of the
selected statements depends on those axioms.

This check covers the selected procedures of the lowerer under their
contracts. It does not establish the whole compiler's correctness, verify
the machine code of the development compiler or replace the clean
bootstrap and release checks.

## Recorded run

The [focused run](lower-b206d8f48.txt) checked the lowerer tree
`233fda6b76a496479ec028feb0761df382813dec` from `b206d8f48`. Each step
used two threads. The output directory was empty at the start. The
compiler was the pre-edit development binary. Its library and compiler
dependency interfaces came from different compiler versions in the
shared build tree. To avoid overwriting other builds, the run regenerated
the compiler interfaces and missing `foreign` contracts in a private
directory with the same development binary. It reused the matching
front-end logic, standard library and remaining dependency contracts.

| Step | Elapsed | Result |
| --- | ---: | --- |
| Lowerer contracts | 39.42 s | Passed |
| Emitter theorem with callees | 327.29 s | Passed |
| MIR typing | 14.78 s | Passed |

The recorded byte lengths and SHA-256 digests identify this run's proof
files. The script also checks that the kernel inputs contain separate
theorems for `at_await`, `resume_at`, `suspend_at`, `suspend`, `cancel`
and `drop_body`. The [runtime controls](../README.md) use the compiler
built with the changed emitter.

The [independent replay](kernels-b206d8f48.txt) passed both kernels on
630,134 items in 247.46 seconds with two threads and a 7 GiB process
limit. All eight selected statements reported no axioms. Their hashes
identify the statements. Each procedure theorem still takes the
contract premises of the procedures it uses.
