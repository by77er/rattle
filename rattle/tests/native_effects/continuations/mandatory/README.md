# A refusal and a negative reply

A review has two votes. The caller records a decision after receiving both.
A reviewer can vote against it. In [the mandatory case](review.rt), even
a negative vote must reach the caller. In the optional case the reviewer
can withdraw before the second vote and leave the decision unrecorded.

From the Rattle workspace with the core library, `build/effects` and the
requests projection tool built, run

```sh
python3 -B tests/native_effects/continuations/mandatory/exercise.py
```

Pass `--extractor PATH` to use another build of the requests tool.

| Case | Observed return | Charged requests | Recorded decisions |
|---|---|---:|---:|
| Mandatory yes | `Some(true)` | 2 | 1 |
| Mandatory no | `Some(false)` | 2 | 1 |
| Optional withdrawal | `None` | 2 | 0 |

The application theorem proves that on every normal return from
`mandatory` the result is `Some`, both requests have been charged and
the suffix has recorded exactly one decision. The optional contract
allows at most two charges and requires zero recorded decisions on
cancellation. The executable checks the particular vote values and the
exact number of charges for withdrawal.

## What each check establishes

Each invocation receives a fresh [reply right](../../../../effects/resumable/src/once.rt).
Its `resume` method consumes the right and produces a receipt. Neither
value has `Drop`. The compiler rejects a second use, passing either
value to a function requiring `Drop`, forging the receipt, and returning
`None` from the receipt-producing closure.

Once the driver opens the receipt, it has an ordinary boolean. One
mutation consumes the receipt correctly, discards the boolean and
returns `None`. This passes ownership checking. The translation check
rejects the changed handler, and compiling the mutated Rattle directly
fails the generated callback's postcondition. A separate mutation
changes the source to an optional clause that withdraws only on the
last vote. It fails the caller's return proof.

The [driver](../../../../effects/resumable/src/lib.rt) can return
`None` only with evidence of a refusing callback. The mandatory
callback's postcondition excludes that case. Its reply wakes the
pending computation for another poll. These normal-return guarantees
do not prove termination or prevent the owner from dropping an enclosing
future. The `canceled` contract covers that distinct path.
