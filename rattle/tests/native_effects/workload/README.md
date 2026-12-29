# Retrying a request on the async runtime

A client submits a job at tick 255. The job must finish with the deadline
260. The caller has key 7, the service has one slot, and the worker has
one semaphore permit. A second request can fail at either of two layers.
The outer layer checks the key before the inner layer tries to take a slot.

`serve` installs three shared handlers around `retry(255).await`. The
timestamp is request data. Neither `retry` nor `send` takes a clock, a
context, a runtime handle or a service. `send` reads the current key,
calls `expiry` and submits the job. The elaborator infers `Clock` for
`expiry`, all three operations for `send` and `retry`, and no unhandled
scoped operations for `serve` or `main`. The script checks these rows.

The async runtime schedules the client on one worker. Here is what the
executable checks.

1. Submitting a job with key 7 takes the service slot before its first
   poll. The next request with the same key returns `Busy`.
2. A nested task context supplies key 9. The service returns
   `Unauthorized` even though the slot is still taken.
3. Async kit's `select` polls the first job before a ready alternative.
   The job takes the permit, records a start and yields. The alternative
   wins. Dropping the pending future returns the slot and the permit.
4. The retry uses the restored key 7. It holds the permit across a yield,
   checks the active context again on resumption and returns 260.
5. Exactly two jobs started. The permit is free and the client can take
   the service slot again.

Rattle checks that the authorization predicate establishes the worker's
precondition, that the clock adds five ticks and that a successful worker
reply carries its job's deadline. The clock uses the pinned async core
deadline calculation on a supplied tick. No wall clock is read. The
scheduler, task context and cleanup observations above are executable
checks. This example makes no general progress claim.

The handlers use direct operations. `Dispatch.submit` returns a
`Send` future, and Rattle's async machinery suspends it. The service
and its middleware retain their existing traits and contracts. The
worker adapter gives the pending future ownership of its semaphore
handle and counter. The business logic never owns those resources.

## Reproduce

From the repository root on x86-64 Linux, with the effects compiler,
the request extractor, standard library theorems, checked logic and Linux logic already built,
run

```sh
python3 -B rattle/tests/native_effects/workload/check.py /workspace --native
```

The directory argument contains the two Git clones. The script uses the
admission benchmark's snapshot and proof routines. It exports service
at `789d9fb93e6ef798697026e61920ef11f444fd8e` and async at
`9760a3cc0c571c3e7591f9cf216fabe855634e33`. Working tree edits are
ignored. Each invocation checks service, async core, runtime and kit
before checking the client. With `--native`, it also requires a Linux
verdict without extra axioms and runs the resulting executable. The
verdict checks 19 lexical receiver selections before async lowering.
A separate projection checks calls and poll transitions on the linked
client. These two checks do not identify each captured field of the
middleware futures with a source binding.

The five mutations try to reuse a permit, reuse the canceled future,
admit key 8 to a worker requiring 7, shorten the deadline and substitute
zero for the successful response. Each must fail at its intended stage.
