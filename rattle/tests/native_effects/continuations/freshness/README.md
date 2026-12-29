# Reusing a request site

Run from `rattle/` with the effects compiler, core, Linux logic, AnTT and
the current request extractor built.

```sh
python3 -B tests/native_effects/continuations/freshness/exercise.py
```

Use `--extractor PATH` for an out-of-tree build with `--coroutines` support.
The driver builds the runtime and client, checks the linked verdict in a
fresh cache, runs its binary and tries removing the reply guard. The
mutant must fail the return proof for `exchange`.

## What is checked

A client retains `issued` across splits of one channel. Each call to
`exchange` uses the next serial as its ticket and passes the counter to
`request_counted`. At 255 it refuses further work. The return proof requires
a successful acceptance to record the new serial. Rejection and cancellation
leave the previous acceptance intact. Cancellation can charge zero or one
publication. The `batch` loop invariant accounts for repeated visits to one
await label. A successful batch charges exactly the requested number, and
a failed or canceled batch charges at most that many.

The linked checks cover the poll and cancellation layouts for `batch`,
`exchange` and `request_counted`. The additional equations in `Revoke.antt.in`
pin the counted request's tag 1 resident to field 4, check its cancellation
arm calls `Wait::drop` on that field, and check the destructor writes
the nullary variant 0 (`Idle`) to `self.channel.stage` via `Cell::set`.
The function IDs and field positions are specific to this runtime layout.

## Observable checks

The binary checks these cumulative values immediately, before each new
split can reset the channel. Each ticket increments a release counter on drop.

| Event | Issued | Accepted | Releases |
| --- | ---: | ---: | ---: |
| Cancel before first poll | 0 | 0 | 0 |
| Cancel with a reply waiting | 1 | 0 | 1 |
| Return the canceled serial 1 for request 2 | 2 | 0 | 2 |
| Accept 3 and cancel while waiting for 4 | 4 | 3 | 4 |
| Complete three iterations at the same site | 7 | 7 | 7 |
| Cancel a queued request without a handler | 8 | 7 | 8 |
| Advance to 254, accept 255, refuse to wrap | 255 | 255 | 9 |

The serial check is a client protocol. It relies on preserving the counter
and does not authenticate replies. The ordinary `Cell` contract hides
contents, so the linked equations establish the reset instructions and
the binary tests their effects. This fixture does not prove arbitrary
handler behavior, exactly-once cleanup for every execution, or freshness
for clients that reset their counters.

## Polling after completion

Both `Scope` and `Relay` set a private terminal bit before returning
either a successful value or a refusal. A later poll immediately returns
`Pending` without polling the child, dispatching another callback or
waking the driver. The owner still needs to finish or drop the adapter.
`Future.suspends` rules out another ready result from a terminal state.

`Terminal.antt.in` checks the guard and both explicit ready sequences
on each linked poll body. For each adapter and each outcome, the native
test polls twice more and checks exactly one callback, one child poll on
refusal and two on success. Two deliberately unproved builds omit the
refusal write from one adapter at a time. The extra child polls must
trigger the corresponding failures, exits 9 and 10.
