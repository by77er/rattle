# Rattle effects study

See the [composable effects project plan and progress](../../EFFECTS.md) for the current work.
**Implementation update.** The [inference experiment](evidence/integration.md) now passes all six external clients. The decision record below describes the original study.

**Decision record.** Keep direct traits and explicit public contracts as the control. Prioritize two compiler experiments independently. First recover precision lost in inference without accepting hidden calls or unaccounted destruction. Second bind a request proof to the exact proposition selected by the user. Neither change needs a new control construct. We have insufficient evidence to commit the language to general effect rows, an exported summary representation or a particular handler syntax.

This review concerns the compiler. Baseline [22f14d214](https://github.com/by77er/rattle/tree/22f14d214) differs from cf1105324 by CI configuration only. No new compiler implementation is included. A, B and C in the notes refer to the [comparison plan](METHOD.md). A includes the optional research checker wherever it supports the actual policy. B keeps ordinary control but adds checked evidence. C adds scoped resumable operations and open rows. These are comparison points, not successive releases.

## Findings by workload

| Workload | Smallest credible solution | Remaining reason to change it |
|---|---|---|
| Two clocks, aliasing and recursion | Pass two receivers. Preserve ordinary lexical capture. | A shared provider quota needs a logical identity and alias evidence. Distinct parameter names do not provide it. |
| Callback used twice | Keep the invocation contract and its preconditions. Project each callback's permission. | Quantitative clients need an occurrence-sensitive proof. Test independent rows against projections on the adapter factory in the review. |
| Then and Holding | Use a strengthened state contract and existing ownership for the stored step. | A claim about actual dispatch, divergent prefixes or destructor completion order needs a checked connection to events. |
| Nested handler work | For the fixed example, explicit state and a manually factored suffix suffice. | Independently compiled traversals may benefit from compiler-generated suspension. Run the competing explicit-machine experiment before committing to syntax. |
| Silent operation | Specify an event at the level where it is observable. Check the selected statement against linked MIR. | A native trace alone loses the information. Evaluate reuse only after separating policy correctness from caching. |
| Ambiguous retry | Use a bounded loop, stable key and explicit unknown outcome. | An external at-most-once guarantee needs provider evidence. Multishot control does not supply it. |

The [language team](language.md) finds callback projections plausible for common APIs. The [proof team](proofs.md) separates the right to spend from the identity of the account. The [compiler team](compiler.md) details where evidence and new control edges would enter the compiler. They agree that direct programming can realize the six examples, sometimes with extensive manual specifications or explicit control. None established how much engineering a reusable summary repays.

There is real disagreement over sequencing. The [contract-first review](case-for-contracts.md) wants measured maintenance savings before investing in general summaries. The [handler-first review](case-for-handlers.md) wants to prototype suspension before fixing the interface format. The [compiler review](review.md) warns that a corpus dominated by counting does little to evaluate row polymorphism. Keep an explicit-contract implementation as the shipping baseline. Test exact policy checking now, with a small parallel research prototype for suspension if resources permit. Do not publish a stable cross-crate format that assumes every operation returns normally. This recommendation is a judgment about research risk. It is not a measured performance result.

## Evidence and challenges

* [Controlled library tests](evidence/README.md) on the current local binary pass with seven written limits. Removing each of the six historically inferred clauses separately succeeds only for Budget::full. These supersede the old annotation result for this study. The two snapshots must not be combined into a single savings estimate.
* [Callback and clock model](language_model.py). For 225 short word pairs the exact demand sets differ in 142. Summing one copy of each callback undercounts 210 sequences of the form F G F. This is a calculation on words, not an inference benchmark.
* [Callback lifetime model](lifecycle.py). Of 21 deliberately generated candidate histories, six violate the prefix bound and three more return Ready without dispatching. All leave the slot empty on Ready. It assumes observable dispatch rather than implementing it.
* [Nested control](control.py). The reference interpreter reinstalls the inner A and outer B handlers. The specialized program computes the answer and descriptor trace with ordinary control. The 255 words up to length seven and four constant reply combinations yield 1,020 cases. The explicit implementation agrees throughout. A single reverse list misses the trace in 876 cases despite identical answers and descriptor counts. These handlers cannot distinguish occurrences of the same owner.
* [Tagged cancellation](guards.py) answers the review's concern about indistinguishable activations. It varies post-work by serial number, tests every stop position as well as full completion, and checks the multiset of disposed guards. Among 1,793 cases a queue per handler gives 1,007 mismatches. The specialized stack per handler agrees throughout. This test has a different post-work rule from the handler dissent. It does not constrain release order, arbitrary effects of finalizers, escaping frames or interference. It cannot establish type safety.
* [Retry enumeration](proofs.md#reproducible-finite-sanity-checks) assumes atomic provider deduplication in one model and fresh keys in the other. It tests a logical implication, not any actual provider.

Run the four Python model files with Python 3.10 or later and assertions enabled. None is an AnTT proof. The workloads were chosen after inspecting the project, not sampled from a population. Counts of synthetic cases show coverage, not real-world failure rates. The models and notes share assumptions and do not constitute independent replications.

## Conditions for revising the decision

1. Preserve all six caller guarantees with fewer clauses on the same fixtures. Require negative tests for a discarded field with effectful destruction, a comparison through a user implementation and arithmetic that may panic. A silent broad fallback fails the ergonomic test. An insupportable narrow promise fails soundness.
2. Independently resolve operation, entry, scope, bound and linked inputs. Reject valid evidence for the wrong proposition. Compare with and without exported summaries across independent clients, clean and incremental builds. Keep explicit proof reuse if automation merely moves the work into annotations or invalidation repairs.
3. Hold the control convention fixed while varying projected versus quantified rows. Require the same library to support disjoint and overlapping client capabilities without widening a narrow result. Then hold the row scheme fixed and compare generated machines with scoped handlers. Include forwarded suspension, cancellation, live exclusive borrows, repeated entry and a nonterminating cleanup.
4. Require a proved preservation argument for any new lowering, including absence of fresh divergence from compiler bookkeeping. Count changed declarations, proof maintenance and build resources on valid and invalid revisions. Favor the simpler implementation if guarantees and maintenance burden are equal.
