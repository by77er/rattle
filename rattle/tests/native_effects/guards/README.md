# Pending guards with cancellation-only IO

Run from the Rattle root with a matching compiler, standard library, and checked logic.

```sh
RATTLE=build/effects RATTLE_LOGIC_ARGS=compiler/cli/requests/tests/logic.args \
    bash tests/native_effects/guards/variants.sh
```

The script checks the library's sliced theorem and typing, then requires specific errors from eight independent mutations. The only proof aid in this crate is the standard Auto tactic. The test does not require running an executable or writing to an actual descriptor.

## What the contracts check

`nested` stores a reply before it constructs two private guards. Each guard owns a distinct exclusive borrow. Neither guard implements Copy or Drop. Disposing of one consumes it. Both paths use a cursor that must equal the guard's rank at entry and increase by one on return. The observable release stamps are 1 on the inner slot and 2 on the outer slot. The previous mutation survives, the outer value stays unchanged, and both cancellation flags agree with the selected path.

| Path | Allowed effect | Own IO after each exchange | Own IO on return |
|---|---|---|---|
| Complete | Empty | No exchange | Unchanged |
| Cancel | Write on descriptor 2 | Inner payload alone or inner followed by outer | Exactly two ordered write exchanges |

The inner payload is `[0, reply]`. The outer payload is `[1, original outer value]`. [Writes](../../../library/std/specs/System/Io.antt#L138) specifies an exchange, including the requested descriptor and bytes. A short write or error is still an exchange. The proof gives no guarantee of successful delivery or return from a blocking call. `always io` constrains the prefixes that occur even without normal completion. Only `ensures` and `ensures io` require final state and both exchanges on return.

The allowance alone would permit deleting the writes. The missing-write mutation preserves both the state update and the declared permission, and fails the IO postcondition. A separate mutation changes only the first allowed prefix, leaving the final two-write obligation intact. The other six controls cover a lost guard, premature parent mutation, missing cancellation permission, an incorrect descriptor, reversed disposal order and substituting normal disposal for cancellation.

This is an explicit two-guard protocol. It does not implement continuation capture, suspension across callers, arbitrary nesting, or guaranteed cleanup after abort. It demonstrates what a generated cancellation path would need to preserve.
