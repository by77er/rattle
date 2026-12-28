# Checking composable effects

The [project tracker](../../EFFECTS.md) separates examples, model theorems
and release requirements. This page records what a passing check covers.

## Boundaries

| Stage | Checked evidence | Remaining trust or limitation |
|---|---|---|
| Reference machine | Fixed workloads compare traces and answers. Native probes compare answers and a bounded suspension trace. | The Python interpreter and workload mapping are handwritten. Matching answers cannot distinguish silent requests. |
| AnTT | The [semantics suite](../../rattle/tests/native_effects/semantics/README.md) checks trees, costs and binding selection, including deliberately false statements. | The mathematical models have restricted control flow. The checker uses the standard natural-number extension. |
| Source | A separate auditor reconstructs direct calls, hidden arguments and lexical bindings on a subset of examples. | Tokenization, identification of scope boundaries and extraction of proof inputs are trusted. No full correspondence proof covers the translation, suspension, or generated source locations. |
| Elaboration | The [driver](../../rattle/compiler/cli/scoped/check.py) checks dependencies in order and generates summaries from the supplied sources in a fresh directory. | The direct driver checks operation and forwarding counts against a MIR projection. The driver and source CLIs recompute imported exports before use. An in-process caller must supply trusted inputs. The Python passes do not use Rattle's full name resolver. |
| Rattle | Theorem and typing check contracts, permissions and ownership on emitted programs. Negative cases check the reported obligation. | They cannot detect a mistranslation to a different valid program. Automatic tactics may fail to discharge true statements. |
| Suspension | Native examples exercise cancellation, transfer, wakeups and closure reuse through pinned futures. | The [frame audit](../../rattle/compiler/cli/scoped/frames.py) checks static constructor, poll and finish sites per enclosing function. It cannot distinguish permutations of ports of the same type or prove frame layout, lifetime correspondence or scheduler progress. |
| Accounting | A native request policy checks a cross-crate Tap client, including a second silent request. Checkout checks helper expansion separately. | Neither the checkout expansion nor the abstract accounting model is a whole-executable cost theorem for arbitrary suspended tasks. |
| Native execution | The scoped driver requires a successful executable verdict and rejects a conditional artifact. The harness also checks observed results. | The development compiler and installed logic inputs are prebuilt. A sample execution is finite. |
| Measurements | The [pinned comparisons](evidence/composable/README.md) distinguish checked consumers from timing builds and upstream smoke tests. | Process timings include startup. OS mappings omit allocator activity within a mapping. A separate calibrated allocator probe counts user-space calls on both variants. |

## Changes to trusted components

Relative to `49d9e3b59`, this work adds Python translation, test and
measurement tools, a Rattle library, clients and AnTT models. The native
compiler, existing program logic and kernels are unchanged in the prototype.
No new axiom is required by the new model or the checked executable examples.
The translation expands the trusted path from original source to the program
checked by Rattle. The original source is therefore a separate review target.

From the repository root inspect the actual change list and any new proof
assumptions when updating this record.

```sh
git diff --name-status 49d9e3b59 HEAD -- antt rattle/logic rattle/compiler
git diff -U0 49d9e3b59 HEAD -- '*.rt' '*.antt' | grep -E '^\+.*\b(axiom|admit|unsafe)\b'
```

The second command is a search aid. An empty result does not establish
soundness. Review new dependencies and generated obligations too.

## Running a release candidate

Run from `rattle/` on a Linux worker provisioned for the
[bootstrap](../../rattle/bootstrap/verify-fork.sh) and
[both kernel checks](../../rattle/bootstrap/recheck/README.md).
The independent recheck alone needs about 41 GB of memory. Use an empty
output location outside the repository and a parent directory containing
the pinned service and async repositories. The comparison also uses strace.

```sh
bash bootstrap/check-composable.sh /var/tmp/rattle-candidate /workspace
```

The wrapper takes a detached copy of the committed revision, runs the
existing compiler verification procedure, builds the development compiler
and matching inputs there, and runs the project and library checks.
Compare `revision`, `compiler/passed`, `project/complete` and `checks-passed`
in the output directory. Look at `project/start` for binary hashes and
`project/passed` for the actual suites. Keep the directory for investigation
if a command fails. A successful run of this wrapper would still leave
the formal source correspondence work in E24 open. No complete release
run is recorded on this branch.
