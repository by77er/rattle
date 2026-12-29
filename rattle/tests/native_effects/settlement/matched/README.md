# An ordinary future with one wait per attempt

The original [ordinary future](../async_control/checkout.rt) suspends only
when the driver intends to cancel. This control also suspends on every
successful and refused attempt, like the handler in the effects version.

[Checkout](checkout.rt) awaits a fresh checkpoint just after recording an
attempt. The first poll of the checkpoint schedules a wake and returns
`Pending`. The second completes. The [driver](run.rt) either drops checkout
at the selected pending index or immediately polls again. Three attempts
require at most four polls. That correspondence relies on having no other
waits inside checkout. A future with independent network waits would need
an explicit signal identifying each checkpoint.

From `rattle/` with the study inputs prepared, run

```sh
python3 -B tests/native_effects/settlement/matched.py
```

This builds and runs stages 4 and 5 with the same ordinary providers,
journal, contracts, reconciler and nine opaque cases. The cases include
cancellation at each of the three attempts. The native verdict checks the
settlement and cancellation contracts. The poll schedule is exercised by
the fixtures and is not included in the downstream contract.

The [first run](verification.json) used the same pinned frontend and tools
as the opaque baseline. The matched application was supplied separately.
Its source hash covers the assembled application and driver.
