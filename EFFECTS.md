# Composable effects in Rattle

The goal is to write a computation once and interpret its operations at enclosing boundaries. A caller must be able to verify it from the operation contracts. A handler must preserve those contracts and discharge or expose every outstanding permission, resource and control obligation.

This is the project plan and acceptance record for the effects work on `main`. It starts at [49d9e3b59](https://github.com/by77er/rattle/tree/49d9e3b59). The [earlier study](docs/effect-design/README.md) supplies baseline experiments. The [guide](docs/effect-design/COMPOSABLE-GUIDE.md) covers use, migration and diagnostics. The scoped frontend remains opt-in.

**87/90 acceptance checks recorded, 23/24 deliverables closed.** Counts describe the available evidence. Checks vary in scope and effort.

## Parallel study of verification effort

The [settlement study](rattle/tests/native_effects/settlement/study.py) compares
two versions across five changes. It is separate from the 90 acceptance
checks. Report a proof-maintenance advantage only if the measured edits
and time support it against the ordinary implementation.

- [x] Share a checked reservation protocol, one downstream contract and a common workload.
- [x] Check negative controls for authorization, consumption, release, attempts and refund conservation.
- [x] Verify all ten programs and measure source edits, generated proof answers, build time and runtime.
  The [fixed-input run](rattle/tests/native_effects/settlement/results/fixed-6482b5781.json)
  passed 30 builds. Both versions kept the same downstream contract. Cancellation
  added 34 more lines with effects than with a synchronous stop signal.
- [x] Repeat with opaque inputs and an ordinary future that can be dropped while pending.
  [36 fresh builds](rattle/tests/native_effects/settlement/results/opaque-de0e0490d.json)
  passed. Both implementations [reject the stronger caller](rattle/tests/native_effects/settlement/caller.py)
  once retries are allowed. The effects build also verified its support crate each time.
- [x] [Repeat runtime measurements](rattle/tests/native_effects/settlement/results/batch-56ced5b23.json)
  with 9,437,184 cases per process. Both provider-selection builds took 12.50 ns
  per case at the median. At cancellation, effects took 47.76 ns and the future
  took 20.57 ns. They suspend at different frequencies.
- [x] [Prebuild checked support](rattle/tests/native_effects/settlement/results/prebuilt-d5dc85d4b.json).
  All 18 timed client verdicts matched the original binary hashes. Median
  verification at cancellation took 20.03 s with effects and 17.98 s with
  a future. With refunds those times were 19.74 s and 19.34 s.
- [x] Compare [generated statements](rattle/tests/native_effects/settlement/COMPARISON.md#did-any-existing-generated-answers-change)
  on all 12 opaque binaries at `de0e0490d`. The new kernel rechecked the linked
  programs. Each version kept all five reconciler statement hashes. Changed
  statements for effects versus explicit cancellation numbered 19 versus 23
  at stage 4 and 14 versus 9 at stage 5. Statement hashes exclude proof bodies.
- [x] Publish the results and scope limits in the README-linked [comparison](rattle/tests/native_effects/settlement/COMPARISON.md).

## How to read progress

A checked box means the named property has direct evidence in this repository. A passing example establishes only that example. A theorem about a model applies to compiled programs only after a correspondence proof. Each deliverable closes when **all** its checks and its dependencies close. On each change, update the affected boxes, link the evidence and record remaining limitations. Reopen checks on regression. Use `git log --oneline -- EFFECTS.md` for the history.

| Milestone | Work | Checks | Exit test |
|---|---|---|---|
| M1 Foundations | E01–03 | 13/13 | Predict the result of an effectful program independently of lowering |
| M2 Scoped effects | E04–08 | 19/19 | Swap production and test handlers without changing business logic |
| M3 Polymorphism | E09–12 | 14/14 | Infer and eliminate open rows without losing a public guarantee |
| M4 Resumption | E13–17 | 16/16 | Resume or cancel through ordinary calls with a different answer type |
| M5 Composition | E18–20 | 10/10 | Compose handlers, futures and ownership-safe resumption disciplines |
| M6 Verification | E21–22 | 8/8 | Verify protocols and quantitative bounds through interpretation |
| M7 Release | E23–24 | 7/10 | Reproduce library, proof, bootstrap and release checks on one revision |

## Reproducing progress

From `rattle/`, run `python3 tests/native_effects/progress.py` for the live
checklist totals and open dependencies. The script reads this file and
validates local links. After changing boxes, run the same command with
`--update` to refresh the totals before committing. It counts recorded evidence without rerunning proofs.

For the in-tree regression suites, use the [workflow](.github/workflows/rattle.yml)
build steps and run the following with a fresh output path outside the tree.
Build `//tests/native_effects/correspondence` alongside `//compiler/cli/requests` before switching to the native effects artifacts. Set `ANTT` to the AnTT executable if it is outside `rattle/build/`. Set `CORRESPONDENCE_TOOL` when testing a directly built comparator.

```sh
bash tests/native_effects/check-project.sh /tmp/effects-results
```

Append the directory containing the two [pinned library repositories](docs/effect-design/evidence/composable/README.md)
to include the admission comparison, library rewrites, independent permission clients, integrated workload and timing runs. Inspect `commands`, individual logs,
`passed`, and the starting and ending working tree state and binary hashes.
The runner withholds `complete` if the revision changes.
Run `python3 tests/native_effects/receipt.py /tmp/effects-results` to summarize a clean run. Log digests identify that invocation and can change with temporary paths and timing. Use a clean tree
for a reproducible result. These checks use prebuilt inputs and leave the
clean bootstrap and compiler-wide kernel checks in E24 outstanding. See the
[verification boundaries and release procedure](docs/effect-design/COMPOSABLE-VERIFICATION.md).

## Verification status

| Scope | Evidence | Remaining work |
|---|---|---|
| Model and three applications | [26 selected statements on both kernels](docs/effect-design/evidence/composable/ci-kernels-cd07261f6.txt) at `cd07261f6`. Hosted and local summaries match. | Later model and frontend changes need new release evidence. General preservation is open. |
| Project and pinned libraries | [27 hosted suites](docs/effect-design/evidence/composable/ci-cd07261f6.json) at `cd07261f6` with prebuilt inputs. | Repeat at C8 alongside the compiler checks on the release revision. |
| Compiler release | [Clean build and validation procedure](rattle/bootstrap/check-composable.sh) | The compiler-wide recheck needs about 41 GB of RAM. Allow 100 GB of disk for the regression and proof builds. |

## Shared continuation foundation

The [dependency-ordered implementation plan](docs/effect-design/TYPED-CONTINUATIONS.md)
defines C0–C8, including separate async and effect adapters, proof obligations
and rollout measurements. [Progress](docs/effect-design/TYPED-CONTINUATIONS.md#progress)
is tracked separately from E24. C0 through C5 passed within their stated scope.
C6 is active. Run focused checks during
implementation and defer the full release verification to C8.

The [local one-shot path](rattle/tests/native_effects/continuations/local/README.md)
is opt-in at `be902648f`. The [settlement clients](rattle/tests/native_effects/continuations/local/README.md#what-changed-in-the-settlement-application)
passed their application proofs and linked verdicts. Both ran faster on
the measured inputs and generated more proof answers. Same-signature instance swaps, wrong payloads,
a lost mutation and an extra charge fail focused checks. The reference
path remains the default. See the [C5 checklist](docs/effect-design/TYPED-CONTINUATIONS.md#c5-implement-native-one-shot-effect-dispatch)
for outstanding work. These results leave the E24-P count unchanged.

### C6 evidence by scope

| Scope | Checked result | Remaining boundary |
| --- | --- | --- |
| Every C1 source term | [Tagged returns](rattle/tests/native_effects/continuations/source/OneShot.md) preserve the answer, final state and ordered events. The [ledger](rattle/tests/native_effects/continuations/source/Ledger.md) bounds charges per operation. [Abandonment](rattle/tests/native_effects/continuations/source/clause/README.md) closes interrupted requests without extra drops. | C1 terms are the formal input. Full Rattle source coverage is open. |
| Machine paths | [Recorded](rattle/tests/native_effects/continuations/local/Recorded.antt) constructs a run with its history. [Monitor](rattle/tests/native_effects/continuations/source/Monitor.antt) and [Cut](rattle/tests/native_effects/continuations/source/Cut.antt) account for partial executions. [ActionPath](rattle/tests/native_effects/continuations/source/ActionPath.antt) transfers observed results back to the source. | Each application must supply a checked history and a decoding of its calls and memory events. |
| Cross-crate readers | Both kernels checked [nested prefixes](rattle/tests/native_effects/continuations/source/shadow-protocol-kernels.txt) and [charged preservation](rattle/tests/native_effects/continuations/source/charged-kernels.txt). [Typed bodies](rattle/tests/native_effects/continuations/source/TypedSites.md) independently predict the sequence of replies. | These proofs cover the reader grammar and documented clients. |
| [Cache](rattle/tests/native_effects/continuations/source/forward/README.md) and [freight](rattle/tests/native_effects/continuations/source/freight.md) | The cache distinguishes two cancellation scopes. Freight recovers a borrowed receiver and finishes dropping the refused request before release. The native checks rejected eight and nine false claims respectively. | Every cut of one execution per client. Both kernels passed the [cache action proof](rattle/tests/native_effects/continuations/source/forward/action-kernels.txt) and [freight history](rattle/tests/native_effects/continuations/source/freight-history-evidence.txt). |

P1–P6 remain open across the accepted language.
The coroutine emitter evaluates suspending payloads before borrowing the
outer port. The nested `Fee.add` regression exercises the same port twice.
Both backends received 1 then 2. The coroutine projection binds the inner
request to label 1 and the outer request to label 2.
The [direct reader](rattle/tests/native_effects/continuations/source/values.rt)
now checks the entire decimal `u8` range. Both kernels validated the
ordered replies, including the temporary values 255 and 128.
The executable returned 41. The [coverage inventory](rattle/tests/native_effects/continuations/source/coverage/README.md)
records accepted constructs outside the proofs. [Charged replay](rattle/tests/native_effects/continuations/source/charged-action-kernels.txt)
checked all legal starts of the reply-41 client on both kernels.
The [arithmetic reader](rattle/tests/native_effects/continuations/source/arithmetic.rt)
checks intermediate byte bounds even for discarded results. Both native
clients returned 41. Three overflow mutations failed.
[Automatic call-tree recovery](rattle/tests/native_effects/continuations/source/Service.md#recovering-the-call-tree)
checks clients with eight and twelve reads at one placement. The larger
client adds an installation and two quotes without changing the result.
[Stack replay](rattle/tests/native_effects/continuations/source/Service.md#stack-allocations)
constructs a linked execution for the arithmetic client and checks
paused callers for schedules matching its allocation prefix. The native
verdict passed and eight mutations failed.
[Named instances](rattle/tests/native_effects/continuations/source/README.md#copying-between-named-instances)
check the reversed helper arguments and preserve the copied byte across
pauses in the dispatch model. Both kernels passed and seven mutations failed.
The linked copy checks the actual read reply and write argument across
pauses under matching allocations. The [nested reader](rattle/tests/native_effects/continuations/source/byte-linked-kernels.txt)
passed both kernels on 800,404 items after the byte grammar extension.
[Parallel forwarding](rattle/tests/native_effects/semantics/README.md#checking-where-a-request-went)
preserves outer lookup across simultaneous bindings. Both kernels checked
23 receiver operands. Extracting the operands from source remains trusted.
[Slot recovery](rattle/tests/native_effects/continuations/erasure/ownership/README.md)
covers eight parent slots and four child slots on normal drop return.
[Mutable forwarding](rattle/tests/native_effects/continuations/source/Swap.md)
checks two clients from exact texts to linked method calls. Five equal
replies in the saturated client still require the right receiver and write.
The [nested reader](rattle/tests/native_effects/continuations/source/TypedSites.md)
now checks arbitrary-depth allocation and retirement on the six-layer
client, with a bound on active steps over all starts.
Both linked call trees passed independent replay at `f6b9b7b8b`.
The [eight-read](rattle/tests/native_effects/continuations/source/values-linked-kernels.txt)
and [twelve-read](rattle/tests/native_effects/continuations/source/extended-linked-kernels.txt)
runs each checked 31 statements without axiom dependencies.

## Next acceptance work

1. Complete [E24-P, continuation preservation](#e24-p--continuation-preservation). Generalize the E24 proofs from typed direct expressions, checked coroutine arms, the nested capture proof and the reservation client to the executable frontend. Direct parameters and installed locals now have linked operand equations. The remaining work includes proving completeness of the source projection, establishing that the static capture and spill equations describe live values on every resume path, and deriving a path and cost bound for each producer.
2. Run clean bootstrap, the optimized comparison, both independent kernels, regressions and library measurements on one adequately sized worker.

## Scope of the checks

E09–12 cover finite unions of named handler requirements, shared and exclusive instances and polymorphism through Rattle callable bounds. Opaque expressions remain unknown. Arbitrary principal effect rows, general multiplicity inference and multi-file name resolution are open. E13 checks the bounded three-site program against explicit coroutine MIR. E24 records this concrete comparison and the direct MIR audits separately from the open general preservation proof. E20 checks two ordered invocations of synchronous suffixes, including hidden captures. It refuses independent replay. E21 uses a bounded concurrent protocol.

E22 distinguishes model results from executable policies. Input-dependent repetition, branch correlation, cancellation and replay are verified in the model. Source extraction covers the direct fragment. The executable verdicts cover named operations using the selected native meter. Instance labels in the model count requests by name. No check here establishes a native per-object bound or arbitrary suspended workload accounting. These boundaries also apply when a dependency is marked closed.

## Current work

- **Semantics.** [AnTT model](rattle/tests/native_effects/semantics/README.md) landed in `eb3a67d36`. It checks laws about typed trees, protocols and costs. E01 closed at the model level. The bridge to executable MIR is open.
- **Language.** [Scoped elaborator](rattle/compiler/cli/scoped/lower.py) and [nested clock](rattle/tests/native_effects/scoped/clock.rt) landed in `8baadcc33`. This is an opt-in source translation prototype for direct calls. Rattle checks the output. The driver checks imported exports against source, direct routes against native MIR and suspended calls against constructor, poll and finish sites. E03–08 cover the supported scoped frontend. General name resolution and source correspondence remain open.
- **Control flow.** [Typed suspension](rattle/effects/resumable/src/lib.rt) and the [coroutine elaborator](rattle/compiler/cli/scoped/suspend.py) now support single-shot requests via pinned futures. Existing [lexical capture](rattle/tests/native_effects/capture/src/main.rt) and [explicit frames](rattle/tests/native_effects/generated_frames/README.md) are comparison points.
- **Integration.** The pinned service, async core, runtime and kit passed in the admission comparison. Four internal policies and two independent clients now check against the pinned revisions. The compact rewrites add 82 lines across both libraries. A [separate workload](rattle/tests/native_effects/workload/README.md) installs task context, service and clock at a boundary.
- **Release constraint.** The current worker has 16 GiB of memory and a 32 GiB filesystem. The [full release procedure](rattle/bootstrap/verify-fork.sh) requires a separate clean run with substantially more capacity. The independent recheck [requires about 41 GB](rattle/bootstrap/recheck/README.md) with both kernels.

## Evidence log

| Revision | Reproduction from `rattle/` | Result and scope |
|---|---|---|
| `1c618edf6` | `bash tests/native_effects/semantics/check.sh` | Fourteen reference machine cases, checked tree laws and two rejected mutations. The interpreter is a specification tool. |
| `ab5da94df` | [Scoped client checks](rattle/tests/native_effects/scoped/check.sh) | Clock, independent stores and a two-crate client passed theorem and typing. Fast executable runs returned zero. The alias and false-reply mutations failed at the borrow and contract checks. |
| `1b8a53636`, `ceaa0b06f`, `ab5da94df` | `python3 -B compiler/cli/scoped/check.py --core --suspend -o /tmp/checked-scopes input=tests/native_effects/resumable/input.rt handled=tests/native_effects/resumable/handled.rt` | Channel, producer and consumer passed theorem and typing. The fast run returned 42 inside the handler. Responses in this fragment are copyable. |
| `021e897fb` | [Accounting](rattle/tests/native_effects/semantics/README.md) | AnTT checks compositional plan bounds under supplied models. These are separate from native verdicts. |
| `af74bb18b` | `bash tests/native_effects/scoped/check.sh --native` | The two-crate client obtained a native bound of one observation and ran successfully. The zero budget failed at the cost goal. |
| `1c7e6404b` | [Resumable tests](rattle/tests/native_effects/resumable/check.sh) | Four executable verdicts plus negative tests including wrong replies, overlapping loans, linear capture and false cancellation contracts. |
| `abb62df3c` | [Middleware](rattle/tests/native_effects/scoped/higher.rt) | Theorem, typing and fast execution passed with local Log and a forwarded Clock. Closure creation fixes the captured handler. |
| `cdd33d19b` | [Library measurements](docs/effect-design/evidence/composable/README.md) | Four unchanged crates and two clients passed theorem and typing. Forwarded gate arguments and bounds fell from two each to zero. Authored lines rose from 50 to 52. |
| `15da9184a` | [Native command](rattle/compiler/cli/scoped/README.md#a-direct-handler-across-a-suspension) | The clock borrow remains live across input suspension. The unconditional executable verdict passed and the binary exited zero. |
| `736d12947` | `bash tests/native_effects/semantics/check.sh --native` | A computed cross-crate Tap bound passed native verification. Adding a second request failed against the original cap. |
| E12 | [Annotation matrix](rattle/compiler/cli/scoped/README.md#which-annotations-can-go-away) | The confined caller and panic proof passed. Mutations failed at the I/O, panic and termination obligations respectively. |
| `6778c88c8` | [Choice](rattle/tests/native_effects/resumable/branches.rt) | Shared and sequential closure calls passed, including the handoff of a precondition. This does not duplicate a suspended frame. |
| `b6c23569a` | [Checkout](rattle/tests/native_effects/checkout/README.md) | Two executable verdicts and 11 rejection controls passed. Both interpretations share the same computation. One writes order 42 on descriptor 2. Budgets apply to the helper expansion. Cancellation is a decision before settlement. |
| `7030e6ee0` | [Route audit](rattle/tests/native_effects/semantics/README.md) | Checked nearest bindings for 20 direct edges and four cross-crate arguments. The extraction and scope of coverage remain explicit trust assumptions. |
| `22dc98a5c` | [Borrowed lookup](rattle/tests/native_effects/scoped/generic.rt) | A two-operation generic effect returned a borrow through a caller. The verified executable exited zero. Returning the same reference from a locally owned handler failed the lifetime check. |
| `1368c2515` | [Async task](rattle/tests/native_effects/resumable/task.rt) | A suspended task with a waker, nested waits, finish checks and cancellation passed. Pin and Send mutations failed. The upstream blocks, cancel and later programs passed. |
| `d58b41543` | [Two callbacks](rattle/tests/native_effects/scoped/compare.rt) | Separate middleware and client passed a native verdict and execution with shared and distinct instances. A missing handler traces back to the request location. |
| `8054cd119` | [Reference cases](rattle/tests/native_effects/semantics/corpus.py) | Seventeen model traces matched explicit expectations. Two native results matched predictions of 45 and 42. The probes compare answers only. |
| `bc107c532` | [Second implementation](rattle/tests/native_effects/scoped/alternate.rt) | The original generic provider checked with a separate implementation and client. Stronger preconditions, missing operations, wrong arguments and result types failed at their intended checks. |
| `3174c3b69` | [Reservation](rattle/tests/native_effects/resumable/reservation.rt) and [guard cleanup](rattle/tests/native_effects/resumable/cleanup.rt) | Proved cancellation restores the slot. The executable observed nested cleanup order. The tests reject hidden destructor effects, unearned totality, double cancellation and escaping borrows. |
| `bc7063767` | [Generic transfer](rattle/tests/native_effects/resumable/producer.rt) | The separately checked producer kept a partial move and exclusive trait receiver across two suspensions. The native consumer passed. Overlapping loans and duplicate moves failed. |
| `d758e73b9` | [Logging](rattle/tests/native_effects/scoped/log.rt) and [installation](rattle/tests/native_effects/scoped/install.rt) | Observed one initialization per binding, restored outer state and a single byte on descriptor 2. Direct and nested hidden writes failed the quiet boundary's proof. |
| `d0cd13695`, `91c26a779` | [Library rewrites](docs/effect-design/evidence/composable/rewrites.json) | Four changed modules grew from 289 to 391 lines. All eight interface files matched. Two clients checked on both variants. Both rewritten binaries passed unconditional verdicts and ran. Six ownership mutations failed. Measurements came from separate runs. |
| `3d2197802` | [Mutual recursion](rattle/tests/native_effects/scoped/recur.rt) and [shadowing](rattle/tests/native_effects/scoped/shadow.rt) | Two native clients passed. A separate provider carries both shared and exclusive requirements around a cycle. Local callable names mask free functions. |
| E03 | [Separate exports](rattle/compiler/cli/scoped/README.md#inspecting-a-separate-export) | Both source CLIs check matching source and summary. Changed contracts and modified rows fail. The in-process constructors still trust their inputs. |
| `1dec46b91` | [Combined run](docs/effect-design/evidence/composable/run-1dec46b91.json) | Seven suites passed on a clean detached source tree using prebuilt tools. This version included the admission comparison. The later library rewrites, added fixtures and summary validation were checked separately. |
| `d758e73b9` scoped suite | `bash tests/native_effects/scoped/check.sh --native` | Expanded run passed, including both quiet-boundary mutations, independent substitution, the counter and cross-crate middleware. The later recursion and shadowing cases ran separately. |
| `93ba1e25f` | [Workload matrix](rattle/tests/native_effects/semantics/matrix.py) | Each of the 17 interpreter workloads rejected a discriminating mutation. Another 29 checks lowered request budgets. Concrete, explicit and scoped clock controls returned 45 and rejected a clock that exceeded its guarantee. |
| `55d488331` | [Allocator calibration](docs/effect-design/evidence/composable/allocator.py) | Three runs per variant agreed on one setup allocation, no allocator calls during 128 admissions and one teardown deallocation. Separate instrumented builds exclude timing and proof claims. |
| `449087fd6` | [Frame transfer](rattle/tests/native_effects/resumable/README.md) | The native probe matched the machine across 16 scenarios, including partial handling and cancellation. Nine corrupted translations failed their predicted cases. These observations use deep reinstatement. |
| `6253659cd` | [Direct MIR comparison](rattle/tests/native_effects/scoped/mir.py) | Rattle accepted four well-typed changes to requests or forwarding. The comparison rejected all four plus stale and ambiguous slots. This checks a projection of direct calls. |
| `17096e359` | [Direct forwarding](rattle/tests/native_effects/scoped/forward.rt) | The native counter swap produced the expected states through an early return. MIR showed reversed parameters. Forwarding both mutable inputs to the same counter failed borrowing. |
| `55d488331` | [Admission comparison](docs/effect-design/evidence/composable/measure.py) with `--timing` | One clean-source invocation repeated the four checks, both clients, code generation, launch samples and calibrated allocator probes. The stable metrics matched. |
| `42f835e02`, `b6456beb2` | [Module identities](rattle/tests/native_effects/scoped/modules.rt) and [policy](rattle/tests/native_effects/semantics/check.sh) | Two generic effects share a method name and use distinct aliases. MIR trait IDs matched in both crates. The native verdict checked one request to each module, including tuple projection. A silent extra read failed the first bound. Type arguments remain source metadata checked by Rattle. |
| `259812b3b` | [Four-crate substitution](rattle/tests/native_effects/substitution/README.md) | Ten implementation and caller mutations failed. Two weaker handlers checked individually and failed at their total client's panic and progress obligations. |
| `236699d70` | [Transformed answers](rattle/tests/native_effects/resumable/answers.rt) | State, writer and error clauses transformed the result under nested handlers. The exits can request outer operations. Success, re-performance and cancellation passed execution checks. |
| `222fd9112` | [Single-reply control](rattle/tests/native_effects/resumable/capture.rt) | The four lexical examples passed using suspended requests. Six mutations were rejected. A linear receipt enforces one reply on normal return. Choice reuses the synchronous suffix only. |
| `2c69f9f21` | [Refund cleanup](rattle/tests/native_effects/resumable/refund.rt) | Both executables had native verdicts. Acknowledgment cleared the balance and returned. Withholding it timed out. False cleanup permission and termination claims failed at the destructor. |
| `3f7078833` | [Explicit comparison](rattle/tests/native_effects/substitution/README.md) | The scoped and explicit programs have identical 79,064-byte executables. Both rejected the same loan, contract and permission mutations. The independent allocator comparison covers the admission workload. |
| `c69bf67f1` | [Clean pinned rerun](docs/effect-design/evidence/composable/run-55d488331.json) | Both library comparisons ran at `55d488331` with prebuilt tools. Four libraries and both native clients checked. |
| `b73a460b3` | [Generic middleware](rattle/tests/native_effects/scoped/middleware.rt) and [client](rattle/tests/native_effects/scoped/tails.rt) | Two generic callback positions propagate through a second generic function. Local logging leaves two counters to the caller. Repeating a shared callback succeeds. Aliasing exclusive counters fails. This covers named callable arguments, with opaque closures kept distinct from pure functions. |
| `7ca1d115f` | `bash tests/native_effects/resumable/threaded.sh --extended` | Nine library checks, seven unconditional native verdicts, seventy executions and three ownership rejections. Two upstream callback proofs are supplied in a temporary copy. |
| `d7e5e0a57` | `bash tests/native_effects/nesting/check.sh --native` | Both orders verified for arbitrary inputs. Return, labeled break and fallthrough preserve the specified slot and journal state. Eleven direct sites, native execution and nine rejection tests passed. |
| `847937312` | `python3 -B tests/native_effects/scoped/frame_mir.py` | Ten compiler projections agreed with the static suspension plans. Three well-typed replacements with constants failed the audit. No frame layout or trace equivalence claim. |
| `89e513209` | [Export and policy checks](rattle/tests/native_effects/semantics/check.sh) and [diagnostics](rattle/tests/native_effects/scoped/check.sh) | A revalidated provider export drives client elaboration, proof, typing and a native request verdict. Changed row flags and duplicate providers fail. A missing handler reports the provider location and cross-crate call path. Native consumers see ordinary Rattle interfaces. |
| `19b5ead35` | [Clean project run](docs/effect-design/evidence/composable/run-746b88561.json) | All eight suites at `746b88561` passed with the same prebuilt tools and unchanged sources. See the later combined runs for expanded coverage. |
| `f1f58cd90`, `964bdb9e1` | [Inference](rattle/tests/native_effects/inference/check.sh) | A producer projects the actual audit receiver and argument with two generic callback permissions. Both callers' ceilings and the implicit guard destructor are checked. Omitting either callback, changing an argument, calling reset, widening Drop or forwarding to a fallible outer handler fails. Inference is conservative and scoped to the supported signatures. Recursive handler propagation and primitive permission inference use different analyses. |
| `c6ee334e3` | [MIR adapter checks](rattle/tests/native_effects/scoped/mir.py) | Replacing the second callback with the first still type checks and fails target validation. Captured fields are opaque in this projection. |
| `91d3ee252` | [Annotation economy](docs/effect-design/evidence/composable/economy.json) | The compact rewrites cut 20 authored lines, two helpers and ten private marks or postconditions. Two unchanged clients retained identical binaries. Both libraries together still require 82 more lines than upstream. |
| `3f526d557` | `bash tests/native_effects/resumable/check.sh --poll-only` | Eight execution scenarios and eight rejections. Reachability, Ready and finish are checked. Delivery of a wake is observed at runtime because Task exposes no delivery predicate. |
| `5511601e8`, `a1c7f4150` | [Ordered replay](rattle/tests/native_effects/multishot/README.md) | Five sites resolve to shared or sequential access. Fourteen controls check captures, repeated calls and cleanup. A shared Cell demonstrates why this cannot justify independent replay. Only synchronous suffixes are replayed. |
| `35a5d1e07` | [Reservation across two awaits](rattle/tests/native_effects/protocol/README.md) | The journal distinguishes refusal from an unknown outcome after approval. Native poll-boundary checks cover nine transitions. Loan, token, order, cleanup and cancellation mutations fail. |
| `541652017`, `d401b85ba` | [Callback captures](rattle/tests/native_effects/scoped/aliases.rt) and [library permissions](docs/effect-design/evidence/composable/permissions.json) | Open positions and closed rows combine across generic calls. Binding a function before shadowing a handler preserves its original receiver. The independent service and async caller passed both checks and nine negative controls. |
| `f67f4d26f` | [CI run 52418322916](https://github.com/by77er/rattle/actions/runs/52418322916) and [receipt](docs/effect-design/evidence/composable/ci-f67f4d26f.json) | All 27 suites passed. The downloaded artifact matched the GitHub digest. Recreating the receipt from the retained logs produced identical bytes. The separate kernel recheck was added later. |
| `a7300bde3` | [27 hosted suites](docs/effect-design/evidence/composable/ci-a7300bde3.json) and [both kernels](docs/effect-design/evidence/composable/ci-kernels-a7300bde3.txt) | CI passed on one revision. The downloaded artifact matched GitHub’s SHA-256 and the receipt regenerated byte for byte. All four kernel summaries, including the 16 statement hashes, matched locally. The hosted workflow uses an existing bootstrap compiler. |
| `5a31cb11d` | [Generic endpoint rule](rattle/tests/native_effects/refinement/proofs/Endpoint.antt) | The same rule checks a reservation and a second client with a 16-bit request, Boolean reply and 32-bit answer. Seven invalid variants failed. The producer still supplies its machine path. |
| `818965042`, `918105466` | [Linked transition checks](rattle/tests/native_effects/correspondence/transitions.py) | Check the dispatch labels, pending and ready transitions, correspondence of spills and restores, and distinct live fields at each await. Six controls independently disturb tags, homes, locals, aliasing or label coverage. These equations do not infer liveness. |
| `4e9383759`, `b96fc2e98`, `918105466` | [Receiver proof](rattle/compiler/cli/requests/Receivers.antt.in) and [negative controls](rattle/tests/native_effects/scoped/reject_route.py) | Each projected lookup reduces in AnTT. Direct parameter receivers link to distinct operands in the executable. Swapping aliases, reborrows or linked operands fails. A loop exposes static sites while default request estimation stays conservative. Closure fields, installed locals and mixed lowering still rely on separate source and MIR checks. |
| `918105466`, `b27bebd0e` | [Hosted receipt](docs/effect-design/evidence/composable/ci-918105466.json), [kernel summaries](docs/effect-design/evidence/composable/ci-kernels-918105466.txt) and [report checker](rattle/bootstrap/hosted.py) | All 27 suites passed at `918105466`. The pinned middleware checked 19 receiver selections and five invalid variants. Artifact 18117692120 matched GitHub’s SHA-256. The receipt regenerated exactly. All four summaries matched a local recheck, including the 17 selected statements reporting no axioms. |
| `e31b92e12` | [Direct.checked](rattle/tests/native_effects/semantics/src/Direct.antt) | One theorem combines state and answer preservation with protocol and cost obligations for finite direct expressions. It assumes a checked source outline. The model rejects a cap of two on a three-request path. |
| `88ec2bbe9` | [MIR extraction](rattle/compiler/cli/requests/src/main.rt) | Ordinary in-local declarations now carry a compiler local index and identifier byte offset. This excludes expanded bodies, coroutine bodies and storage-backed values. |
| `d9e72e5d8` | [Installed receiver links](rattle/compiler/cli/requests/routeproof.py) and [binding controls](rattle/tests/native_effects/scoped/mir.py) | All 12 projected uses in forwarding and 11 in deterministic checkout link to operands in their executable verdicts. Six forwarding uses and four checkout uses also check a unique static definition before use. A swapped installation, wrong byte offset and absent or duplicate declarations fail. |
| `790316c4d` | [Free function bodies](rattle/compiler/cli/scoped/bodycheck.py) | The direct pass compares all free function body tokens outside the permitted changes. Five mutations preserving the receiver sequence fail. The check still trusts the lexer and site analysis. |
| `b915741eb` | [Constructor shadowing](rattle/tests/native_effects/resumable/hygiene.rt) | An ordinary function named Some could silently cancel a mandatory reply. Both binaries received unconditional verdicts. Qualifying generated paths changed the same input’s exit status from 1 to 0. The stronger fixture shadows four names. |
| `568f799cb`, `6b5a6d720`, `ce1c175ad` | [Mixed lowering](rattle/tests/native_effects/scoped/mixed_ordinary.rt) | Five ordinary uses link across suspension edits, including three local-definition checks. Inferred branches preserve the original export. The three captured uses retain separate checks. |
| `a2bdd0278`, `cc0b5e709` | [Borrowed adapters](rattle/compiler/cli/requests/Captures.antt.in) and [port selection](rattle/compiler/cli/scoped/ports.py) | Five examples checked 13 borrowed callback operands. The integrated aliases verdict rejected a swapped receiver and a wrong constructor. Port selection checked 95 projected uses across 18 single-file fixtures. Native instances, relay and hygiene checks passed. Captures through consuming closures and arbitrary suspended tasks remain open. |
| `a990cbfa2`, `acc44aa21` | [Consuming closures](rattle/tests/native_effects/scoped/reject_once.py) and [incoming suspension ports](rattle/compiler/cli/requests/Ports.antt.in) | A consuming adapter passed and double use and borrowed-mode evidence failed. Seven linked port equations passed across instances and nested forwarding. AnTT rejected the credit port for a debit request. A separate test rejects reordering the calls to hide a swap. Handler-local captures and later polls remain open. |
| `09b813dc6`, `0bff520ae`, `df2d67259` | [Ordered operand checks](rattle/compiler/cli/requests/routeproof.py) | Swapping two sequential calls or mixing operands from different calls failed. The checker permits two entire Boolean alternatives in either order. Predicate polarity remains trusted. |
| `b41512415`, `aaf67d422` | [Nested channel connections](rattle/compiler/cli/requests/Channels.antt.in) | Four channel pairs passed in instances, including the shadowed debit port. AnTT rejected the outer credit capture for the inner debit handler. The relay passed after counting the handler receiver as the first MIR operand. Static field equations do not prove memory contents after a suspension. |
| `627ecff29`, `53ffa7b68` | [Counted publication](rattle/tests/native_effects/refinement/README.md) | The reservation charges when the request becomes visible. Seven mutations failed, including an extra silent request. Runtime and client verdicts passed after strengthening the cancellation bound to prevent a decrease. Counts cover publications. Handler dispatch history remains open. |
| `d9e72e5d8`, `7751f9863` | [Kernel selection](rattle/tests/native_effects/semantics/recheck.sh) | The earlier local run checked all four groups and reported no axioms for 17 statements. The later script additionally requires four linked port and channel statements in the two suspended applications. |
| `dfabba857`, `d024a8ecf` | [Suspension translation](rattle/compiler/cli/scoped/suspendcheck.py) | The independent token traversal passed 19 source fixtures. Tests changed payloads, surrounding expressions, handler bodies, body contracts and exits. The audit still trusts the lexer and resolver. |
| `d7d477733`, `e3b0627f3`, `fec2e017c` | [Callback evidence](rattle/effects/resumable/proofs/Lib.antt) and [counter operands](rattle/compiler/cli/requests/portproof.py) | Scope and relay preserve a chain of callback postconditions. Omitting an accepted call or substituting a forwarded payload failed. The reservation links the charged byte and request port at one call. History length and parent delivery still need a channel invariant. |
| `48dda1553`, `e46f41c6a` | [Mandatory reply](rattle/tests/native_effects/refinement/proofs/Lib.antt) and [README examples](README.md) | The same admission producer can now prove a mandatory handler excludes refusal on normal return. Changing the clause to return None failed. The clock, policy client, nested example and all three gate variants passed native verdicts and execution with prebuilt inputs. |
| `16205b184` | [Refinement suite](rattle/tests/native_effects/refinement/check.py) | The native reservation and admission clients passed with the strengthened callback contracts and the mandatory handler. All ten negative controls failed at the expected obligation. |
| `b098b96cf`, `7d2840f00` | [Direct translation audit](rattle/compiler/cli/scoped/bodycheck.py) | Checked handler implementations, declarations, generic bounds, written contracts, inferred clauses and hidden parameter placement. Fixed an extra comma after a comment in a generic parameter list. All 73 scoped and 36 semantics unit tests passed. The lexer, name resolution, row inference and permission candidates remain trusted. |
| `cd07261f6` | [Hosted run](https://github.com/by77er/rattle/actions/runs/52493518124), [receipt](docs/effect-design/evidence/composable/ci-cd07261f6.json) and [kernel summaries](docs/effect-design/evidence/composable/ci-kernels-cd07261f6.txt) | Validated artifact `18136944422` against SHA-256 `85237366af5db32dae86e17e4a8ed67dbb5915acabbadd7577ad636ad6411678`. The revision's checker matched 27 commands, the library pins and five reports. All four kernel summaries matched the local recheck. The tool binaries differ between hosts. |
| `cd07261f6` | [Local recheck](rattle/tests/native_effects/semantics/recheck.sh) | Both kernels passed on the pinned disposal fix. Seven model, six application, eight reservation and five checkout statements reported no axioms. These runs use prebuilt inputs. |
| `c7bc68de4` | [Warehouse importer](rattle/tests/native_effects/importer/check.sh) | Rebuilding from a clean worktree with matching compiler inputs reproduced both executable hashes and all 500 cases per implementation. |
| `ceaee472b` | [Planner inventory](docs/effect-design/evidence/composable/planned-ceaee472b.txt) | Both kernels checked seven cases. General agreement with every execution remains open in C6. |
| `d37a27ad7` | [Compiler comparison](rattle/tests/native_effects/continuations/LIBRARIES.md#compare-compiler-revisions) | Two independent baseline runs matched on the complete MIR and frames of nine inputs. |
| `483c8659d` | [Terminal guards](rattle/tests/native_effects/continuations/freshness/) | Both adapters are inert after Ready. Each gains one private Boolean. |
| `b165f7c70` | [Visit numbers](docs/effect-design/evidence/composable/visits-b165f7c70.txt) | Every delivery or revocation retires a distinct publication in the port model. |
| `aacf47e0b` | [Guarded drop](docs/effect-design/evidence/composable/guard-aacf47e0b.txt) | The first drop consumes the restored flag in the selected cancellation arm. |
| `bb113546e` | [Loan retention and consumption](docs/effect-design/evidence/composable/loans-bb113546e.txt) | Both kernels checked 34,711 items. The checker rejects a second drop or reborrow of the spent pinned value. |
| `f961499da` | [Channel reuse](rattle/tests/native_effects/continuations/freshness/) | Seven native scenarios passed. Stale-reply detection requires a client serial. |
| `c897a856e` | [Cleanup entry](docs/effect-design/evidence/composable/cancel-c897a856e.txt) | The physical tag selects the arm and restoration reaches its code. Both kernels checked 10,305 items. |
| `fa12c4d71` | [Cancellation order](docs/effect-design/evidence/composable/order-fa12c4d71.txt) | Checks separate inventories against each parked arm with the optional field live or absent. |
| `d648bc878` | [Flag updates](docs/effect-design/evidence/composable/history-d648bc878.txt) | Both kernels checked 9,653 items on flag initialization and preservation over supplied event traces. |
| `d493bdcb7` | [Physical tags](docs/effect-design/evidence/composable/tag-d493bdcb7.txt) and [saves](docs/effect-design/evidence/composable/save-0faa6f950.txt) | Preserves live locals given valid storage. The finished tag rejects polling and prevents further cleanup. |
| `6d88e5e95` | [Drop flags](docs/effect-design/evidence/composable/flags-6d88e5e95.txt) | Both kernels checked 9,321 items, including conditional drop execution given the flag bit. |
| `43ae4e16b` | [Two mandatory replies](rattle/tests/native_effects/continuations/mandatory/) | A callback consumed its receipt and silently refused. Ownership accepted it. The behavioral proof failed as required. |
| `b0aa6aa0e` | [First poll and pinning](docs/effect-design/evidence/composable/pin-b0aa6aa0e.txt) | The same pinned frame yields the same address across restores. Both kernels passed 9,386 items. |
| `bdd49f58d` | [Partially moved pair](rattle/tests/native_effects/continuations/erasure/ownership/) | Eight native traces passed and eight mutations failed. |
| `3bd432162` | [One-shot permits](docs/effect-design/evidence/composable/model-3bd432162.txt) | Both kernels checked 6,160 items. A mandatory exit returns a reply. Concrete runtime freshness remains open. |
| `ec018fbe6` | [MIR restoration](docs/effect-design/evidence/composable/restore-ec018fbe6.txt) | Both kernels checked 9,343 items. The proof assumes valid addresses and decoded memory. |
| `e04cefbe9` | [Direct typed requests](rattle/tests/native_effects/continuations/erasure/typed_sites.py) | Matched 51 sites in 21 fixtures, rejecting six mutations including a swap of same-signature instances. |
| `ae2724ecd` | [Argument capture](docs/effect-design/evidence/composable/link-ae2724ecd.txt) | Both kernels checked 544,195 items including 14 argument and packing checks each. `3a2b4c481` requires both in the linked theorem. |
| `cb1eaee52` | [Live slots](rattle/tests/native_effects/continuations/erasure/Packing.antt) | Derives field separation and value lookup at entry and each suspension using the compiler’s slot assignment. |
| `7e34abcdb` | [Driver](docs/effect-design/evidence/composable/link-13e48bf97.txt) and [batches](docs/effect-design/evidence/composable/link-7e34abcdb.txt) | Both kernels checked 544,115 items for concatenated lowering batches. Placement still requires a verified program and a matching lowering plan. |
| `1801d8e76` | [Reader inventory](rattle/tests/native_effects/continuations/erasure/quote/) | 115 bodies rendered across 37 fixtures. The separate source replay in `e60892003` passed on four creators in three crates. |
| `c5b489e34` | [Dispatch labels](docs/effect-design/evidence/composable/link-c5b489e34.txt) | Both kernels checked 9,162 items and 13 mutations failed. |
| `18eac1af3` | [Compiler storage and linked placement](docs/effect-design/evidence/composable/link-18eac1af3.txt) | Both kernels passed 543,268 items. The proof assumes a verified program and either the producing crate and lowering evidence or typed, lowering and placement equations. |
| `d0e12218f` | [Language items and method slots](docs/effect-design/evidence/composable/link-d0e12218f.txt) | Both kernels passed 543,390 items with no axioms for 62 selected statements. Seven full machines matched. Replacing poll by finish failed. |
| `31da8f6d1` | [Dispatch](docs/effect-design/evidence/composable/link-31da8f6d1.txt) | Both kernels passed 9,053 items. The proof identifies the code selected by each poll and cancellation tag. Dynamic ownership remains open. |
| `871dc6ed7` | [Staged application rechecks](docs/effect-design/evidence/composable/frame-binding-871dc6ed7.txt) | Both kernels passed 801,583 nested and 802,300 reservation items. All five selected statements per program reported no axioms. These inputs predate the constructor checks. |
| `829092295` | [Linked cleanup](docs/effect-design/evidence/composable/cleanup-829092295.txt) | Both kernels checked 8,974 items. The six named statements reported no axioms. The cleanup equation covers initial, suspended and default branches. Execution and ownership remain open. |
| `31b0bf6ac` | [Stored quotation](rattle/tests/native_effects/continuations/erasure/quote/) | All seven typed bodies agreed with the compiler numbering and storage rules. An altered lifetime failed the check even though lowering succeeded. |
| `9921a2116` | [Handler creation](rattle/compiler/cli/scoped/frames.py) | Swapping sibling handlers at the same depth failed the creation span check. The 16-fixture run covered 80 await sites. |
| `b44c7aa88` | [Constructor and finish](rattle/compiler/cli/requests/Binding.antt.in) | Five nested and seven reservation polls passed. The binaries stayed byte-identical. A false constructor arity failed. |
| `3591199db` | [Cross-crate placement](rattle/tests/native_effects/continuations/erasure/parse_placement.py) | The provider's quoted state machine matched the linked methods. Substituting an await witness failed. |
| `23cc583e1` | [Pinned frame inputs](rattle/tests/native_effects/continuations/LIBRARIES.md) | Recording 49 frames, 62 awaits and 117 loan origins preserved the MIR projection for nine library inputs. |
| `c23911dbc` | [Placement](rattle/tests/native_effects/continuations/erasure/placement.py) | Lowering two quoted coroutines in the loans program selected the linked polls. Changing the recovery label failed. Faithfulness of the input quotation remains open. |
| `a1a9a1457` | [Handler ancestry](rattle/compiler/cli/scoped/frames.py) | A swapped outer and nested await failed even though both shared a root. Constructor ancestry matched 80 sites across 16 fixtures. |
| `79c6b01e3` | [Linked lookup proof](docs/effect-design/evidence/composable/published-79c6b01e3.txt) and [frame plan](rattle/compiler/cli/requests/frame_plan.py) | The verified program rules out duplicate method IDs. The theorem needs a typed coroutine and evidence of its lowering and placement. The [quotation reader](rattle/tests/native_effects/continuations/erasure/quote/README.md) covers a monomorphic fragment. General source identity remains open. |
| `722888300` | [Source and typed await spans](rattle/tests/native_effects/correspondence/README.md#following-a-source-await) and [linked storage](rattle/compiler/cli/requests/Binding.antt.in) | All 48 awaits in nine fixtures matched. The nested linked checks rejected changes to the expected reply and storage field. The [erasure proof](docs/effect-design/evidence/composable/erasure-40c71d000.txt) uses the compiler lowering equations. Connecting these equations to the published program remains open. |
| `d53ded494` | [Initial binding model](docs/effect-design/evidence/composable/model-d53ded494.txt) and [source inventory](rattle/compiler/cli/scoped/source_inventory.py) | Both kernels checked the frame certificate and rejection examples. The proof takes resolved tables and complete site lists as premises. Establishing those premises for the compiler remains open under P1 and P2. |
| `d025c77fe` | [Typed semantics](rattle/tests/native_effects/semantics/README.md#what-a-suspended-call-exposes) and [kernel evidence](docs/effect-design/evidence/composable/model-d025c77fe.txt) | Both kernels checked 5,904 items and all 36 selected statements reported no axioms. C1 models dispatch, cancellation and observable wakes. It assumes resolved identities, guard stacks and scheduling inputs. P1–P6 remain open. |
| `0cc1f544e` | [Linked cleanup dispatch](rattle/compiler/cli/requests/Calls.antt.in) and [negative controls](rattle/tests/native_effects/correspondence/transitions.py) | The nested executable passed. AnTT rejected deletion of the unpolled case and the first suspended case. The check relates the drop switch to the number of linked poll states. Pairing by projected name and the live values disposed in each branch remain open for P4. |
| `08b0f7aa8` | [Mixed cancellation trace](rattle/tests/native_effects/semantics/src/Mixed.antt) and [both kernels](docs/effect-design/evidence/composable/model-08b0f7aa8.txt) | Nine selected statements reported no axioms. From any reachable parked request, a complete cancellation exists and every complete cleanup has the specified destructor order, state, spend and reservation total. The model assumes the saved stack. Establishing its link to live frame fields and canceling before first poll remain open. |
| `d8b158579` | [Direct target checks](rattle/compiler/cli/scoped/bodycheck.py) | 89 scoped tests passed. Rejected same-row callee and callback substitutions, changed argument groups and clipped callback spans. The resolver and coverage of the initial site list remain trusted. |
| `2f86b1b54` | [Direct row validation](rattle/compiler/cli/scoped/receivers.py) | Reverse propagation rejects unused recursive receivers and incorrect borrow modes. All 83 scoped tests passed and the frontend accepted 12 settlement variants. This checks the inferred rows given the resolved call sites and declarations. It leaves source completeness open. |
| `14092a9e5` | [Mixed progress theorem](rattle/tests/native_effects/semantics/src/Mixed.antt) and [both kernels](docs/effect-design/evidence/composable/model-14092a9e5.txt) | Both kernels checked 5,634 items. Eight selected statements reported no axioms. `Mixed.no_spin` excludes infinite modeled paths with a finite wait for a non-poll action from every index, even for zero-cost steps. The test rejects counting a parked poll as progress. Total handlers and destructors, scheduler progress and the link to generated code remain assumptions for P3. |
| `26b6da0fe` | [Suspension declaration checks](rattle/compiler/cli/scoped/suspendcheck.py) | 81 scoped tests passed. The validator rejects erasing a charge, redirecting an instance counter, changing a reply type and permuting imported slots even when the output matches the corrupted plan. The supplied summaries remain trusted. P1 stays open. |
| `70bc1428b` | [Source checks](rattle/compiler/cli/scoped/suspendcheck.py) and [mutation cases](rattle/compiler/cli/scoped/test_suspendcheck.py) | Reconstructed suspension calls, handler scopes and residual rows independently of the emitter's call list. Rejected substituted same-type operations, a missing cancellation request and a self-supporting recursive row. 77 scoped tests passed. Shared lexer, signature parsing and imported types remain trusted. |
| `ad5fb81ec` | [Local kernel recheck](rattle/tests/native_effects/semantics/recheck.sh) | Both kernels passed on the merged revision with prebuilt inputs. Four summaries covering 23 selected statements matched `6ac74b05f` byte for byte. The disposal application is outside those summaries. |
| Disposal regression | [Channel proof](rattle/compiler/cli/requests/Channels.antt.in) and [disposal checks](rattle/tests/native_effects/disposal/check.sh) | Reproduced both failed equations from the hosted run. Preserve captured port groups on stores and same-field address refreshes, then project the requested field on load. The native verdict, cancellation traces and unpolled release checks passed locally. The checker rejected a neighboring port substituted in the linked equation and every existing cleanup mutation. |
| `bf1a8dbfc` | [Mixed path theorem](rattle/tests/native_effects/semantics/src/Mixed.antt) and [both kernels](docs/effect-design/evidence/composable/model-bf1a8dbfc.txt) | Seven model statements reported no axioms. Every finite modeled path preserves safety and bounds direct spend plus disposal under the reservation cap. The suite rejected an extra charge on a wait and an omitted cleanup reservation. This does not decode linked executions. |
| `6ac74b05f` | [Hosted run](https://github.com/by77er/rattle/actions/runs/52485287161) | The disposal example passed theorem and typing checks but failed two linked-call obligations. The hosted kernel comparison was skipped. |
| `ad5fb81ec` | [Invoice binaries](docs/effect-design/evidence/composable/invoice-ad5fb81ec.txt) | Rebuilt the README callback and suspended versions from the merged source with prebuilt inputs. Both passed native verification, exited with zero and matched the earlier local executables byte for byte. The file size difference is 14,312 bytes. Runtime and peak memory were not measured. |
| `5c4ef80bb` | [Direct reply to a suspended call](rattle/tests/native_effects/semantics/src/Mixed.antt) and [local kernel results](docs/effect-design/evidence/composable/model-5c4ef80bb.txt) | Both kernels accepted six model statements with no reported axioms, including `Direct.checked` and `Mixed.resume_checked`. The model suite rejected a one-unit overspend and resumption with stale state. This assumes a safe parked request, a covered direct handler and a sufficient reservation. Concrete frame correspondence and source coverage remain open. |
| `377f7ed0b` | [Invoice walkthrough](README.md#pricing-an-invoice) and [example check](rattle/tests/native_effects/guide.py) | The callback, suspension and nested review programs each passed native verification and exited with zero locally. The walkthrough check reconstructs the third program from the documented edits. The review case checks that cancellation preserves a prior write. |
| `6ac74b05f` | [Local kernel recheck](rattle/tests/native_effects/semantics/recheck.sh) | Both kernels accepted all four groups in a clean worktree with prebuilt inputs. The model, application, reservation and checkout summaries reported no axioms for 4, 6, 8 and 5 selected statements respectively. This does not establish general continuation preservation. |
| `d9e72e5d8` | [Hosted run](https://github.com/by77er/rattle/actions/runs/52474986047), [receipt](docs/effect-design/evidence/composable/ci-d9e72e5d8.json) and [kernel summaries](docs/effect-design/evidence/composable/ci-kernels-d9e72e5d8.txt) | Verified artifact 18129461055 against GitHub's SHA-256. All 27 commands and five pinned library reports passed the revision's validator. All four kernel summaries matched the local run, with 17 selected statements reporting no axioms. Prebuilt inputs were used. |
| `a7300bde3` | [CI retry](https://github.com/by77er/rattle/actions/runs/52436883117) and local recheck | The [earlier run](https://github.com/by77er/rattle/actions/runs/52427770587) passed 27 suites but attempted to execute the toolchain directory. The recheck now pins the compiler path. All four local summaries matched `f730c3ca8` byte for byte, including the checkout check resumed after a workspace restart. |
| `f730c3ca8` | [27 project suites](docs/effect-design/evidence/composable/run-f730c3ca8.json) and [five raw library reports](docs/effect-design/evidence/composable/f730c3ca8) | All suites passed on the same revision as the kernel rechecks, including the payment reply controls. The five reports match the receipt hashes. The standard library and development compiler were prebuilt. |
| `f730c3ca8` | [Combined kernel recheck](docs/effect-design/evidence/composable/kernels-f730c3ca8.txt) | Both kernels accepted the model, nested coroutine, reservation and checkout on one revision. Sixteen statements report no axioms, including three executable verdicts and four checkout quotas. Rebuilding the checkout under the policy gave identical bytes. |
| `72bae75f8` | [Authorization decisions](rattle/tests/native_effects/protocol/README.md) | Nine native checkout paths passed. An altered reply failed its postcondition. Reusing the payment continuation and spending the approval twice failed separately. |
| `21ff97050` | [Dual-kernel summaries](docs/effect-design/evidence/composable/kernels-21ff97050.txt) and [reproduction](docs/effect-design/COMPOSABLE-VERIFICATION.md) | The model, nested coroutine and reservation checks passed in both kernels. Eleven selected statements, including both executable verdicts, report no axioms. This does not recheck the compiler itself. |
| `322cb565f` | [27 local suites](docs/effect-design/evidence/composable/run-322cb565f.json) | One detached source tree passed all project suites, including the linked call and poll proofs, reservation refinement, two pinned libraries and timing runs. The compiler and logic inputs were prebuilt. |
| `a934cdb19` | [26 local suites](docs/effect-design/evidence/composable/run-a934cdb19.json) | The same suites as the first hosted run passed locally, with the same pinned library revisions. |
| `a934cdb19` | [CI run 52410526085](https://github.com/by77er/rattle/actions/runs/52410526085) and [receipt](docs/effect-design/evidence/composable/ci-a934cdb19.json) | All 26 suites passed on the hosted runner. The downloaded artifact matched its GitHub digest. Report hashes were added locally from the original logs and outputs. This run predates the linked proof and reservation suite. |
| `9247f3280` | [Nineteen suites](docs/effect-design/evidence/composable/run-9247f3280.json) | The unchanged detached sources passed with prebuilt inputs. Both pinned libraries, the original and rewritten clients, smoke tests and annotation comparison ran together. Admission, rewrite and economy reports matched the committed reports outside timing and performance fields. This predates the linked call proofs. |
| `240959845`, `b066b9da2` | [Linked call proofs](rattle/compiler/cli/requests/Calls.antt.in) | Scoped native verdicts compare calls and argument locals to the linked program. Poll proofs rebuild the resume switch from the initial body. Swapping the receiver with a value in the certificate fails even with the original theorem and budget. |
| `1eb667031` | [Reservation refinement](rattle/tests/native_effects/refinement/README.md) | The returned answer, resource and explicit request count follow from generated future contracts and the final destructor. Five negative controls. One producer, no general scheduler theorem. |
| `4f1174eba` | [Quoted control proof](rattle/tests/native_effects/correspondence/proofs/Bridge.antt) | The application theorem checks the nested three-site request tree, spill sets, cleanup and provenance against quoted MIR. Sixteen comparator controls plus three false AnTT equations were rejected. |
| `f4a42fd2b` | [Release validation](rattle/bootstrap/release.py) | Checks one revision, both kernels, stages, actual commands, tools and pins. The synthetic test accepted the reference fixture and rejected seventeen mutations. No release receipt yet. |
| `7357be153` | [Manual workflow](.github/workflows/rattle.yml) | Fetch both library revisions by digest and compare reports within the run. Actionlint and both fetches passed locally. |
| `cfaa0c0e2`, `813b5dd64` | [Receiver audit](rattle/compiler/cli/scoped/receivers.py) and [checkout](rattle/tests/native_effects/checkout/README.md) | Three substitutions pass projected MIR but fail the lexical check. AnTT checked eleven and twelve handler arguments in the two native checkout bundles. |
| `70ea311b1` | [Capture comparison](rattle/tests/native_effects/correspondence/README.md) | Eight fields in four environments, wrapper cleanup and sixteen negative controls. The [trust audit](docs/effect-design/COMPOSABLE-VERIFICATION.md) covers kernel, logic, compiler and axiom changes. |
| `28d79f765` | [Suspended lowering](rattle/tests/native_effects/semantics/src/Suspension.antt) | AnTT checked 26 declarations including cancellation from every parked phase, ownership across releases and prefix cost. The model assumes a relation on resources and terminating destructor transitions. |
| `a348a535c` | [Nested disposal](rattle/tests/native_effects/disposal/README.md) | Two native verdicts, six completion and cancellation runs, four unpolled cleanup counts and nine rejected obligations. Exact counters require enclosing guards borrowed by callbacks. A moved closure may expose a weaker drop contract. |
| `1f83ba1f8` | [Packed MIR comparison](rattle/tests/native_effects/correspondence/README.md) | Eighteen functions and sixteen declarations matched handwritten Rattle. Three pending states, inline storage, resume and cleanup targets checked. Nine negative controls passed. The comparator was built directly, outside Bazel. |
| `635abde8f` | `bash tests/native_effects/resumable/storage.sh` | Explicitly pinned recursive links checked on return and cancellation at depth 16. The MIR checks detect a missing pin and two unnecessary wrapper frames. Boxing leaves stack depth during poll and disposal unbounded. |
| `e1b090fe8`, `0ecd0fd7e` | [Answer composition](rattle/tests/native_effects/answers/README.md) and [replay](rattle/tests/native_effects/multishot/README.md) | Six nested paths and nine answer mutations. Suspended answers are inspected by return clauses. The replay suite now uses the checked driver for all five inferred sites. |
| `1e4f59102` | [Concurrent ledger](rattle/tests/native_effects/protocol/README.md) | All six admission orders, arbitrary prefix cuts, two amounts, twenty executions and six rejected proofs. Settlement runs after the join. |
| `9247f3280`, `4fee3bc2a` | [Request summaries and iteration](rattle/tests/native_effects/semantics/README.md) | AnTT checks reusable per-function bounds, shrinking fuel and feasible branch maxima. The paired cancellation and replay example costs two writes despite a conservative four-write estimate. |
| `48a7a04ad`, `c013508b7` | [Checkout native policies](rattle/tests/native_effects/checkout/README.md) | The deterministic and Linux builds passed the audited native meter. Duplicating a silent audit needs two credits with an identical 78,976-byte executable. The Linux policy includes two checkouts and one report. A changed descriptor fails its primitive ceiling. |
| `4414ac758` | [Direct lowering theorem](rattle/tests/native_effects/semantics/src/Lower.antt) | Equality of answers and state and transfer of handler contracts in the typed model. Erasing an installation fails the theorem. The two-crate Tap client passed initial and all-thread verdicts with identical executable bytes. |
| `85015f0b7`, `5deb86621` | [Scheduled retry workload](rattle/tests/native_effects/workload/README.md) and [steady measurements](docs/effect-design/evidence/composable/steady.json) | Four pinned library proofs, five rejected controls and seven successful runs with context restoration and suspended permits. Twenty paired unproved timing runs showed roughly 1.4 million admissions per second on each variant. No speed ranking. |

Use a fresh output path on every check. The direct and suspension passes now compose in one invocation. Their refinement to MIR has not been established.

## M1 — Semantic foundation

### E01 · Semantics and reference interpreter
Dependencies — none.

- [x] Model requests with operation-indexed response types, return, sequencing and deep interpretation in AnTT.
- [x] Check direct interpretation, protocol preservation, effect discharge and request accounting laws for the model.
- [x] Specify instances, shadowing, forwarding, reinstatement and the continuation extent across calls.
- [x] Distinguish completion, finite suspended prefixes, divergence and cancellation with explicit ownership obligations.
- [x] Run a deterministic interpreter on the E02 cases and compare traces to their expected results.

### E02 · Acceptance corpus and baselines
Dependencies — none.

- [x] Pin the compiler baseline above, service at `789d9fb93e6ef798697026e61920ef11f444fd8e` and async at `9760a3cc0c571c3e7591f9cf216fabe855634e33`.
- [x] Exercise clock, logging, storage, distinct instances, recovery, retries, choice, generator, async, guard, transaction and checkout.
- [x] Pair each guarantee with a mutation rejected for the intended reason. Separate original code, refactored controls and effect variants.
- [x] Reproduce verification, annotations, handler arguments, bounds, proof work, build time, binary size, allocations and runtime measurements with one command.

### E03 · Resolved representation
Dependencies — E01, E02.

- [x] Retain request locations, operation names, instance names and inferred handler requirements in an inspectable prototype.
- [x] Assign stable resolved identities across aliases, shadowing, generic substitution, modules and separate compilation.
- [x] Consume matching exports in typing, proof generation, diagnostics and the request checker. Reject stale and ambiguous identities.
- [x] Preserve existing contracts and account for any change in trusted code.

## M2 — Scoped effects

### E04 · Declarations and requests
Dependencies — E03.

- [x] Express a receiver-free clock declaration and `perform Clock.now()` in the scoped prototype.
- [x] Check generic and multi-operation effects, borrowed arguments/results and operation pre/postconditions.
- [x] Check imports, exported requirements and compatibility with trait implementations. Reject invalid arguments, results and missing operations.

### E05 · Direct-return handlers
Dependencies — E04.

- [x] Install handlers over blocks with owned, shared, mutable and captured state. Evaluate each binding once.
- [x] Reject incomplete implementations, mismatched contracts, invalid lifetimes and escaping handler references.
- [x] Retain handler permissions and compare specialized code and allocations with manually passed handlers.

### E06 · Operation contracts
Dependencies — E04.

- [x] Prove a generic caller from an operation signature alone, then substitute two independently compiled conforming implementations.
- [x] Reject a cross-crate handler that returns zero in violation of the operation’s identity law.
- [x] Reject stronger preconditions and alternate paths around obligations.
- [x] Preserve mutable loans, linear consumption, termination and panic guarantees across substitution.

### E07 · Transitive propagation
Dependencies — E05, E06.

- [x] Elaborate the clock request through two ordinary calls without visible handler parameters. Check its Rattle theorem.
- [x] Propagate a shared operation through a separately compiled generic provider to a checked client.
- [x] Exercise recursion, mutual recursion, trait calls and multiple effects across crates.
- [x] Reject outstanding requirements at closed boundaries with a call path and original source span.
- [x] Compare generated behavior, contracts, lifetimes and code size with explicit passing.

### E08 · Nesting and instances
Dependencies — E07.

- [x] Exercise shadowing, restoration and two live store instances. Reject conflicting loans of the same store.
- [x] Verify independent effect order and restoration through nonlocal exits.
- [x] Forward residual requests to the correct outer handler and delegate intentionally without accidental self-recursion.
- [x] Check escaping references, state restoration on scope exit and operation laws through nesting.

## M3 — Inference and abstraction

### E09 · Inference
Dependencies — E07.

- [x] Solve a finite monotone system of shared and exclusive requirements for direct calls in the prototype.
- [x] Cover sequencing, branches, indirect calls, closures, destructor effects, generic arguments, recursion and dependent permissions.
- [x] Separate unknown from empty. Enforce declared ceilings, reject failed proofs and expose inferred requirements in diagnostics.

### E10 · Open effect rows
Dependencies — E08, E09.

- [x] Propagate a named callback’s handler requirements through a generic callable parameter. Eliminate a locally supplied logger.
- [x] Infer and quantify over callback requirements. Unify multiple open tails and closed rows, including generic traits and separate compilation.
- [x] Define duplicate and instance constraints. Reject incompatible rows and unsafe generalization of mutable state.
- [x] Retain receiver- and argument-dependent permissions. Compare middleware and async combinators.

### E11 · Elimination
Dependencies — E08, E10.

- [x] Check partial and full interpretation, preserving unrelated requirements and open tails across crates.
- [x] Verify handlers can introduce effects. In particular, file logging must retain the write requirement.
- [x] Reject lost permissions through unification, forwarding or nested interpretation.

### E12 · Annotation economy
Dependencies — E09, E10, E11.

- [x] Record implications for forwarding, generic bounds, callback permissions, panic, confinement, termination and domain guarantees.
- [x] Check that a silent function allowed to write retains its confinement. Verify panic exclusion without inferring termination from silence.
- [x] Remove redundant annotations only after checking independent clients. Preserve explicit public ceilings and explain failures.
- [x] Measure changes on both libraries, including displaced annotations and helper code.

## M4 — Resumable control

### E13 · Typed suspension representation
Dependencies — E01, E03.

- [x] Represent multiple suspension sites, typed responses, live locals, partial moves, loans, environments and cleanup obligations.
- [x] Reject invalid site/reply combinations. Lower a checked state machine into MIR with no mandatory heap allocation for bounded storage.
- [x] Compare with coroutine lowering and establish source-to-frame state correspondence.

### E14 · Single-shot continuations
Dependencies — E07, E13.

- [x] Capture successive requests in a block. Verify typed replies, mutable and shared loans, and resumed postconditions.
- [x] Require linear consumption on normal return, permit lawful disposal, reject loss and double resumption.
- [x] Reproduce lexical examples without requiring manual closure construction.

### E15 · Cross-function suspension
Dependencies — E14.

- [x] Resume `read` with 41 under `parse` and observe 42 after unwinding the intervening frames.
- [x] Preserve live locals, moves and exclusive loans across multiple callers and suspension points, including generics, traits and separate crates.
- [x] Define storage for recursion, reject escaping references and eliminate unnecessary frames for direct returns.

### E16 · Cancellation
Dependencies — E15.

- [x] Dispose of every captured value exactly as its type permits. Check nested cleanup order and cancellation postconditions.
- [x] Reject a linear capture that could be abandoned, a duplicate move and assignment through a suspended loan.
- [x] Reject lost linear resources, double cancellation and use after cancellation. Release loans correctly.
- [x] Charge cleanup effects. Distinguish blocking cleanup from completed cleanup on guard, reservation and refund cases.

### E17 · Answer types
Dependencies — E15.

- [x] Distinguish response, computation result and handler answer. Infer unambiguous types and check return clauses.
- [x] Verify non-resumption, inspection of resumed answers, borrowed results and composition of transformations.
- [x] Demonstrate error, state and writer handlers with transformed result types.

## M5 — Composition

### E18 · Composing resumable handlers
Dependencies — E11, E16, E17.

- [x] Verify deep reinstatement, forwarding through intervening frames, re-performance and explicit instances.
- [x] Reject overlapping mutable reentry. Preserve handler state, cleanup context, residual effects and nested answer types.
- [x] Compare traces against E01. Record whether shallow handlers warrant separate semantics.

### E19 · Async and generators
Dependencies — E13, E15, E16, E18.

- [x] Check a generator with two operation types, retained mutation, early cancellation and a transformed result.
- [x] Demonstrate shared suspension machinery for nested await, a generator and an effectful task.
- [x] Preserve pinning, wake behavior, Pending/Ready/finish contracts, handler lifetimes and cancellation restrictions.
- [x] Reject unsafe cross-thread transfers. Run the async suite and explain remaining specialized machinery.

### E20 · Multi-shot disciplines
Dependencies — E16, E17, E18.

- [x] Infer safe invocation bounds over all captured frames and handler state. Demonstrate shared and sequential mutable resumption.
- [x] Verify retained mutation and preconditions between calls. Reject duplicate linear values, exclusive loans and unsafe reentry.
- [x] Account for cleanup per branch. Prove sufficient conditions for independent replay or explicitly reject unsupported replay with counterexamples.

## M6 — Verification

### E21 · Stateful protocols
Dependencies — E06, E18.

- [x] Verify abstract state transitions and invariants over request histories independently of handler representation.
- [x] Check one-time settlement, release on cancellation before settlement, approval ordering and a shared refund ceiling.
- [x] Verify release during suspension with a live reservation, including failures after approval.
- [x] Verify nesting, synchronization and concurrent histories. State assumptions on external systems explicitly.

### E22 · Quantitative effects
Dependencies — E11, E18, E20 multiplicity model, E21.

- [x] Compose sums, feasible branch maxima, loop measures, recursion and input-dependent bounds using exported summaries.
- [x] Account for nested requests, repeated resumption, failed attempts, cancellation, cleanup and spawned tasks under explicit scopes.
- [x] Preserve the silent-request regression and link abstract bounds to the executable. Fail closed on unsupported accounting.
- [x] Demonstrate per-instance, per-computation and whole-program bounds across crates without full reanalysis at each call.

## M7 — Integration and release

### E23 · Library integration
Dependencies — E12, E18, E19, E20, E21, E22.

- [x] Check the four original library crates and compare scoped and explicit admission clients on pinned sources.
- [x] Check unchanged and rewritten service, async core, runtime and kit with independent callers and matched negatives.
- [x] Exercise middleware, authorization, clocks, task context, scheduling, retries, cancellation and suspended resources without manual environmental threading.
- [x] Compare domain and supporting code, generic bounds, annotations, proof effort, build and verification times, sizes, allocations, throughput and latency.
- [x] Explain differences and identify where ordinary traits remain preferable.

### E24 · Soundness and release
Dependencies — E01 through E23.

- [ ] Establish type preservation, handler resolution, elimination, behavioral substitution, ownership and cost soundness for the direct fragment and its composition with suspended code.
- [ ] **E24-P** Prove [continuation preservation](#e24-p--continuation-preservation) from the accepted source program to the linked implementation, including suspension, resumption and cancellation.
- [x] Check correspondence to MIR. Audit trusted components and every axiom change.
- [ ] Run clean compiler verification, bootstrap, optimized byte comparison, both independent kernel checks, regressions and both library suites on one revision.
- [x] Reproduce the checks in CI. Publish stable syntax, inference rules, diagnostics, tutorial, reference, migration guide and limitations.

The CI check above covers the opt-in project suites and dual-kernel application checks. The [version 1 guide](docs/effect-design/COMPOSABLE-GUIDE.md) defines the source compatibility baseline. [Guide checks](rattle/tests/native_effects/guide.py) tie ten examples and the Tap policy to their tested fixtures. Compiler release verification is tracked separately and remains open.

#### E24-P · Continuation preservation

For every accepted program in the supported fragment, prove that each
execution of the generated code corresponds to a permitted source execution
under the same inputs, handler contracts and scheduling assumptions. Internal
polls may take extra steps. They must preserve the observable trace, answer
or cancellation, ownership obligations, primitive permissions and abstract
request bounds. A source termination guarantee must survive lowering under
its stated assumptions.

These six steps refine a single E24 acceptance check. Each step depends on
the preceding ones. Record the checked statement and revision before marking
a step complete.

  - [ ] P1 Define the typed source semantics and validate the complete translation against the actual source and quoted linked bodies. Cover all accepted constructs or reject unsupported input before certification. No unproved premise may assume that the frontend selected the right sites.
  - [ ] P2 Establish the initial state relation. Relate source bindings, live loans, continuation multiplicity and handler stacks to arguments, closures, split endpoints and frame fields, including shadowing, forwarding and calls across crates.
  - [ ] P3 Prove step correspondence through every reachable poll and resume arm. Preserve payloads, handler selection, replies, retained mutations and answer transformations. Account for pending steps and show that internal steps cannot introduce divergence where termination was promised.
  - [ ] P4 Prove ownership and cleanup on return, refusal, cancellation before the first poll and cancellation at every suspension. Preserve pinning, exclusive loans and exactly-once disposal. Check each supported replay discipline and exclude unauthorized duplication.
  - [ ] P5 Relate each publication, dispatch, relay and response to the source trace. Prove the handler contracts and per-operation bounds along every path, including retries, silent requests and cancellation. Distinguish local dispatch from a forwarded publication.
  - [ ] P6 Compose P1–P5 into a general preservation theorem checked by both kernels with no new axioms. Exercise the theorem on nested and cross-crate clients. Require rejection of altered captures, resume targets, cleanup, replies and budgets, and record the remaining trusted inputs.

The [ordinary function checks](rattle/tests/native_effects/continuations/local/README.md#from-typed-functions-to-linked-code)
compare declarative lowering with the linked definitions for the refund,
nested and cross-crate clients. The cross-crate check also matches the
request and both helper calls to source-derived spans. Under typed entry
and layout conditions the [reader](rattle/tests/native_effects/continuations/local/Publication.antt)
calls the linked adapter and forwards either reply. The parser increments
a successful byte and propagates cancellation. The [client proof](rattle/tests/native_effects/continuations/local/Client.antt.in)
now checks the seven entry contexts and both closure layouts. The
[physical poll proof](rattle/tests/native_effects/continuations/erasure/poll/Physical.antt)
uses synchronized world memory through a save and reload. P1–P6 remain
open until these results compose across the accepted language.

The [cross-crate execution](rattle/tests/native_effects/continuations/local/README.md#a-complete-execution-of-the-cross-crate-read)
now has a checked family of Rattle machine runs. The seven calls and eleven memory
operations use the same event trace. All three allocations are released.
Five false claims fail verification. The source replies and request count
agree for arbitrary frame addresses within the pointer bounds. The proof
constructs a terminating run for each successful replay of that script.
It discharges the replay premise for every legal placement of the three
stack objects. The [cross-crate path proof](rattle/tests/native_effects/continuations/local/README.md#every-returning-schedule-of-the-cross-crate-read)
now uses the addresses chosen by each run. The compiler checked all
normal returns against the source reply and charge for this client.
The active step bound holds across all placements. The machine has no
live stack objects at the final return node. A [call-entry meter](rattle/tests/native_effects/continuations/local/Meter.antt)
checks every finite prefix, including calls still waiting for a reply.
Independent replay of these stronger linked proofs is pending.

The [mixed action table](rattle/tests/native_effects/continuations/source/DirectAction.antt)
preserves direct contracts, charges and ordered mutations with arbitrary
suspended entries. The linked eight-read service checks this result at
one placement. Its caller and counter remain modeled.
[Linked replay](rattle/tests/native_effects/continuations/source/direct-action-kernels.txt)
passed both kernels at `a003ae2ae`.
The [caller proof](rattle/tests/native_effects/continuations/source/ActionMixed.antt)
matches finite paths in both directions, including cancellation during
a wait. It preserves the reply, state and budgets at dispatch boundaries.
The [method proof](rattle/tests/native_effects/continuations/source/Service.md#inside-a-direct-method)
separates publication, mutation and reply. For the eight-read service,
the native verdict matches a reachable cursor and exact charge at every
cut. [Both kernels](rattle/tests/native_effects/continuations/source/cursor-kernels.txt) passed at `2539bbac1`.
The continuation from each cut completes the modeled handler under the
original reservation. The eight-read verdict connects this remaining
work to the machine entry count.
[Both kernels](rattle/tests/native_effects/continuations/source/cursor-continuation-kernels.txt)
checked the eight-read continuation at `7cbc37438`.

The [direct service proof](rattle/tests/native_effects/continuations/source/Service.md)
connects inferred helper arguments to a parked caller in the C1 semantics.
It preserves the result, state and charge for this direct grammar. A
[linked execution](rattle/tests/native_effects/continuations/source/DirectThread.antt.in)
checks all eight direct replies against the compiled sample's initialized
memory. Its returned byte and measured entry count satisfy the
modeled caller's resume condition. At that one static placement every normally returning schedule
agrees on the result, ordered replies and charge. Stack or table exhaustion
may stop execution early, and scheduler pauses are unbounded. Both kernels
checked the [general path proof](rattle/tests/native_effects/continuations/source/world-evidence.txt).
Both also passed the [linked budget proof](rattle/tests/native_effects/continuations/source/direct-path-kernels.txt)
at `7ce0528cd`. The later caller proof awaits independent replay.

The nested compiled read client also reaches a machine return with nine stack
blocks released. At `e3cff1346` the compiler checked reply order and
stack retirement across all returning schedules of both nested clients.
At `1d9f416bc` each handler has a separate budget. Two requests to
the same handler can break this proof even if the total is still three.
Neither result covers arbitrary mixed MIR.

The [charged cross-crate client](rattle/tests/native_effects/continuations/source/charged-client.md)
ties a caller-owned byte to the source charge. The compiler checked
the order of all 17 memory operations on every returning path,
including the write before dispatch. Even an unfinished execution follows
the byte access and dispatch timeline up to its stopping point.
For the direct and charged clients, each prefix also matches the source
request and reply sequence, even
when execution stops inside the handler. Every prefix respects the request
bound over all legal placements. The [read protocol](rattle/tests/native_effects/continuations/source/ReadProtocol.antt)
proves that consumed and remaining request costs sum to the source
cost for any prices by handler depth, given a matching prefix.
Charging twice or ignoring the depth breaks the proof.
[Both kernels](rattle/tests/native_effects/continuations/source/charged-protocol-kernels.txt)
checked the charged client's linked protocol at `11f6ebd4b`. All 38
selected statements reported no axiom dependencies.
The [composition theorem](rattle/tests/native_effects/continuations/source/Preservation.md)
uses a checked path for every allocator choice, a legal returning
execution and a uniform bound on active steps. The charged client
supplies all three premises. Its native verdict checks the source exit
against the actual return from main, including the short-circuit case.
[Both kernels](rattle/tests/native_effects/continuations/source/charged-kernels.txt)
checked the combined charged proof at `90683b2bd` on 801,330 items.
All 42 selected statements were free of axiom dependencies. This
predates the independent typed history check. The later native decoder
recovers the reply and parser result from the very run that updates
the counter, including the short-circuit path for 255. The general transformation
still requires proof for other programs.

The cancellation driver also has a complete linked execution and eight
driver cases. `a3b52a378` checks the calls, awaits, drops and bindings of
the eight driver bodies. `ae645a000` follows saved frame contents,
receiver pointers and flag accesses on those paths at one placement. These
examples leave general preservation open. The [joint check](rattle/tests/native_effects/continuations/erasure/ownership/driver-evidence.txt)
at `ae645a000` passed both kernels on 801,832 items with 91 selected
statements free of axiom dependencies.

Current evidence includes the [translation audit](rattle/compiler/cli/scoped/suspendcheck.py),
[linked channels](rattle/compiler/cli/requests/Channels.antt.in),
[poll transitions](rattle/compiler/cli/requests/Calls.antt.in) and
[reservation proof](rattle/tests/native_effects/refinement/README.md).
These checks cover specific transformations and examples. The general
theorem remains open.

## Final acceptance program

Use one unchanged checkout computation under production, deterministic test and nested audit interpretations. Prove that every successful receipt matches its order, expiry precludes authorization, the right amount is authorized at most once, persistence follows approval and failures preserve the protocol. Demonstrate cancellation and rejection of duplicate payment continuations. Prove the test boundary excludes unauthorized I/O, the production boundary retains its primitive limits and neither has an outstanding request. Check handler substitution and the final executable within the audited trust boundary.
