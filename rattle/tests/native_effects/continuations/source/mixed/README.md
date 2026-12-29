# Holding the same bin across a carrier request

[The freight client](../freight.rt) reserves stock, asks for a quote, then
dispatches the parcel or releases the reservation. Using the initial bin
again after suspension would lose the reservation. Both stale reads are
negative controls in [the check](check.py).

[Bridge.agreement](Bridge.antt) compares the complete result, final bin
and C1 event list for every natural quantity. It applies
[OneShot.preserves](../OneShot.antt) to the existing [C1 client](../Freight.antt)
and compares that local exit evaluation to direct dictionary calls around
one carrier decision. [Orders.input](Interface.antt.in) checks by reduction
that the input used here gives the original `order` evaluation.

| Units | Direct call before quote | Carrier | Next direct call | Final inventory | Publications |
| --- | --- | --- | --- | --- | --- |
| 0 or above 8 | reserve returns 0 | skipped | none | 8 available | 1 |
| 1 to 4 | reserve holds n | 475 cents | dispatch | n shipped, 8 − n available | 3 |
| 5 to 8 | reserve holds n | refusal | release | n released, 8 available | 3 |

Each stock call evaluates the resolved operation through the
[one-shot action table](../DirectAction.antt). `Carrier.stock_exact`
checks its publication, mutation and typed reply. `Carrier.stock_fee`
applies `DirectAction.checked` to rule out a refusal and certify the
one-unit budget. `Carrier.send` extracts the new bin and result directly
from that evaluation.

The middle segment has a [Mixed.Path](../../../semantics/src/Mixed.antt)
witness for every finite poll count. [Carrier.cross](Carrier.antt) proves
the exact count, empty abstract disposal log and projection to safe
suspension steps. It reflects the path into [ActionMixed](../ActionMixed.antt),
whose dispatch evidence includes the one-shot evaluator result and fee.
`Carrier.prefix` applies `ActionMixed.verified` to any such finite path
from the quote. At every endpoint, direct spend fits the amount reserved
and the reservation fits one unit. The request weighs 250 grams per
held unit. The path ends with the **same reserved bin** and the same
verdict consumed by the next direct call. A reply delivers the rate.
A refusal reaches the empty dropping phase. The caller then runs
`Stock.release` on the reserved bin outside the canceled continuation.

The carrier reserves one unit on publication. Its constant answer uses
no nested direct operations, so the handler's internal spend is zero.
`Bridge.charged` counts all source publications, including synchronous
stock calls. A refusal is charged, polls cost nothing and no parent
operation is abandoned. The [Unwind](../clause/Unwind.antt) observer
recovers the same C1 trace and ends with an empty request stack.
`Bridge.inventory` transfers the stock, freight and charge invariant to
both evaluations for all 256 byte inputs.

## Before the answer

`Bridge.prefixes` covers every split of the full one-shot event list.
The prefix has resolved at most what it issued. Its charges plus the
suffix charges equal the order's total. For example, `Bridge.pending`
cuts immediately after publication of a nonzero quote. Exactly two
requests have been issued and one resolved. `Carrier.paused` gives the
corresponding safe parked state with the same bin, one reserved carrier
unit, zero internal spend and any finite number of polls. Only the
subsequent reply or refusal settles that open request.

The stock methods also have observable intermediate states. After a
mutation the bin has changed, but the caller has yet to receive a reply.
[DirectSteps.checked](../DirectSteps.antt) gives `Carrier.stock_prefix`
the result and budget for every path cut from entry through reply.
`Carrier.stock_pause` exhibits the exact cursor after the mutation.
It retains the new bin and the typed return value. Completing the direct
call emits only the saved reply, so it cannot repeat the mutation.

| Cut in the one-shot order | Issued | Resolved | Outstanding |
| --- | ---: | ---: | ---: |
| After reserve mutation | 1 | 0 | 1 |
| Waiting for the quote | 2 | 1 | 1 |
| After dispatch or release mutation | 3 | 2 | 1 |

`Bridge.reserve_cut` applies even when no stock was available.
`Bridge.settlement_cut` covers both carrier decisions when stock was
reserved. These counts include the whole order through each cut.
A direct call alone has one issue and zero resolutions at its mutation.

## Machine boundary

This is a proof about the freight models. The constructed path implements
the stated policy. It does not quantify over arbitrary schedulers or
derive the path from machine steps. Polls are silent in C1. The direct
calls use one abstract receiver with fixed initial stock and unit weight.
The stock methods and event projection are written explicitly here.
The model records reserve as a mutation even when it leaves the bin
unchanged. Such a no-op does not imply a physical store.

The [linked execution](../freight.md) checks the concrete client for
4, 5 and 9. Extending that coverage requires deriving the client and
stock methods from source, relating the mutable receiver to one live,
exclusive allocation throughout each wait, and proving generated polls,
replies, frame and request destruction, and stock stores correspond to
the abstract path on every input. There is no C1 guard at this quote.
An empty abstract disposal log says nothing about generated request
destruction. The release after a refusal does not prove recovery after
an external caller drops the whole computation. No fairness, arbitrary
mixed MIR soundness or additional native execution is claimed here.

## Recheck

From the Rattle project root with AnTT and `antt-core` built, run

```sh
python3 -B tests/native_effects/continuations/source/mixed/check.py
```

The script stages the modules in a single namespace, appends the input
aliases and equality to the staged freight module, checks thirteen negative
controls and replays both kernels. Set `ANTT` and `ANTT_CORE` for alternate
tool paths. See [recorded results](evidence.txt).
