# Inspecting the result of a choice

Run `./check.sh --native` with the scoped driver's build inputs and the
built `effects` library. The script checks both programs, requires an
unconditional Linux verdict for each, runs both executables and checks
nine rejected variants. Omit `--native` to skip linking and execution.

## A choice through two calls

In `main.rt`, the caller owns two bytes. A request asks which byte to
select. Four types matter.

| Step | Type |
| --- | --- |
| Response to `Pick.left()` | `bool` |
| Value returned by `select` | `&'a u8` |
| Answer from the choice handler | `Result<&'a u8, u8>` |
| Answer from the audit handler | `Option<Result<(&'a u8, u16), u8>>` |

The outer return clause inspects the inner answer. On success it keeps
the borrow and adds one to the byte in a wider type. The caller's
bytes are 255 and 0, so the two successful runs exercise both endpoints.

The first audit request passes through the choice handler before the
choice. Returning `None` from the choice arm skips the rest of `choose`.
Both normal completion and cancellation drop the leaf guard and then
the caller guard. The choice handler's exit clause sends the resulting
trace to the still active audit handler. It records each request in base
100 before deciding whether to continue. Thus `421` records 4 then 21.

| Choice | Audit refuses | Outer answer | Audit state | Drop trace | Ran suffix |
| --- | --- | --- | --- | --- | --- |
| Left | Never | Success with 255 and 256 | 421 | 21 | Yes |
| Right | Never | Success with 0 and 1 | 421 | 21 | Yes |
| Cancel | Never | Inner error 21 | 421 | 21 | No |
| Left | 4 | None | 4 | 21 | No |
| Left | 21 | None | 421 | 21 | Yes |
| Cancel | 21 | None | 421 | 21 | No |

Rattle proves that the returned byte has either input's value and
that normal completion sets the flag. Cancellation preserves its entry
value at both suspension points. The contract of `inspect` relates its
borrowed and widened outputs to the selected byte. The executable checks
the table, including cleanup order and audit state. The table is a set of
concrete observations.

The negative cases require borrow errors for assigning the outer
handler's state from the inner handler, touching the suspended callee's
exclusive loan, and returning a borrow of a local parameter. Both exit
clauses must agree on their respective answer type. The proof tests
reject claims that cancellation always sets the flag, that the left byte
is always selected, and that inspection adds two.

## Where the answer becomes available

In the suspended program the operation arm supplies a response. The
enclosing return clause can inspect the completed answer. To examine
the answer directly inside an operation, `lexical.rt` uses `handle!`.
The handler calls `k(true)`, receives a borrow from the suffix and
returns a widened number. Rattle proves the relationship to
`K-FnOnce.post`. Changing the claimed input to `false` fails that proof.
This control covers a lexical suffix only. An arbitrary suspended
operation arm still cannot synchronously call a continuation through
the stack and inspect its final answer.
