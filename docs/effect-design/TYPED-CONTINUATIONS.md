# A shared continuation foundation for Rattle

This is the implementation tracker for the shared continuation project on `main`. The [existing release obligations](../../EFFECTS.md#e24-p--continuation-preservation)
remain open. A new backend must earn its own evidence.

Start with a private, typed description of a suspended computation. Give it
two clients. Async drives it with a context and exposes `Future`. A handler
can instead supply a typed reply or cancel. Keep ordinary direct operations
as trait calls. Do not transform unaffected synchronous functions.

Rattle already [tracks frame variables](../../rattle/compiler/body/src/ranged/coroutine.rt),
[constructs proof terms](../../rattle/compiler/proving/proof-terms/src/handles/coroutine.rt)
and [emits create, poll, finish and drop](../../rattle/compiler/lower/src/coroutine.rt).
The [frame emitter](../../rattle/compiler/lower/src/emitter/frame.rt) and
[resume dispatch](../../rattle/compiler/backend/codegen/optimizing/lowering/src/coroutine.rt)
are the first places to look for reusable implementation and proofs. There
is no general handler-facing continuation primitive there today.

## Progress

**6 of 9 deliverables accepted.** Implementation and focused checks proceed
together. Full compiler verification, the clean bootstrap, optimized byte
comparison and release-wide kernel checks run once the implementation is
ready at C8. Existing release criteria still apply. The [E24 tracker](../../EFFECTS.md)
records the separate source preservation obligations.

| Work | Depends on | Status | Evidence required before closing |
|---|---|---|---|
| C0 Reference | — | [Accepted](../../rattle/tests/native_effects/continuations/README.md) | Pinned inputs, equivalent request traces, ordinary control yielding on each attempt and reproducible timing |
| C1 Semantics | C0 | [Accepted](evidence/composable/model-d025c77fe.txt) | Checked rules and distinguishing traces |
| C2 Frame plan | C1 | [Accepted](#c2-extract-the-shared-frame-representation) | Complete site inventory and binding relation |
| C3 Ownership | C2 | [Accepted](#c3-verify-one-shot-ownership-and-disposal) | Consumption, loans, pinning, cleanup and negative controls |
| C4 Async | C3 | [Accepted](#c4-route-existing-async-through-the-shared-representation) | Existing future semantics and library compatibility |
| C5 Effects | C3 | [Accepted](#c5-implement-native-one-shot-effect-dispatch) | Local one-shot transfer and protocol cost checks |
| C6 Preservation | C4, C5 | In progress | Composed proof over linked code and P1–P6 evidence |
| C7 Resume | C6 | Pending | Typed answer return, cancellation and scoped borrowing |
| C8 Release | C6, C7 | Deferred until implementation | Verified optimization, performance gates and full release evidence |

C0 starts with three parallel tasks. One team builds the matched future
control, another records the toolchain and library inputs, and a third
builds the paired timing harness. The existing [settlement measurements](../../rattle/tests/native_effects/settlement/results/)
provide context. The ordinary future in those results suspends only on
the selected attempt and cannot serve as the matched control. C4 and C5
can proceed independently once C3 passes.

### C0 implementation notes

- [x] `e1b5fa7bb` adds the [input manifest](../../rattle/tests/native_effects/continuations/reference.py)
  and [paired measurements](../../rattle/tests/native_effects/continuations/samples.py).
  Fourteen focused tests passed. The timing harness requires at least 30
  pairs over multiple runs and reports samples under 50 ms as inconclusive.
  Recording inputs establishes their identity. It does not certify them.
- [x] Verify an ordinary future that suspends at every attempt.
- [x] Freeze reference binaries and fixtures, reproduce outputs and request
  traces, then record the measured control with its exact input manifest.
  At `a223f9ddd` all eight native verdicts passed. Channel/future median
  ratios were 1.63 for cancellation and 1.61 with refunds. See the
  [reproduction commands and raw evidence](../../rattle/tests/native_effects/continuations/README.md).

## Deliverables in dependency order

### C0. Freeze the reference and the measurements

Record the source, compiler, core, proof tools, flags, library pins and
hardware. Retain the current channel backend as a selectable reference.
Run the same source on each backend. Include ordinary direct calls, an
ordinary future and an explicit stop signal as additional controls.

**Acceptance.** Reproduce native verdicts, output and traces. For cancellation
add a future that yields on *every* attempt, including successful ones.
The [current control](../../rattle/tests/native_effects/settlement/async_control/checkout.rt)
waits only at the selected attempt. Comparing it to a handler that observes
every attempt cannot isolate dispatch overhead.

### C1. Specify the observable semantics

Depends on C0. Define typed operation instances with payload and reply
families, a handler delimiter, a result type and a cancellation contract.
Specify evaluation order, which handlers are reinstalled on resume, which
environment handles a clause, forwarding, return clauses and refusal. Define
a trace of publications, replies, mutations, cancellation and cleanup.
Distinguish a new request from relaying an existing one. Keep external
wakeups visible to the scheduler and hide only internal bookkeeping steps.

**Acceptance.** Both kernels check the semantics on immediate reply,
cancellation, nested shadowing, forwarding and answer transformation.
Examples with identical final values but different charges or destructor
order must be distinguishable. State the totality and scheduling assumptions.
Use the [mixed model](../../rattle/tests/native_effects/semantics/src/Mixed.antt)
as a starting point and label every remaining source correspondence premise.

At `d025c77fe` both kernels checked 5,904 items. All 36 selected
statements reported no axioms. The [checked examples](../../rattle/tests/native_effects/semantics/README.md#what-a-suspended-call-exposes)
include refusal in a clause and cancellation before polling. The negative
controls reject a second charge for a relay, a hidden wake, an incorrect
instance selection and reversed cleanup. The source and scheduler
correspondence assumptions remain open for the binding and preservation
work.

### C2. Extract the shared frame representation

Depends on C1. Introduce an internal typed frame plan with entry, suspension
sites, saved locals, live loans, active handlers, recovery labels, drop flags
and terminal states. Each site carries its reply type and its cleanup plan.
Bind site identifiers to resolved source and the linked body. A frame may
stay in place when control transfers. An exclusive capability to resume it
can move without moving a pinned value.

**Acceptance.** Reconstruct the complete set of sites from the typed input.
Prove the initial binding relation and reject missing sites, wrong labels,
aliased live slots, changed instance identities and invalid cross-crate
summaries. Map every accepted construct or issue a diagnostic before
certification. These are the source and binding obligations of P1 and P2.

- [x] `3746608c2` reconstructs the [suspension input](../../rattle/compiler/cli/scoped/source_inventory.py)
  from producer sources. All 97 scoped tests passed, including a dependency
  that changed the instance but preserved the signature.
- [x] `d53ded494` proves [initial binding](../../rattle/tests/native_effects/semantics/src/FrameCheck.antt)
  **given** resolved tag tables and source and linked block lists. The checker
  constructs the certificate and rejects aliases even if the lists agree.
  [Both kernels](evidence/composable/model-d53ded494.txt) checked 6,087 items.
  All 47 selected statements reported no axioms.
- [x] `1af922734` rejects clobbering a restored local even when the matching
  save uses the same local. The nested program passed and the damaged
  transition failed in the linked verdict.
- [x] `758a65cd7` checks [typed linked sites](../../rattle/tests/native_effects/correspondence/README.md#checking-generated-polls-at-link-time).
  Five nested polls and seven reservation polls passed focused checks.
  Both executables matched the existing binaries. Changing recovery tags
  to zero failed the linked equality. The poll list still comes from MIR.
- [x] `a30fa1b6b` reconstructs ordinary awaits, kept variables and drop
  flags from the compiler's [typed bodies](../../rattle/compiler/cli/requests/src/coroutines.rt).
  The [linked verdict](../../rattle/compiler/cli/requests/Binding.antt.in)
  checks recovery labels, child and reply locals, and exact storage.
  The linear fixture checks absence at the derived drop ID. Other frames
  restore the same suspended storage for cancellation. This checks the
  prefix of the cleanup arm. It leaves the destructor behavior to C3.
- [x] `722888300` matches [generated awaits](../../rattle/compiler/cli/scoped/await_spans.py)
  to typed UTF-8 spans. Across nine fixtures 48 of 48 sites matched.
  The nested executable was byte-identical before and after the checks.
  AnTT rejected changing just the expected reply local or field.
- [x] `40c71d000` derives poll local types and method selection from
  [compiler lowering equations](../../rattle/tests/native_effects/continuations/erasure/FrameTypes.antt).
  [Both kernels](evidence/composable/erasure-40c71d000.txt) checked 6,782 items.
  These theorems assume successful declarative lowering. The focused
  project omits four unrelated storage submodules of the Types spec.
- [x] `6da7d1091` checks [cross-crate recovery](../../rattle/tests/native_effects/correspondence/cross_crate.py).
  The input parser and its caller both use state 1. The two poll IDs
  distinguish them. Reusing an edited summary failed before publication.
- [x] `871dc6ed7` records local lifetime joins in the [typed plan](../../rattle/compiler/cli/requests/frame_plan.py).
  A [reborrow](../../rattle/tests/native_effects/correspondence/loans.rt)
  survives one await and ends before the next. Moving the write before
  the branch fails. The automatic derivation omits by-hand choices and
  does not establish safety of all escaping loans.
- [x] `1269a5c0c` checks the lexical handler stack against the port routes.
  The return and cancel clauses run outside their own handler. `0c1dbac8b`
  follows macro origins to the generated source. Two `branches!` fixtures
  had failed with expansion-local offsets. Both now match the typed input.
- [x] `79c6b01e3` proves [poll lookup and local typing](../../rattle/tests/native_effects/continuations/erasure/Published.antt)
  from the verified program, lowering and placement. Uniqueness follows
  from the program's existing typing guarantee. [Both kernels](evidence/composable/published-79c6b01e3.txt)
  checked 8,902 items. The three selected statements reported no axioms.
- [x] `23cc583e1` checks [nine pinned library inputs](../../rattle/tests/native_effects/continuations/LIBRARIES.md).
  Recording 49 frames, 62 awaits and 117 loan origins left the MIR
  projection byte-identical. This measures extraction compatibility.
- [x] `c23911dbc` instantiates the [placement proof](../../rattle/tests/native_effects/continuations/erasure/Placement.antt)
  for two ordinary coroutines in the loans fixture. Changing a recovery
  label breaks lowering. `43dd4fce4` checks lowering for the generated
  `input::parse` body with an imported witness. These checks still take
  the [typed quotation](../../rattle/tests/native_effects/continuations/erasure/quote/) as input.
- [x] `a1a9a1457` rejects an await moved to a different nesting depth
  within the same function. Constructor ancestry matched 80 sites in 16
  fixtures. This check alone cannot distinguish siblings at equal depth
  or identify the caller of an ordinary closure.
- [x] `9921a2116` adds the exact typed creation span to the ancestry
  check. Swapping two otherwise identical siblings now fails. The
  compiler still supplies the span and the macro expansion trace.
- [x] `b44c7aa88` checks the entire [constructor and finish method](../../rattle/compiler/cli/requests/Binding.antt.in)
  against the poll and typed parameter count. Five nested and seven
  reservation polls passed. Both executables matched their predecessors.
  Substituting a different argument count failed at the linked entry.
- [x] `3591199db` matches the generated [parse provider](../../rattle/tests/native_effects/continuations/erasure/Parse.antt)
  to the linked frame, constructor, poll, finish and drop methods.
  The cross-crate client returned the same result with byte-identical
  code. Substituting the child method witness failed the proof.
- [x] [Focused kernel results](evidence/composable/frame-binding-871dc6ed7.txt)
  cover the program, typed sites, resumes, field bindings and cancellation
  storage. Both kernels passed 801,583 items for the nested application
  and 802,300 for the reservation application. All ten selected statements
  reported no axioms. The staged inputs predate the following changes.
- [x] `0af82ed00` checks the restoration of parameter fields and their
  flags on first poll and unpolled cancellation. Thirteen mutations fail,
  including changing a loaded parameter to a resident field address.
- [x] `73f886e1a` checks the enclosing closure method. `bde2e6a18` checks
  independent channels in two sibling closures called in reverse order,
  including a repeat invocation. This establishes static scope.
- [x] [Frame lookup](evidence/composable/locate-d22696d72.txt),
  [method lookup](evidence/composable/methods-0ae3355b5.txt) and
  [cleanup dispatch](evidence/composable/cleanup-829092295.txt) derive
  linked equations from the verified program and checked placement.
  Both kernels passed 8,974 items at `829092295`. The six selected
  statements reported no axioms. The cleanup theorem identifies the
  exact code to execute. Its dynamic ownership obligations belong to C3.
- [x] `31b0bf6ac` checks seven [stored coroutines](../../rattle/tests/native_effects/continuations/erasure/quote/)
  including three in the nested program. Changing an inferred lifetime
  leaves lowering possible but fails typed equality. This still trusts
  extraction, the reconstructed backing arrays and the restricted item
  environment.
- [x] [The loans application](evidence/composable/link-c23911dbc.txt)
  passed both kernels on 798,240 items. The seven selected statements
  include the program theorem and both lowered and linked polls.
- [x] [Entry](evidence/composable/link-8c92f2df9.txt) and
  [dispatch](evidence/composable/link-31da8f6d1.txt) identify the
  constructor, pending storage and the arm selected by each tag.
  Both kernels passed 9,053 items at `31da8f6d1`. The eight selected
  statements reported no axioms. This determines which code runs,
  leaving the effect of running that code to the execution proof.
- [x] [Compiler language items](evidence/composable/link-d0e12218f.txt)
  were checked for seven stored bodies. Both kernels passed 543,390
  items. The 62 selected statements cover the two general storage proofs,
  seven bodies, seven metadata tables, 39 slots and seven full lowerings.
  The compiler rejected a substitution of finish for poll.
- [x] [FromStored.initial](../../rattle/tests/native_effects/continuations/erasure/FromStored.antt)
  transports placement to the stored body using typed equality and
  agreement on lowering. [Both kernels](evidence/composable/link-18eac1af3.txt)
  passed 543,268 items with no axioms for the three selected statements.
  The first route needs a verified program, the actual lowering contract,
  append-only growth and the final producing crate. The second needs
  the verified program, typed and machine equalities and checked placement.
  Neither derives the stored inputs from the original source.
- [x] [Label checks](evidence/composable/link-c5b489e34.txt) prove dispatch
  targets exist at the expected ordinal. Both kernels passed 9,162 items
  and all 13 damaged examples failed as expected.
- [x] [Driver placement](evidence/composable/link-13e48bf97.txt) and
  [concatenated batches](evidence/composable/link-7e34abcdb.txt) derive
  method lookup from the lowering plan, selected body and verified program.
  Both kernels passed 543,966 and 544,115 items respectively. All seven
  selected statements reported no axioms.
- [x] `1801d8e76` rendered 115 bodies across 37 fixtures with the
  [reader inventory](../../rattle/tests/native_effects/continuations/erasure/quote/).
  This includes settlement variants and the pinned library workload.
  Rendering measures reader coverage. Only the examples with linked
  verdicts below establish placement.
- [x] `f39cf92fd`, `d0543a43d` and `e60892003` combine the compiler
  and application checks and replay the source before publication.
  The [cross-crate check](../../rattle/tests/native_effects/continuations/erasure/)
  covered four creators in three crates. The executable returned zero
  with SHA-256 `004bf970c2d2cbd0de98a68b54ca534eedade3251775c50adeba8e01fd3ac15b`.
  Ten stale artifact tests passed. Replay still trusts the front end
  and the quotation shared by two AnTT projects.
- [x] `cb1eaee52` checks distinct compiler field positions for all
  simultaneous captures, saved locals and flags. [Packing](../../rattle/tests/native_effects/continuations/erasure/Packing.antt)
  proves that each retained value can be read from its assigned slot.
- [x] [Constructor evaluation](evidence/composable/link-ae2724ecd.txt)
  relates arguments read by the MIR constructor to their restoration
  fields, given successful type resolution and operand reads. Both kernels
  checked 544,195 items. All 181 selected statements reported no axioms,
  including argument and packing checks for 14 creators. The subsequent
  `3a2b4c481` combines both results in the binding theorem. Its focused
  compiler check passed and substituting finish for poll failed.
- [x] `e04cefbe9` matches [direct requests](../../rattle/tests/native_effects/continuations/erasure/typed_sites.py)
  to their receiver borrow, typed arguments, future and await destination.
  51 sites in 21 fixtures passed. Six mutations failed, including swapping
  two formal parameters with identical types. All five erasure tests
  passed with the real cross-crate bundle and request extractor.

- [x] The staged [four-creator application](evidence/composable/cross-f39cf92fd.txt)
  passed both kernels on 543,505 compiler items and 801,313 application
  items. The executable matched byte for byte. These inputs predate the
  additional receiver and packing claims.

- [x] The [nested](evidence/composable/nested-d0543a43d.txt) and
  [reservation](evidence/composable/reservation-cb1eaee52.txt) applications
  passed both kernels on 802,802 and 803,529 items. Both executables were
  byte-identical to their respective inputs. These staged bundles predate
  constructor evaluation and the C3 change to the terminal state.

C2 accepts the frame representation at the explicit certification boundary.
The compiler supplies nominal type resolution. Elided calls and helper
routes rely on the linked receiver and method proofs. The reader rejects
unsupported forms before publication. This leaves the general front-end
transformation and the behavior of the selected code to E24-P and C6.

### C3. Verify one-shot ownership and disposal

Depends on C2. Model the right to reply or cancel as a consumed capability.
Allow implicit cancellation only with a valid drop contract. Mandatory
resumption requires a proof that every normal path resumes. Prove which
loans survive each transition and how cancellation restores the enclosing
state. Cover unpolled, parked, partially initialized, completed and
already-consumed frames.

**Acceptance.** Prove at most one consumption, no use after disposal,
pin stability and exactly one destruction of each live owned value in the
specified order. Prove the mandatory case separately. Mutate the frame to
duplicate a reply, release a loan early, skip a destructor and drop a moved
field. Require rejection in every case. The model's cleanup trace alone
cannot establish that the concrete saved stack is right.

- [x] [Permit](../../rattle/tests/native_effects/semantics/src/Permit.antt)
  characterizes all finite traces accepted for one dynamic suspension.
  A mandatory exit has exactly one reply. No operation can follow disposal
  or handoff. [Both kernels](evidence/composable/model-3bd432162.txt)
  checked 6,160 items. All 54 selected statements reported no axioms.
- [x] [Restore](evidence/composable/restore-ec018fbe6.txt) checks the
  generated MIR loads and resident field addresses under a valid layout,
  frame pointer and memory snapshot. Both kernels passed 9,343 items.
  Changing a load, unit result or restoration failed.
- [x] `bdd49f58d` exercises [partial moves](../../rattle/tests/native_effects/continuations/erasure/ownership/).
  All eight native traces passed. Four invalid sources failed ownership
  checking and four changed cleanup bodies failed linked comparison.
- [x] [First poll and pin stability](evidence/composable/pin-b0aa6aa0e.txt)
  connect tag zero to execution of the poll body. Given the same pinned
  allocation across two restores, an in-frame local has the same address
  even when memory contents and local tables change. Both kernels
  checked 9,386 items. All eight mutations failed.
- [x] `43ae4e16b` proves [mandatory and optional votes](../../rattle/tests/native_effects/continuations/mandatory/).
  The mandatory path delivers both votes and records one decision.
  Returning `None` after consuming a negative reply satisfied ownership
  but failed the translation check and the callback proof.
- [x] [Drop flags](evidence/composable/flags-6d88e5e95.txt) select a unique
  guard from compiler well-formedness. Moving a field leaves its sibling
  alone. The execution theorem assumes the local has the specified bit.
  Both kernels passed 9,321 items and four mutations failed.
- [x] [Save and restore](evidence/composable/save-0faa6f950.txt)
  preserve every kept local and flag under valid, readable writes.
  [Tag dispatch](evidence/composable/tag-d493bdcb7.txt) reads the actual
  stored tag. A return sets the terminal tag before Ready. Polling it
  again aborts and dropping it runs no cleanup.
- [x] [Cancellation entry](evidence/composable/cancel-c897a856e.txt)
  reaches the selected cleanup with its live locals after reading the
  tag. Both kernels checked 10,305 items and 20 mutations failed.
- [x] [Flag histories](evidence/composable/history-d648bc878.txt) follow
  initialization through MIR writes, save, restoration and conditional
  destruction. They require an executed event sequence and preservation
  of the flag across instructions outside that sequence.
- [x] [Order](evidence/composable/order-fa12c4d71.txt) checks the parked
  child, optional mark and retained field against separate inventories
  in both flag states. Four wrong inventories failed. The check accepts
  notes and drops in these arms. It relies on the supplied inventory
  and the contracts of the invoked destructors.
- [x] [Checker rules](evidence/composable/loans-bb113546e.txt) preserve
  region liveness and the full binding of each kept local on both exits.
  Drop checking covers unpolled and parked entries. Finishing or dropping
  moves the pinned value. A second drop or pinned reborrow is rejected
  on every reachable case of the resulting state. Both kernels checked
  34,711 items. All 13 selected statements reported no axioms.
- [x] `f961499da` checks [reuse](../../rattle/tests/native_effects/continuations/freshness/)
  across seven native scenarios and verifies the waiting destructor's
  linked reset. Rejecting a stale reply relies on a client serial. The
  contract of the underlying cell hides its contents.
- [x] [Guard execution](evidence/composable/guard-aacf47e0b.txt)
  uses the restored flag for the first drop of a selected arm.
  [Planner comparison](evidence/composable/planned-ceaee472b.txt) matches
  the elaborator's live releases against the typed cleanup. Seven cases
  passed both kernels on 9,467 items. Ten mutations failed.
- [x] [Repeated visits](evidence/composable/visits-b165f7c70.txt) prove
  balance, fresh logical numbers and consumption under arbitrary relay
  depth. Both kernels checked 6,242 items. All 65 selected statements
  reported no axioms.
- [x] `483c8659d` prevents re-entry after either Ready result. Both
  Scope and Relay check a private terminal bit before polling the child.
  The four repeat-poll cases passed. Mutations omitting the refusal write
  failed. The added bit can change the layout of either adapter.

C3 establishes the transition obligations under the ownership checker's
valid-state assumptions. The proofs take a pinned allocation, valid stores,
the executed branch and the live inventory as inputs. The diagnostic
reader that exports release decisions is outside the kernel. The two
fixture inventories and client serial are examples. The general link from
the source program to each live inventory, flag history and physical
execution must be established in C6.

- [x] The post-guard cross-crate client at `d37a27ad7` passed theorem,
  typing, native verdict and linked frame checks for four creators in
  three crates. Its executable SHA-256 was
  `dc89c414eb2d9c735921075141bc7ed193e1e3b3eb90422abc9b1a56a0c92e76`.
  This run did not repeat the two kernel checks. The
  [matched rerun](../../rattle/tests/native_effects/continuations/results/d37a27ad7/README.md)
  measured a 152-byte child and a 176-byte scope, up from 168 bytes.
  Neither timing interval resolved the 5% regression gate.

### C4. Route existing async through the shared representation

Depends on C3. Reuse the frame plan to emit the existing future interface.
Preserve `poll`, wake registration, pending and ready states, finish and
drop. Preserve the caller's `Future.reaches` and cancellation proofs.

**Acceptance.** Run existing async clients unchanged, including the pinned
`rattle-async` runtime and context suite. Compare normalized MIR, saved
fields, frame sizes, allocations, wakeups and observable traces. Explain
every change. Prove refinement of the existing future semantics and verify
the compiler changes before enabling this path by default.

- [x] `d37a27ad7` records [complete MIR and frame inventories](../../rattle/tests/native_effects/continuations/LIBRARIES.md#compare-compiler-revisions)
  on nine pinned crates and clients. Two runs of the same compiler
  matched exactly on 49 frames, 62 suspensions and 117 loan origins.
  The [candidate compiler and extractor](../../rattle/tests/native_effects/continuations/async/candidate-frames.json)
  were relinked separately with the same new lower object. Relinking
  the originals reproduced both baseline tools byte for byte. All nine
  complete MIR, projection and inventory hashes matched the baseline.
- [x] `1303be53c` and `d52a65874` compare [layouts, allocations and traces](../../rattle/tests/native_effects/continuations/async/README.md).
  The four ordinary binaries and two diagnostic binaries matched exactly.
  Across 31 runs per workload the two diagnostics kept the same trace,
  four allocations during polling and two wake callbacks each.

- [x] `b206d8f48` uses a borrowed frame site for resume, suspend and
  cancellation. The focused emitter trial passed with callees using the
  original contracts. The [non-trial emitter theorem and typing](../../rattle/tests/native_effects/continuations/async/emitter/README.md)
  followed at `0e9ca852f` and `b0576033b`. Both kernels checked 630,134
  items and all eight selected statements were axiom-free. The full
  compiler release verdict remains at C8.

### C5. Implement native one-shot effect dispatch

Depends on C3. Can proceed alongside C4. First preserve the existing handler
syntax and reply-or-refuse semantics. Compile a local operation to a typed
transfer to its delimiter. Return the reply to the saved site or select
cleanup. Represent forwarding and cross-function propagation explicitly.
Use a bounded-stack dispatch loop for arbitrarily long chains of tail
resumptions. Keep genuine external waits on the async path.

**Acceptance.** Cross-check both backends with identical handler decisions.
An immediate local reply needs zero effect-channel writes, waker calls,
scheduler round trips or new heap allocations on the inline path. Prove
that every publication is charged once even on refusal, forwarding or a
silent request. Reject wrong payloads, cross-instance dispatch, extra
charges, lost mutations and unbounded internal stuttering. Exercise one
million sequential resumptions without stack growth proportional to the
request count.

- [x] `be902648f` adds [opt-in stack transfers](../../rattle/tests/native_effects/continuations/local/README.md)
  for synchronous one-shot handlers. Helpers borrow typed actions. A
  nominal argument distinguishes operations with identical payload and
  reply types. Returning from the action resumes the caller. The error
  exit follows nested delimiters and triggers ordinary cleanup. External
  waits and boxed recursion still use the reference backend.
- [x] All 119 scoped frontend tests passed. MIR rejected a debit request
  sent to the credit handler and a byte supplied for a Boolean. The
  review theorem failed on both an extra charge and a lost state update.
  The unmodified stage 5 settlement workload passed the application
  theorem with the original authorization, attempts, cancellation and
  refund contracts. These are checks on generated Rattle.
- [x] `bash tests/native_effects/resumable/check.sh --local-only` passed
  all six linked clients, including a cross-crate provider, and four
  negative controls. The million-request client also returned zero with
  a 256 KiB stack limit.
- [x] `76295e5e9` proves [finite dispatch and one charge](../../rattle/tests/native_effects/semantics/src/LocalTransfer.antt)
  assuming terminating callbacks. Both kernels checked 6,317 items.
  All 73 selected statements were axiom-free. Six mutations failed.
- [x] [Matched settlement comparisons](../../rattle/tests/native_effects/continuations/local/README.md#what-changed-in-the-settlement-application)
  passed the linked verdicts, trace oracles and timing gate. The local
  path took 0.346× and 0.463× channel time over 30 pairs per workload.
  Each timed client generated 21 additional named answers.
- [x] The shared frame inventory resolves 17 stack transfers from six
  compiler quotations. Five mutations to the typed actions failed.
  The inventory checks static sites. C6 must relate closure environments
  and the dynamic behavior of the linked program to the source.
- [x] `204f81361` links [the counted review helper](../../rattle/tests/native_effects/continuations/local/review/README.md)
  to the finite model for each matching decision. Both kernels checked
  272,643 items and six selected axiom-free statements. The executable
  reached 255 charges. Four mutations failed. The proof leaves the
  general dispatch simulation open.
- [x] Follow typed closure field projections and helper operands to the
  original receiver. Swapping two equal-signature arguments in the
  quotation fails the inventory check.
- [x] `a170ac81b` and `ef8e26517` complete the [protocol sweep](../../rattle/tests/native_effects/continuations/local/sweep/README.md).
  All 36 instrumented bursts matched the expected events. Immediate
  replies used zero channels, protocol polls, wakes and allocations.
  All 12 mixed timing rows passed. The 1, 4 and 16 handler reply ratios
  were 0.109, 0.138 and 0.151 relative to the channel path.

C5 covers synchronous one-shot decisions. Each reply returns to its caller
before the next loop iteration. Forwarding uses stack proportional to the
lexical depth. The counted review proof assumes a finite handler chain
with the observed decision. The external control waits in an ordinary
future before the synchronous burst. A handler that parks during the
operation still needs the coroutine backend. C6 owns the general
translation proof. Neither adapter has been made the new default.

### C6. Prove composition and the linked implementation

Depends on C4 and C5. Compose source coverage, frame ownership, transition
simulation, progress, cleanup and request accounting. Relate an actual linked
execution to an allowed source execution with the same inputs and external
events. Derive handler selection and live fields from checked input and
quoted code. Show internal steps preserve termination under the stated
scheduler assumptions. Prove direct operations remain valid across suspension.

**Acceptance.** Both kernels check the composed preservation theorem and
its use on nested and cross-crate programs. No new axioms or assumed
frontend correctness. Keep P1–P6 open until their actual statements are
met. Test losing a reservation, swapping two same-typed responses and
changing a resume target without changing the final output.

- [x] `15f7285b1` checks [direct source witnesses](../../rattle/tests/native_effects/continuations/source/)
  for shared handlers and acyclic helpers. The two kernels checked
  5,530 items and the negative suite rejected eleven mutations. This
  covers a subset of the accepted language.
- [x] `36294a975` reconstructs the two source and emitted units for a
  cross-crate read. Both kernels checked 5,620 items and the harness
  rejected 14 mutations. The [linked checks](../../rattle/tests/native_effects/continuations/local/README.md#from-typed-functions-to-linked-code)
  match the three call spans and eight ordinary bodies against the native
  verdict. The nested and refund clients match 15 and 32 bodies. Inverting
  the refund refusal condition against the unchanged verdict fails.
  Separate compiler storage checks for refunds passed both kernels on
  543,983 items with 64 axiom-free equations. Connecting those contexts
  and proving dynamic correspondence remain open.
- [x] `1a6c1d65f` and `5a857496d` relate dispatch, child calls and a
  pending reply to a subsequent poll under explicit layout and control
  premises. `bdc93e970` derives destruction decisions from seven typed
  inventories. Neither result supplies the dynamic premises for all arms.
- [x] The cross-crate verdict checks typed receiver paths (`6b2bd6a76`),
  method lookup, the reader's first call, both reply branches and
  [parser execution](../../rattle/tests/native_effects/continuations/source/Parse.antt)
  (`d338917ee`). Focused dual-kernel checks covered 9,304 reader items and
  9,298 parser items. Six reader and five parser mutations failed. These
  body equations require typed environments. Whole-client composition
  and the general source correspondence remain open.
- [x] `957916ef0` covers nested two-poll execution for a matching label
  inventory (10,558 items, 14 mutations). `cdf247ec6` proves the restored
  cancellation flag survives the child call for three guarded arms
  (9,921 items, 21 mutations). Both kernels accepted each replay.
- [x] [Cross-crate execution](../../rattle/tests/native_effects/continuations/local/README.md#what-crosses-the-function-boundary)
  checks the three instantiated environments, linked method table, callback
  including its capture load (`3bac1615b`), and the two enclosing replies.
  Both kernels checked 9,675 items on the focused execution, 543,631 on
  compiler storage and 801,271 on the refund placement verdict. Discharge
  the address, layout and storage conditions before claiming full execution.
- [x] `57c65d177` derives the label inventory and indexed fragments from
  successful lowering of a well-formed coroutine (10,901 items in both
  kernels). `5daab7da7` derives flags for six fresh and eight resumed paths
  (10,102 items). The tag load still needs agreement over the stored byte
  range. The abstract byte functions can differ outside that range.
- [x] `8d84bd3b9` proves frame stores, tag publication and physical reload
  under synchronized access and an unchanged containing allocation. Use
  layout soundness over the stored range, including padded loads. Both
  kernels checked 12,178 items, 74 statements with no axioms and 24
  rejected mutations. `12dcc127e` checks the guarded constructor and
  physical tag dispatch (11,101 items, 32 rejected mutations).
- [x] `bdacd2d04` and the [client check](../../rattle/tests/native_effects/continuations/local/README.md#checking-the-concrete-client)
  derive both capture layouts from linked declarations. The verdict
  checks the seven entry contexts and uses the installed capture bytes
  for the callback. Keep actual allocation and readback as explicit
  obligations. Replay the composed verdict after adding the return path.
- [x] `a6f186edf`, `bd5a799d4` and `dbd5b6fe2` cover client returns,
  thread steps and physical memory. The [combined verdict](../../rattle/tests/native_effects/continuations/local/Machine.antt.in)
  checks a legal execution of the linked Rattle main, including calls,
  replies, reads, frees and exit status. The original and augmented
  executables have SHA-256
  `afdea6deb14e9207c0dbd8ae61e5f25bb4d1ef146f7fe2eed2629cd8d02ea002`.
  Four mutations failed. [Both kernels](../../rattle/tests/native_effects/continuations/local/machine-kernels.txt)
  passed 800,047 items at `bcc93b0ec` with 47 axiom-free statements.
  This proves existence for one uncharged source pair, leaving the
  universal and nested cases open.
- [x] [SourceRun](../../rattle/tests/native_effects/continuations/local/SourceRun.antt)
  derives the C1 publication order and count for the nested read grammar.
  The linked single-scope check compares adapter replies and call count
  to that trace. `7e4804da1` distinguishes swapped inner replies in two
  byte-identical executables by checking their linked callback bodies.
- [x] `6d66b8667` recovers await scope and target depth from checked
  coroutine bodies. `e11d9eeda` relates the stored constructor aggregate
  to the first poll for six guarded paths under valid layout and allocation
  assumptions. Both kernels checked 13,120 items for the latter, with
  128 axiom-free statements and 36 rejected mutations.
- [x] The [scheduler](../../rattle/tests/native_effects/continuations/local/Execution.antt)
  derives external events and sleeper preservation from plain memory
  operations. The [focused replay](../../rattle/tests/native_effects/continuations/source/world-evidence.txt)
  passed both kernels for 7,984 items and seven axiom-free statements.
  All eight memory mutations failed.
- [x] The open thread proof passed both kernels for 799,951 items and
  41 axiom-free statements. The linked `allocated` verdict also discharges
  memory replay for every legal placement of this client's stack blocks.
  It proves source accounting, cleanup and termination along that path.
  The compiler accepted all eight bodies with the same executable.
  [Both kernels](../../rattle/tests/native_effects/continuations/local/allocated-kernels.txt)
  passed 800,313 items at `bd1d8a2cd` with 51 axiom-free statements.
- [x] `2bfc6bab7` and `41b27bd7b` derive the three nested responses
  in linked call order and compare them with the C1 trace and charge.
  Seven negative checks failed. Physical nested execution remains open.
- [x] [DirectRun](../../rattle/tests/native_effects/continuations/source/DirectRun.antt)
  proves that inferred receiver rows preserve results and ordered replies
  across acyclic helper calls for the direct grammar, including shadowing
  and discarded requests. Both kernels checked 6,038 items, 14 statements
  without axioms and 15 rejected mutations. The native verdict passed
  separately. Linked execution for this grammar remains open.
- [x] `9dc3ed0b7` checks physical cancellation from the parked poll
  world. `040592f66` checks the constructor handoff into the driver's
  frame allocation and store. The latter passed 13,245 items and
  40 mutations with 142 axiom-free statements. Linked entry and
  intervening driver steps remain open.
- [x] [Direct service](../../rattle/tests/native_effects/continuations/source/Service.md)
  connects the direct grammar to the mixed semantics. It derives the
  cost outline and proves resumption with inferred receivers under the
  source contract, implementation laws and parked invariant. The sample
  also proves cancellation and release. Both kernels passed 6,663 items
  with 25 axiom-free statements and 21 rejected claims. The native
  verdict checks that the measured byte and call count let the C1
  caller resume, and that every prefix retains a cleanup unit.
  The caller itself has no linked poll proof here.
- [x] `dea5c4291` extends the nested client through all 19 calls and
  33 memory operations, with all nine stack blocks dead on exit.
  The compiler accepted the machine proof for both reply orders.
  At `817b5b1ab` both kernels checked the original order on 801,499
  items and 72 axiom-free statements before shared call extraction.
- [x] [Direct machine execution](../../rattle/tests/native_effects/continuations/source/Service.md#following-the-reads-into-the-machine)
  matches the eight direct replies in the source trace to the linked
  client. It checks four static lookups and eight loads against machine
  initialization. The compiler rejected five altered claims and produced
  the same executable. [Both kernels](../../rattle/tests/native_effects/continuations/source/direct-kernels.txt)
  checked 799,496 items and 17 axiom-free statements at `f516d06fa`. The parked
  caller is still modeled separately.
- [x] The [path proof](../../rattle/tests/native_effects/continuations/local/Forced.antt)
  bounds non-pause steps and relates the scheduled calls and replies
  on every finite prefix to the script. Both kernels passed 8,058 items
  with 11 axiom-free statements and 11 rejected controls. The native
  verdict checks every normal return of the direct example for one
  static placement. [Both kernels](../../rattle/tests/native_effects/continuations/source/direct-path-kernels.txt)
  checked the linked path and entry budget at `7ce0528cd` on 799,615
  items with 22 axiom-free statements.
- [x] The cross-crate read now follows the actual allocation choices
  on every machine path. [Both kernels](../../rattle/tests/native_effects/continuations/source/world-evidence.txt)
  checked the allocation and path arguments on 9,216 items with 66
  axiom-free statements. All 47 controls failed as expected. The
  compiler accepted `safety` and `every_return` on eight linked bodies
  with an unchanged executable. Independent linked replay is pending.
  The native verdict also checks a uniform non-pause step bound for
  this client with three stack objects. It checks that every stack
  block is dead at the final return node. Both clients now bound
  request entries on all prefixes, including unfinished calls.
- [x] `b5da1602e` covers flag clears, unit replies and at-most-once
  use of each flag on the two guarded drop paths. Both kernels passed
  12,751 items with 136 axiom-free statements and 54 mutations rejected.
  `5b93a6f2b` follows context setup and the first guarded poll. Callee
  behavior and whole-program frame consumption remain open.
- [x] [Charged client](../../rattle/tests/native_effects/continuations/source/charged-client.md)
  connects the typed counter update to 17 machine memory operations
  on every returning schedule. All physical histories are prefixes of the
  prescribed timeline. The [protocol proof](../../rattle/tests/native_effects/continuations/source/Protocol.antt)
  checks ordered entry and reply, including a prefix with no reply yet.
  Both the direct and charged clients pass the linked native check.
  Seven direct and twelve charged mutations were rejected.
  The [meter proof](../../rattle/tests/native_effects/continuations/source/ReadProtocol.antt)
  relates the invocation count to the ordered trace on any finite path.
  One remaining suffix works for every choice of rates by lexical depth.
  The independent memory checks at `2649407f9` passed 8,363 items and
  nine axiom-free statements. The native verdict checked all four
  allocation choices and normal returns. At `11f6ebd4b`
  [both kernels](../../rattle/tests/native_effects/continuations/source/charged-protocol-kernels.txt)
  checked 801,217 items and 38 axiom-free statements for the linked
  protocol, counter updates, step bound and stack cleanup.
- [x] The [shared read theorem](../../rattle/tests/native_effects/continuations/source/Preservation.md)
  combines all-prefix trace and budget preservation, allowed outcomes,
  clean stack retirement and exact returns for a supplied family of
  machine paths. Both kernels checked `establish` and `all_starts`.
  At `90683b2bd` the [charged instantiation](../../rattle/tests/native_effects/continuations/source/charged-kernels.txt)
  passed both kernels on 801,330 items with 42 axiom-free statements.
  Discarding the allocation choices, erasing the source responses
  and counting a nonexistent request each failed. This covers the read
  grammar under explicit premises. It leaves the general C6 and E24-P
  obligations open.
- [x] [Recorded.run](../../rattle/tests/native_effects/continuations/local/Recorded.antt)
  constructs a machine execution from a thread trace and a replay of its
  memory operations. The execution records the exact sequence of calls,
  replies and memory operations. Both kernels checked the lemma in the
  world suite above. Replacing the recorded history with an empty one failed.
- [x] At `bcdbe6bd8` [both kernels](../../rattle/tests/native_effects/continuations/source/shadow-protocol-kernels.txt)
  checked 802,028 items for the nested handler example. All 88 selected
  statements reported no axiom dependencies. The later native verdicts
  at `b6f61506d` and `9093a54fe` apply the shared read theorem to the
  uncharged cross-crate client and both nested clients.
- [x] `57c0e327f` exercises replies 0, 41 and 255. Main skips its final
  counter load for 0 and 255. The binaries for these two cases are
  identical. Substituting the other client's theorem failed.
- [x] `887966233` checks a complete linked driver execution with the
  eight cancellation cases. `700b12dad` checks 10 child requests,
  six completions and 23 destructor entries with matching writes.
  `a3b52a378` binds the eight driver bodies to the typed source.
  `ae645a000` checks actual live fields. `ac9ab79d3` checks loans and
  guard decisions against generated async derivations. `418f31d1c`
  numbers the child visits and checks the prefix balance.
  This is one schedule and placement. The [joint replay](../../rattle/tests/native_effects/continuations/erasure/ownership/driver-evidence.txt)
  at `ae645a000` passed both kernels on 801,832 items with 91 axiom-free
  statements. This predates the derivation and visit checks.
- [x] [Monitor](../../rattle/tests/native_effects/continuations/source/Monitor.antt)
  splits a stateful observation at any machine prefix. The suffix
  conserves cost for every pricing function. Both kernels checked the
  split and its application to a checked family of paths in the world
  suite. Forgetting the state after an event failed the check.
- [x] The [source ledger](../../rattle/tests/native_effects/continuations/source/Ledger.md)
  bounds replies and cancellations by publications at every prefix of
  every C1 source computation. A relay requires an outstanding charge
  and retains it. Both kernels checked the source induction and the
  conditional transfer to machine prefixes. A linked observation and
  its source correspondence are still required for each translation.
- [x] The [cache client](../../rattle/tests/native_effects/continuations/source/forward/README.md)
  matches fourteen typed functions to the linked program. One machine
  execution covers a successful lookup, local cancellation and parent
  cancellation. It issues seven requests and forwards two. The native
  check rejected six false observations and two incorrect weighted
  totals. It applies the source ledger to all three cases on the same
  path as the counter and cancellation checks. The compiler checks
  the observation and budget at every cut of this execution. Both
  kernels checked the generic [cut theorem](../../rattle/tests/native_effects/continuations/source/Cut.antt)
  in the focused suite. The elaborator rejected a missing suffix.
  [Both kernels](../../rattle/tests/native_effects/continuations/source/forward/path-kernels.txt)
  checked the linked path and every cut at `345843aad` on 803,248 items
  with 35 axiom-free statements. The later ledger and action results
  have separate replay requirements.
- [x] At `21fd223f9` the [mixed freight client](../../rattle/tests/native_effects/continuations/source/freight.md)
  checks seven publications, six replies and one refusal. The pending
  request's destructor returns before release. At `14f92d27d`,
  the freight verdict checks all ten stock writes, four relays and
  every machine cut. It rejected nine false claims. Both examples ran unchanged
  binaries with their extra proofs. Linked kernel replay remains pending.
- [x] [Typed sites and history](../../rattle/tests/native_effects/continuations/source/TypedSites.md)
  check closure sites and reconstruct the nested read replies from typed
  bodies independently of the source positions. At `81e0dc571`, both
  kernels checked 7,114 items and 15 selected statements.
- [x] [One-shot action preservation](../../rattle/tests/native_effects/continuations/source/OneShot.md)
  at `af6d945bc` covers every C1 term. Both kernels checked the
  continuation translation, its implementation by tagged returns and
  the cross-crate reader specialization. The world suite above includes
  ten failure cases for these translations.
- [x] [Interrupted clause accounting](../../rattle/tests/native_effects/continuations/source/clause/README.md)
  at `0f600581a` distinguishes abandonment from a fallback that resumes
  its caller. Both kernels checked 3,901 items and 13 axiom-free claims.
  The observer erases to the original C1 trace without additional drops.
- [x] [ActionPath](../../rattle/tests/native_effects/continuations/source/ActionPath.antt)
  transfers a decoded result on a recorded path or a family indexed by
  allocator choices to the C1 source result. Both kernels checked both
  forms. Ignoring the actual recorded history failed the focused check.
  At `d70e2196c`, the cache verdict instantiates the recorded form.
  [Both kernels](../../rattle/tests/native_effects/continuations/source/forward/action-kernels.txt)
  checked 803,489 items and 43 axiom-free statements for that execution.
  The freight replay at `134747258` checked 802,340 items and 24 axiom-free statements.
  At `1561d924b`, both kernels checked the typed reader prediction
  against one-shot dispatch on five clients, 7,274 items and 20 selected
  statements. The six-scope linked check has 67 claims.
- [x] The [charged decoder](../../rattle/tests/native_effects/continuations/source/charged-client.md#recovering-the-result-from-calls)
  recovers the read reply and parser result for the same path as the
  physical counter. Native verdicts passed on 41 and 255. All 15
  negative controls and the stale reply-0 substitution failed.
  [Linked replay](../../rattle/tests/native_effects/continuations/source/charged-action-kernels.txt)
  for 41 passed both kernels on 801,639 items with 48 axiom-free claims.
- [x] [Mixed freight](../../rattle/tests/native_effects/continuations/source/mixed/README.md)
  at `f12aa5713` preserves direct state across an arbitrary finite
  carrier delay in the model. Both kernels passed 6,175 items with
  12 axiom-free claims. The generated machine proof remains separate.
- [x] `4544b3e53` checks [physical frame cuts](../../rattle/tests/native_effects/continuations/erasure/ownership/watch-evidence.txt)
  and distinguishes two logical visits using the same child slot in
  the driver. Four incorrect local histories failed.
- [x] The [direct action theorem](../../rattle/tests/native_effects/continuations/source/Service.md#direct-calls-in-a-mixed-action-table)
  transfers direct contracts and bounds to the mixed action table.
  Both kernels checked 7,061 items and 33 axiom-free statements.
  The linked verdict joins the caller's resume condition to the
  observed action result and all eight reads at one placement.
  [Both kernels](../../rattle/tests/native_effects/continuations/source/direct-action-kernels.txt)
  passed the linked check at `a003ae2ae` on 800,198 items with 31
  axiom-free statements.
- [x] [Mixed paths](../../rattle/tests/native_effects/continuations/source/Service.md#suspended-callers)
  preserve reservations and actual spending in both directions between
  the action evaluator and the suspension model. Both kernels checked
  7,110 items and 40 axiom-free statements. Four new mutations failed.
  A direct handler still runs as a single step in this model.
- [x] [Interrupted methods](../../rattle/tests/native_effects/continuations/source/Service.md#inside-a-direct-method)
  refine that dispatch into publication, mutation and reply. Both kernels
  checked 7,209 items and 51 axiom-free statements. All 32 source controls
  and seven linked controls failed. The native proof matches the meter
  to a source cursor on every prefix at one placement.
  [Both kernels](../../rattle/tests/native_effects/continuations/source/cursor-kernels.txt)
  passed at `2539bbac1` on 800,377 items with 35 axiom-free statements.
- [x] `72e0c9971` instantiates the proof for freight stock updates. Both
  kernels checked 6,446 items and 27 axiom-free statements. The model
  retains one outstanding charge after mutation and before reply.
- [x] `ActionMixed.interrupted` supplies a safe caller step from every
  reachable method cursor. Both kernels checked 7,220 items with 54
  axiom-free claims. The native service check conserves all eight units
  at each cut. Double charging and forgetting a reservation failed.
- [x] Evaluate nested payloads before borrowing the port in the coroutine
  emitter. A nested call previously failed borrow checking. Both backends
  now receive the two payloads in order. All 124 scoped tests passed.
  The MIR projection matched both request spans and the enclosing call.
- [x] `e817177a5` inventories [32 syntax families](../../rattle/tests/native_effects/continuations/source/coverage/README.md).
  Of 73 client and backend pairs, 69 reached MIR and four reported
  expected restrictions. This measures acceptance only.
- [x] `867ee6658` frames saved values across disjoint scheduler work
  and checks polling and cancellation under full checker certificates.
  All 12 negative controls failed. Entry and scheduler premises remain.
- [x] [Direct literals](../../rattle/tests/native_effects/continuations/source/values-kernels.txt)
  cover 0 through 255 in helper results and installations. Both kernels
  checked all eight replies. An attempted 256 and two altered, discarded
  values failed the witness check.
- [x] [Checked sums and products](../../rattle/tests/native_effects/continuations/source/arithmetic-kernels.txt)
  preserve the eight replies of the byte client. Both kernels passed
  7,183 items and 42 axiom-free statements. Both executables returned
  41. Three overflowing expressions failed, including one multiplied
  by zero. Method calls in a constant expression remain outside scope.
- [x] [Direct call-tree recovery](../../rattle/tests/native_effects/continuations/source/Service.md#recovering-the-call-tree)
  passed native checks on eight and twelve reads with the same final
  answer. The proof recovers the quota and actual calls separately.
  Both kernels checked the extended source on 7,257 items.
- [x] [Arithmetic stack replay](../../rattle/tests/native_effects/continuations/source/Service.md#stack-allocations)
  passed the linked native verdict and rejected eight corruptions.
  It proves existence and bounded resumption for schedules agreeing on
  allocations so far. Arbitrary address choices remain open here.
- [x] [Named store](../../rattle/tests/native_effects/continuations/source/named-kernels.txt)
  covers parallel installation and separate shared and exclusive receivers
  for the copy grammar. Both kernels passed 7,249 items and six claims.
  All seven altered projections failed. The native test returned zero.
- [x] [Linked copy](../../rattle/tests/native_effects/continuations/source/NamedThread.antt.in)
  checks the read and write values and recovers a dispatch state after
  each matching allocation prefix. The native executable was unchanged.
  [Nested reader replay](../../rattle/tests/native_effects/continuations/source/byte-linked-kernels.txt)
  at `ee659da52` passed both kernels with 36 axiom-free statements.
- [x] [Simultaneous forwarding](../../rattle/tests/native_effects/semantics/forward-kernels.txt)
  checked 6,360 items and five axiom-free claims on both kernels.
  Lookup agrees with installing each group in its outer dictionary.
  The certificate checks supplied operands and still trusts their extraction.
- [x] At `9bb7e1b67`, [cancellation](../../rattle/tests/native_effects/continuations/erasure/ownership/README.md)
  rules out retaining child storage on normal return from a checked drop.
  Both checker kernels passed 273,056 items and 76 axiom-free statements.
  All 17 controls failed. Destructor counts remain separate trace checks.
- [x] [Mutable forwarding](../../rattle/tests/native_effects/continuations/source/Swap.md)
  checked two source clients on both kernels with 5,554 items. The native
  verdicts match calls, replies and writes including five equal answers.
  The schedule result requires matching allocations so far.
- [x] `90b5236a7` checked the six-layer reader over all legal starting
  placements and finite prefixes. Its native verdict covers 66 accesses,
  retirement of 18 blocks and a uniform bound on active steps.
- [x] `a6c413a4d` checked [the arithmetic reader](../../rattle/tests/native_effects/continuations/source/ArithmeticTape.md)
  across all stack choices including address reuse. Seven mutations failed.
- [x] At `f6b9b7b8b`, both kernels checked the linked
  [eight-read](../../rattle/tests/native_effects/continuations/source/values-linked-kernels.txt)
  and [twelve-read](../../rattle/tests/native_effects/continuations/source/extended-linked-kernels.txt)
  clients on 800,598 and 800,651 items. Each passed 31 axiom-free claims.
  These runs cover all schedules at one placement.
- [x] `9958173a1` checks transformed exits on four reader clients. Both
  kernels passed 6,063 items with 12 axiom-free statements. All 12
  mutations failed. At `5ba42adbb` the inventory covers 33 families,
  74 MIR passes and four expected local restrictions.
- [x] At `807cd7544` four linked reader exits pass. Swapping reply
  and cancellation witnesses fails despite equal executable bytes.
- [x] At `8666d95ed` poll and drop use the checked entry context of
  `partial.rt`. Both kernels checked 272,968 items with 53 axiom-free
  claims. All 14 mutations failed. The scheduler must still satisfy its
  own contract and argument pointers must be valid.
- [x] At `7cbc37438` [both kernels](../../rattle/tests/native_effects/continuations/source/cursor-continuation-kernels.txt)
  checked the continuation proof over 800,391 items. All 36 selected
  statements reported no axiom dependencies.
- [ ] Discharge the C3 input assumptions for each reachable arm. Relate
  the compiler's move analysis to dynamic initialization, prove untouched
  flags survive intervening instructions, and derive the storage premises
  and logical visit numbering from the linked machine.

### C7. Add answer-returning resume as a language feature

Depends on C6. Give a clause a scoped, single-use continuation whose argument
is the operation reply and whose result is the handled computation's answer.
Define what happens to its caller when the resumed computation suspends or
cancels. Preserve the clause's own live state across that interval.

**Acceptance.** A handler can run code before and after resumption, inspect
the result, change the answer type and handle nested operations. Verify
post-resume cleanup on success and cancellation. Reject a second resume,
escaping a borrowed frame and using a live exclusive borrow on both sides.
Use source semantics as the oracle for features the old backend cannot
express. Retained continuations and general replay require separate designs.

### C8. Optimize, measure and release

Depends on C6 for existing programs and C7 for the new surface. Specialize
known handlers, fuse tail transfers and remove dead state only with a
preservation argument. Re-run the negative tests after optimization.

**Acceptance.** On one pinned revision run the [release procedure](../../rattle/bootstrap/check-composable.sh),
including clean compiler verification, bootstrap, optimized stage comparison,
both kernels, regressions and both pinned libraries. Compare hosted and local
evidence and audit assumptions. Keep the reference backend until the proof
and performance gates pass. A fallback must explicitly identify its backend.

## Measurement and decision rules

| Question | Method | Proposed gate for switching defaults |
|---|---|---|
| Is behavior preserved? | Generate small programs with fixed schedules, compare full traces, cancel before first poll and at each suspension, test nested and forwarded calls across crates. | Zero unexplained mismatches. Every negative control fails for the expected reason. Differential tests supplement the theorem. |
| Is local dispatch cheaper? | Sweep 1, 10 and 1,000 requests at handler depths 1, 4 and 16. Measure immediate reply, refusal, forwarding and real external waits separately. Count polls, wakes, channel accesses and allocations in separate instrumented builds. | Remove the local protocol events specified in C5. Require a repeatable speedup against the channel backend on matched immediate-reply workloads. |
| What does existing software pay? | Run direct-only programs, ordinary futures, the settlement stages, `rattle-service` middleware and `rattle-async` workloads. Record wall time, peak RSS, stack high-water mark, frame bytes and executable text size. | No added allocations or proof edits in unchanged direct and async clients. Investigate any reproducible regression before rollout. |
| Are proofs easier to maintain? | Replay provider, retry, cancellation and refund changes. Count changed contracts, handwritten proof edits, generated statement changes and invalidated dependents. Time cold, prebuilt and incremental verification separately. | Claim an advantage only for measured improvements at identical guarantees. Keep compiler proof cost separate from client cost. |

Use identical optimization flags and pinned CPUs. Warm up and interleave
variants, then take at least 30 paired, sufficiently long samples across
multiple runs. Publish raw samples, paired median ratios and 95% confidence
intervals. Predeclare the workload set and a practical regression margin
before testing. As an initial proposal, require at least 10% faster local
dispatch and at most 5% regression on unchanged clients, using the upper
confidence bound on candidate/reference time. Treat inconclusive measurements
as a reason to collect more data. These margins are proposals, not results.

The first decision is at C5. If direct transfer eliminates protocol work
but produces little speedup, profile frame layout and dispatch before
changing syntax. C7 has a separate semantic justification even if its
performance benefit is small.
