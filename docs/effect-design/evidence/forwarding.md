# R4 · Who owns the computation while it is stopped?

**Use an explicit consuming frame when a caller needs to retain work across a stop.** The new [forwarding module](../../../rattle/effects/src/forward.rt) composes ordinary Rattle types. The compiler checks moves, borrows, permissions and proofs as usual. The experiment keeps the existing lexical `handle!` API and adds no compiler pass, trusted primitive or implicit destructor.

## What to write

A waiting caller supplies its own return and cancellation actions. Once the child and caller have been packaged, a client can use the following pattern from [the cleanup example](../../../rattle/tests/native_effects/forwarding/cleanup.rt).

~~~rust
let pending = forward(begin(slot, first, second), Notify { fd: 2 });
let next = pending.advance(reply);
if stop {
    next.cancel();
    0
} else {
    next.resume(reply)
}
~~~

The exclusive loans are live in the frame. Each operation takes ownership of its receiver. The generic wrapper has private fields and implements neither Copy nor Drop. On returning paths it must be consumed or transferred to another owner. A transfer can postpone disposition. This property alone says nothing about eventual progress.

| Operation | Required proof | Permission |
|---|---|---|
| `forward(child, waiting)` | Both values move intact | Empty, inferred by R2 |
| `advance(reply)` | The child advances and the waiting caller stays unchanged | Child at this reply |
| `resume(reply)` | The child's answer becomes the waiting caller's input | Child plus waiting caller at some internal answer |
| `cancel()` | Both cancellation predicates hold on return | Union of child and waiting caller allowances |

The return proof quantifies over the actual intermediate answer. The public permission overapproximates it with `at_some`. A small private helper supplies the witness at the call where that value is known. This avoids extending the prover to search for existential witnesses under arbitrary unions. A tighter client policy could need a relation restricting possible answers.

The cancellation implementation calls the child first. Its generic postcondition proves the conjunction of both disposal facts. That conjunction alone cannot distinguish cleanup order. A separate [guard proof](../../../rattle/tests/native_effects/guards/README.md) shows how to specify order, including the observable prefix before completion.

## What the benchmarks establish

| Test | Positive result | Mutation that matters |
|---|---|---|
| [Two waiting callers](../../../rattle/tests/native_effects/forwarding/client.rt) | The leaf and both callers retain distinct loans across two advances. Stopping keeps the last accepted reply. Completion threads the answer through both callers. | Lose the frame at any stop, use it twice, re-enter with a live loan, promise rollback or reverse the answer dependencies. |
| [Cancellation-only IO](../../../rattle/tests/native_effects/forwarding/cleanup.rt) | An extra caller can request a write to descriptor 2 only on cancellation. | Require silence or change the descriptor. |
| [Ordered guard disposal](../../../rattle/tests/native_effects/guards/src/lib.rt) | Normal completion is quiet. On a returning cancellation there are two ordered write attempts. Before return, each observable prefix has the required payload and order. | Removing a write fails despite keeping the same permission and state updates. |
| [Service](r4-service/README.md) | The handwritten and reusable versions prove the same caller contracts, including dropping the guard when a resumed Holding is cancelled at await. | Moving the await ahead of the explicit disposition leaves an undroppable frame on a cancellation edge. |
| [Async](r4-async/README.md) | The two budget policies agree on both ordered answers. One commits atomically with respect to cancellation. The other can preserve an earlier grant. | Swapping policies breaks the caller's promise that an incomplete operation leaves the original budget intact. |

The forwarding example fixes three reply positions and takes arbitrary byte values. The A, B, A labels describe those positions. It does not route dynamically tagged requests. A second client swaps the waiting slots without recompiling the producer. A third adds a caller with a different policy. The trace proof applies to the concrete guards. Other uses of Forward need their own trace contracts.

### Practical impact

The service adapter uses 74 source lines including comments and whitespace versus 41 in the handwritten wrapper, excluding the shared leaf and clients in both cases. The existing leaf lives in another crate and needs a local adapter. The same return and cancellation caller bodies work in both versions with two additional trait imports. Both versions need the same two proof terms to connect the awaited future's guard to its initial value. The async benchmark uses the existing Future lowering and the library's own Budget relation. Neither library checkout is modified.

A fixed small wrapper is often clearer by hand. Use Forward when several callers share a protocol or the reply, answer and cleanup types vary independently. Preserve cancellation as a distinct contract in both designs. The generic Cancel predicate needed a universe parameter to express real Drop guarantees. Restricting it to Type 0 would have excluded the service case.

### Boundary for compiler work

Keep lowering of general resumable handlers experimental. A compiler pass would need to retain the correct live loans and initialized fields for every activation, including multiple suspended clauses from one site. It would need a checked cancellation path before crossing an await, a trace argument for partial cleanup, and a progress argument for bookkeeping. The tests do not establish general delimiter lookup, multishot reuse of exclusive state, bounded stacks, native performance or a whole-compiler verdict. No transfer of an exclusive frame into a duplicable continuation is justified here.

## Reproduce

The combined run passed 18 theorem and typing checks and 45 expected rejections across five groups. The counts include the same service controls run against both implementations.

Use the [R3 build and comparison setup](integration.md#reproduce-with-independent-clients) with service at `789d9fb` and async at `9760a3c`. Set LOGS to the directory printed by compare.sh. From the fork's inner rattle directory run

~~~sh
bash ../docs/effect-design/evidence/r4.sh "$LOGS"
~~~

The [driver](r4.sh) runs independent groups in parallel using the same R3 compiler and producer exports. Its [results](forwarding-results.txt) cover sliced theorems and typing. The modules in the forwarding chain are compiled separately and verified against their own exported contracts. For the lexical regression only, the binary's main function is exposed as a library function so sliced checking can accept it. There is no execution of the example writes or network traffic.
