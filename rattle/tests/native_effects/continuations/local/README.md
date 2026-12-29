# Local one-shot transfers

From `rattle/`, generate ordinary Rattle for a synchronous program with

```sh
python3 -B compiler/cli/scoped/suspend.py --backend local \
    tests/native_effects/resumable/forward.rt -o /tmp/forward.rt
```

The default backend still emits futures. The local choice is experimental.
The command above only generates source. To check the generated contracts,
run the linked executables and exercise a second crate, use

```sh
bash tests/native_effects/resumable/check.sh --local-only
```

A helper borrows one action per operation. Its caller's stack holds the
remainder of the computation. A reply returns along the call edge. Refusal
takes the error exit and runs ordinary Rattle cleanup. Each partial handler
wraps an outer error in `Some` so refusal by an outer handler bypasses the
inner exit clauses. A local refusal uses `None`. The outermost mandatory
handler has an uninhabited error type.

For example, in `forward.rt` the cache answers requests for key 1 itself.
For key 2 it can refuse locally or ask the parent. Local refusal leaves the
parent running with `None` as its child result. Parent refusal cancels the
whole computation. The test checks both results and the number of cache
hits and parent calls.

The local path supports immediate decisions. Use the coroutine path for
external waits, moved futures or boxed recursion. The frontend rejects
unsupported exits from open helpers. A bare `return;` in a simple helper
means successful completion. The local and coroutine dependency summaries
have separate formats. Source generation, application proofs and a
successful native verdict alone do not establish preservation of the
source transformation.
