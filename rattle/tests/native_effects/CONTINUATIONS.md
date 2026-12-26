# From a linear frame to resumable handlers

## What works today

In this fork, [item parsing](../../compiler/syntax/src/parser/items.rt) accepts effect and handler declarations through the trait and impl paths. [Expression parsing](../../compiler/syntax/src/parser/primaries.rt) lowers `perform receiver.op(args)` to an ordinary method call. This supports implementations such as [Tap](requests/src/lib.rt) and its [Silent and Trace handlers](adapters/src/lib.rt). The implementation returns a reply to the caller. A direct-return operation cannot inspect what the caller does with the reply. The [handle! example](capture/src/main.rt) instead delimits the suffix at a single lexical site. Its handler gets a closure and can inspect its result, reuse it when the bound permits, or cancel if the bound includes Drop. This is local capture via a declarative macro. It cannot recover a chain of callers.

[frames](frames/src/lib.rt) is a **handwritten lowering target** for one suspension. A private field holds an exclusive borrow. The handler explicitly constructs a Pending value, then must consume it. Resume writes the reply and returns the old byte. Cancel preserves the old byte. The handler compares the returned byte with the reply, so some work really does follow resumption. [variants.sh](variants.sh) exercises lost frames, double resume and a wrong cancellation postcondition.

The programmer supplied the live variables, the continuation body and its two exit contracts. No compiler pass discovered them, intercepted a call, delimited a stack or synthesized a cleanup path. There is no general continuation value in this test. [Replay](replay/src/lib.rt) isolates a case in which repeated use is safe. The frame holds only a shared input. Each call obtains a fresh exclusive loan of the output, uses it, and returns the prior byte. The caller can reuse the same slot sequentially. For an arbitrary run-time count, [one loop invariant](replay/proofs/Invariants.antt) suffices. After the first write the slot contains the input. Only the first call can observe a different value. There is no need to enumerate the possible iteration counts.

This example still requires a programmer to separate the input from the destination. A compiler would have to identify such a separation and justify it from the captured loans. A shared reference can also point to interior mutable state. Sharing it can be safe while changing the results seen by another branch. A general handler therefore needs an explicit policy for state shared across resumptions. A deep copy is meaningful only for data that can be duplicated with the required semantics.

Everything below is an implementation proposal.

## A first acceptance test

Consider a deep handler for Ask with this **pseudocode**. A handler is deep when resuming reinstalls it for the remaining body. The clause itself runs with the outer handlers.

~~~text
body:
    x = perform a.ask()
    write(1, x)
    return x + 1

handler for a.ask(k):
    answer = resume(k, 7)
    write(2, answer)
    return answer
~~~

Assume byte arithmetic in range and successful writes. The expected application events are write(1, 7), write(2, 8), followed by return 8. A method that logs before returning the reply reverses the order and cannot yet know the answer. Both implementations can satisfy the same set of permitted descriptors. Test the ordered application trace and the result separately from the allowance proof.

For a stronger test, install A inside B. The body asks A, asks B, writes zero to 3, then returns zero. Each handler resumes once, writes the returned bit to its own descriptor and flips it. A writes to 1 and B to 2. The expected writes are (3,0), (1,0), (2,1), followed by return 0. B captures the remaining computation including A's pending clause work. Reversing a single global list of requests gets the two clause writes backwards.

## Proposed internal calling convention

Start with one statically known delimiter inside a function, no escaping frames, fixed input and answer types, and ordinary, movable saved locals. Each operation has a request type P, reply type R and a reply contract. The enclosing handled computation has answer type A. R and A need not coincide. Use generated internal types and ordinary MIR calls. Keep the existing ABI for any exported function whose requests close locally.

| Entry | Ownership transfer and result |
|---|---|
| enter(args) | Move the arguments into a new activation and run to completion or the first request. |
| stop at label i | Save the live places and initialization state. Return either Done(A) or a site-specific Request_i(P_i, K_i). |
| resume_i(K_i, R_i) | Consume the unique token, recover the label's saved locals, bind the reply and run to the next stop. A driver interprets further requests until it can return A to the waiting clause. |
| cancel_i(K_i) | Consume the same token, discharge the site's cancellation contract and destroy exactly the still-owned values. Offer this entry only with a verified cleanup path. |

Use a finite tagged sum of sites so a request cannot be paired with a reply from a different operation. K_i carries the right to access a **specific** activation at label i. A tag alone is forgeable. Keep constructors private, deny Copy and implicit Drop, and scope each token to its handler. For the first implementation the delimiter owns stable storage until its driver returns. Reuse a slot only after its token is consumed. Each repeated request produces a fresh logical ownership token even if it reuses a physical address. A clause retains only its own locals across a call to resume. Give nested activations distinct storage.

A non-tail clause can build up one ordinary call frame per resume. Account for stack reservations and the existing overflow caveat. Unbounded chains would need a trampoline and explicit storage for pending clauses, each with its own cleanup obligations. A heap-backed implementation must charge allocation and disposal to the caller. A generic exported function that may suspend needs an explicit transformed interface with layout and entry witnesses. Reject crossing an ordinary indirect call, FFI boundary or untransformed caller until that interface is available.

## Compiler and proof work

