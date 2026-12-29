# Forwarding through a cache

[The client](../../../resumable/forward.rt) asks for keys 1, 2 and 1.
A cache answers key 1 with 20. For key 2 it can cancel or ask its parent.
The parent can reply with the key or cancel the outer computation.
A forwarded lookup still counts as one request.

| Path | Answer | Requests | Cache hits | Parent calls |
| --- | --- | ---: | ---: | ---: |
| Parent replies | `Some(Some(42))` | 3 | 2 | 1 |
| Cache cancels | `Some(None)` | 2 | 1 | 0 |
| Parent cancels | `None` | 2 | 1 | 1 |

Run from `rattle/` with the development compiler, core and
[typed body extractor](../../erasure/quote/README.md) built.

```sh
bash tests/native_effects/resumable/check.sh --forward-proof --mutations
```

Add `--kernels` for independent replay. The driver compiles the local
lowering, runs the ordinary executable and compares its bytes with the
executable produced with the extra proof.

[SourceText](SourceText.antt) checks the original and emitted text for
this grammar. [SourceExecution](SourceExecution.antt) evaluates the three
paths using the source semantics. [Observe](Observe.antt) separately
reads the machine history. It counts entries to `fetch`, checks the key
passed on to the parent, reads each handler's one-byte counter stores
and decodes the two layers of `Option` on return. Exchanging the two
cancellations would preserve the total number of requests.

[Run](Run.antt.in) compares both sequences. Search proposes a call tree.
The proof checks its calls and physical memory responses and constructs
a machine execution whose recorded events yield those observations.
The observation uses this client's function IDs, value layouts and
counter-store shapes. The witness covers one static placement and one
choice of allocation addresses. General preservation across all
placements, schedules and client programs remains open.

The focused native check matched all fourteen typed bodies to their linked
definitions. The executable exited with zero and both builds had SHA-256
`39953260b406c235f689d0ff2664e006b2cbe568fff92394bf443e766dd6a9eb`.
The checker rejected a missing case, exchanged cancellations, charging
both relays twice, a missing parent call and an extra parent call.
[Both kernels](path-kernels.txt) checked the recorded path and all its
cuts at `345843aad` on 803,248 items. All 35 selected statements reported
no axiom dependencies. For `every_step`, 16,826 of 33,011 supporting
items used native answers. This replay predates the weighted ledger
and the action result checks below.

`every_step` splits the recorded execution after any number of machine
steps. It accounts for the events observed so far and those yet to come
at any choice of prices. A cut between forwarding and the parent's reply
keeps the pending call stack. Only the end of the execution checks that
the stack is empty. [Cut](../Cut.antt) proves that rejoining the two
histories recovers the original, including a cut beyond the last step.

[CacheLedger](CacheLedger.antt) reads the three test entries as counter
initializations, the handler stores as mutations, and each return as a
reply or cancellation. The combined trace agrees with running the three
source computations in sequence. `source_budget` applies the
[general ledger](../Ledger.md) to the same execution as the nested
answer and counter checks. Pricing each lookup by its key gives a total
of 10 for seven requests. The two relays add zero. Charging them again
would give 14. Omitting the refused key would leave only 8 resolved.
Both incorrect totals failed verification.

The [action check](../ActionPath.antt) decodes all three answer tags,
the final counters and the ordered history from the machine path.
It compares these with evaluating the [return-only actions](../OneShot.md)
and uses the general translation theorem to recover the source result.
Changing the first answer to 41 while retaining the final cancellation
and every request cost also failed. This brings the linked negative
suite to eight cases.

[Both kernels](action-kernels.txt) replayed the weighted ledger and action
result at `d70e2196c` on 803,489 items. All 43 selected statements reported
no axiom dependencies. For `source_output`, 16,815 of 33,079 supporting
items used native answers. This is the same recorded execution as above.
