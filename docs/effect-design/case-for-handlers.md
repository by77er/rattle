# Dissent · Test handlers before freezing the summary format

The strongest case for C today is a library author who has to publish a reusable traversal before knowing which clients will suspend inside it. A summary that describes only ordinary returns leaves a costly decision to that author. When a client later needs control over the traversal’s suffix, someone must supply a second interface or migrate callers. C could let the author opt into suspension once and prove a generic rule for forwarding requests. That is a reason to test C while designing B.

## Combine two cases

Take the [callback sequence](../../rattle/tests/native_effects/callbacks/src/lib.rt) through two separately compiled forwarding helpers. Give the traversal a suspension-aware interface from the start. Under the [nested delimiters](../../rattle/tests/native_effects/CONTINUATIONS.md), let each invocation of the first callback ask the inner handler and the middle callback ask the outer handler. The caller then logs bit zero and returns it inside both delimiters. Each clause resumes once, logs the answer and flips it. Tag the inner clauses by request number.

| Outcome | Expected observations assuming successful logs |
|---|---|
| Resume throughout | Body 0 → inner 2 reads 0 → inner 1 reads 1 → outer reads 0. Return 1. |
| Outer cancels and returns 0 | Only the first inner and outer requests occur. Dispose of the first inner clause’s saved guard exactly once. No normal logs. |

The second inner clause finishes while the first still waits. A single storage slot for that request site loses a live guard. A direct callback that returns only a reply cannot inspect the later answer. A generated machine in B can keep both guards and expose a generic step interface. That is C’s strongest competitor.

## Experiment and verdict

Publish each traversal and its proof with a silent middle callback as the first client. Add the outer request in a second client without giving either traversal generator access to that client’s body. Allow B a generic request parameter and generated states. Give C a checked suspension convention and repeat with callback projections replacing open rows. Require the table above, rejection of a double disposal, and a bound on actual dispatches including the canceled request. Count changed upstream declarations and proof obligations, separating recompilation from source edits. Record peak saved bytes and proof time.

**Prototype C now. Keep B as the production recommendation.** C earns priority for these libraries if it preserves the published interface and proof where generic B requires repeated edits under equal guarantees. If projections also pass, the evidence supports suspension alone. No comparison has yet demonstrated that advantage. Both designs still owe the resource and event proofs.