1. **Preserve the suspension site.** Introduce a distinct elaborated operation for resumable requests before the current method-call desugaring loses the distinction. Resolve the instance and its delimiter lexically. Keep ordinary handlers on the existing call path. Model a resumable request's normal and cancellation successors explicitly. [RangedCoroutine](../../compiler/body/src/ranged/coroutine.rt) provides a pattern for checking frame handles, kept variables and per-site bodies.
2. **Check each exit.** Use [borrowck's suspend and may_cancel](../../compiler/borrowck/src/walk/flow.rt) as the starting point for path-sensitive move and loan checking. Transfer the exclusive loan into K. Reject handler access through an alias while it is outstanding. Keep move flags for partially initialized values. Check cancellation independently, including cleanup order, lock obligations and every implicit drop. A missing cancel proof forbids abandonment. Linearity on returning paths does not establish termination or rule out resource leaks through arbitrary storage.
3. **Lower to existing MIR.** [state_machine](../../compiler/lower/src/coroutine.rt) and [frame emission](../../compiler/lower/src/emitter/frame.rt) already create entries, save and restore locals, and dispatch on labels. Generalize the suspension payload and reply slot. An async poll's Context and Poll result do not encode that protocol. [MIR coroutine denotation](../../logic/semantics/denotation/src/Coroutine.antt) uses a u32 tag and faults on an unsaved local read. Ensure each resume label is reachable by its label lookup, which excludes labels nested in with_storage.
4. **Generate proof evidence.** Extend [proof-term frame handling](../../compiler/proving/proof-terms/src/handles/coroutine.rt) and [await generation](../../compiler/proving/proof-terms/src/futures/awaits.rt). Follow the saved-state ownership judgment in [States](../../logic/checker/src/Async/States.antt), [Pins](../../logic/checker/src/Async/Pins.antt) and [Resuming](../../logic/checker/src/Async/Resuming.antt). Prove the corresponding save and restore rules in [Frames](../../logic/coroutines/src/Frames.antt) and [Labels](../../logic/coroutines/src/Labels.antt). [coroutine_implements](../../logic/coroutines/src/Functions.antt) supplies the existing resume and drop theorem. Its hypotheses must be established or generalized for the new entry contracts.
5. **Check behavior at both levels.** At each call require [DoesNoMore](../../logic/descriptions/src/Mode.antt) for applicable native effects. Separately show that executing the generated driver simulates the interpreted source request tree, preserving replies, results, ordered native events and fault freedom. Quantify over every permitted reply. For infinite executions use finite observable prefixes and a separate progress argument under the original fairness and termination assumptions. The existing backend theorem starts at MIR. It cannot establish correctness of a new source transformation by itself.

A useful local invariant at suspension i is ownership of the saved live places, the outstanding loans, a unique right to resume or cancel, and the handler environment needed after resumption. The clause receives the request resources. It must supply the promised reply resources before resume. The resumed computation returns the handled postcondition to the clause. Check the clause's suffix against that postcondition. Include the prefix, resumed body, suffix and actual cleanup costs in the native upper bound. On the cancellation branch charge cleanup in place of the resumed suffix of the body. Never erase a builtin merely because the corresponding abstract request was handled.

## Stages and library implications

- **Local one-shot.** Generate the equivalent of frames from one syntactic site, then exercise both exits and all three existing frame mutations. Reject suspended references into a movable frame, escaping tokens, unsupported locks and reentrant mutable borrows.
- **Nested deep handlers.** Support multiple sites and forward unhandled instances with the inner delimiter restored on resume. Run both ordering tests. Add a branch where the clause cancels after acquiring a resource and a denial test where the cleanup exceeds its budget.
- **Cross-function suspension.** Transform each potentially suspending caller to save its own live state. Compose the child request with a parent continuation. Prove inner-to-outer disposal and re-entry into each saved handler environment. Compare generated artifacts using [the common resume pass](../../compiler/backend/passes/common/resume/src/lib.rt) and [baseline dispatch](../../compiler/backend/codegen/baseline/src/statement/coroutine.rt). These handle MIR labels. Capturing a chain of callers remains frontend and proof work.
- **Async integration.** Track a pending future’s saved continuation until completion or cancellation. Include destructor permissions for each retained value. Keep separate summaries for creation, polling, ready disposal and cancellation. Cross-worker transfer requires Send evidence and a policy for reconstructing the polling environment.

Multi-shot resumption remains outside these stages. Duplicating a continuation that owns an exclusive loan duplicates its authority. Making the reply Copy does nothing to fix that. Investigate replay only with explicit duplication proofs for the full captured resource context.

## Research pointers

- [Bauer and Pretnar, Programming with Algebraic Effects and Handlers](https://arxiv.org/abs/1203.1539) gives the instance and deep-handler semantics.
- [de Vilhena and Pottier, A Separation Logic for Effect Handlers](https://cambium.inria.fr/~fpottier/publis/de-vilhena-pottier-sleh.pdf) describes request and reply protocols with owned resources.
- [Sivaramakrishnan et al., Retrofitting Effect Handlers onto OCaml](https://arxiv.org/abs/2104.00250) gives a one-shot runtime design for comparison. Stack switching would need a separate Rattle backend and memory-model argument.
- [Xia et al., Interaction Trees](https://arxiv.org/abs/1906.00046) develops compositional event interpretation for recursive programs.
