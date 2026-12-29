# Shared payment rules

Both clients use [base.rt](base.rt). A fresh journal represents one
payment. An order starts with a positive amount and a hold on that amount.
Approval creates a non-copyable token. Starting an attempt consumes the
token, increments the attempt count and marks the payment for review.
A definite refusal permits another attempt. A fourth attempt fails the
precondition of `begin`.

A success consumes the reservation and records the original amount.
Dropping the reservation always clears the hold, including during
cancellation. A pending attempt without an answer retains the review flag.
Clearing a local hold cannot establish what an external provider did.

Stage five adds [refunds.rt](refunds.rt). It consumes the journal and
issues two requests against the same balance. A request exceeding the
remaining credit leaves the balance unchanged. Each transition preserves
the cumulative bound. For example, with 42 paid, requesting 14 then 32
returns 14 in total. Requesting 50 then 20 returns 20.

## Check the claims

With the matching development compiler and core inputs, run this from
`rattle/`.

```sh
bash tests/native_effects/settlement/domain/rejections.sh
```

The [positive witness](witness.rt) proves a retry, settlement of 42,
release of the hold and refusal of a second refund that would take
the total to 46. The script checks theorem and typing for that witness
and requires specific failures from each control.

| Change | Expected rejection |
|---|---|
| [Approve despite refusal](invalid.rt) | The approval requires an affirmative reply. |
| [Start a fourth attempt](invalid.rt) | The previous count must be below three. |
| [Reserve a settled journal again](invalid.rt) | A new hold requires a fresh journal. |
| [Claim 46 refunded against 42](invalid.rt) | The caller's claimed return value contradicts the refund contract. |
| [Retain the held amount in the destructor](rejections.sh) | The implementation violates its drop guarantee. |
| [Use the same approval, reservation or journal twice](reuse.rt) | Each second use reads a moved value. |

The checks cover the supplied clients and one journal's local ledger.
They do not establish global transaction identity, recovery after a
process crash or exactly-once delivery to a remote payment network.
