# Handling a request across calls

Run `bash tests/native_effects/resumable/check.sh` from `rattle/` with matching development compiler, core interfaces, contracts, theorem and checked Linux logic. This checks producer and consumer separately, asks Rattle for native verdicts, rejects conditional verdicts and runs each binary. It also checks why invalid examples fail.

A parser needs one byte. In [input.rt](input.rt) it obtains that byte through a helper.

```rattle
suspend effect Input {
    fn read() -> u8;
}

fn read() -> u8 {
    perform Input.read()
}

pub fn parse() -> u16
    ensures { 0 < result × result ≤ 256 }
{
    read() as u16 + 1
}
```

An independently compiled [caller](handled.rt) chooses an interpretation.

```rattle
let result = handle { input::parse() } with {
    input::Input.read() => Some(41),
};
```

The operation response is a byte. The parser's result is a wider number. The handled expression returns `Some(42)`. Returning `None` from the handler abandons this request. It also abandons the computation waiting at the request and makes the whole expression return `None`.

To see the generated Rattle and check its proofs with fresh operation summaries, give the driver a new output directory.

```sh
root=tests/native_effects/resumable
python3 -B compiler/cli/scoped/check.py --core --suspend -o /tmp/read-example \
    input="$root/input.rt" handled="$root/handled.rt"
```

## How it runs

1. The opt-in [pass](../../../compiler/cli/scoped/suspend.py) computes a fixed point of outstanding operations over free-function calls. A handler discharges its own operations. Each remaining operation contributes an exclusive typed port argument and makes the function asynchronous. Its callers await it.
2. Each installed operation gets a fresh local [channel](../../../effects/resumable/src/lib.rt). Splitting the channel once gives an exclusive requester and a handler. Only the private request future takes replies. It holds the port borrow until completion or cancellation.
3. The request posts its payload and yields `Pending`. All intervening callers retain their locals in Rattle's existing pinned future frames. The corresponding handler consumes the pending argument, calls its callback once and stores the response. It signals the task waker so the next poll can resume the computation. An unrelated pending child stays pending.
4. The next poll observes the response and runs the suffix. The same handler remains installed for later requests. Each intervening scope preserves the wrapped child's transition. A scope reporting cancellation leaves the child pending for disposal. Finishing or dropping the scope drops that pending child and clears the pending slot.
5. The local driver polls closed computations synchronously. It assumes every wait is served locally. External asynchronous events require polling the library's scope with an executor. No heap allocation or copied native stack is required by the channel protocol.

[Nested handlers](nested.rt) exercise a two-site byte stream with an intervening Boolean gate. The outer byte handler receives both requests. The second request observes the first byte across the gate. Refusing the gate leaves the borrowed slot unchanged. [The direct API](producer.rt) additionally checks the same cancellation postcondition on a separately compiled function, even when a caller drops the computation before polling or after a reply has been queued.

The producer also exports `transfer<T: Drop, C: Consume<T>>`. The caller supplies two non-copyable tokens and a receiver implementing the trait. The producer moves the first token out of the pair before suspending, passes it to the receiver on resumption and keeps the second token across another call. The executable checks the order of the two method calls, including a run where cancellation prevents the second. Moving the first token twice or writing the receiver while suspended fails borrow checking.

[The generator](generator.rt) gives the stream two operations. `emit` yields a byte to a stateful handler that can stop at the first item. A single boundary returns one optional answer regardless of its number of operations. An optional pair of clauses `return output => Ok(output), cancel => Err(1)` maps the two exits to a different type. The handler retains the sum of the items it actually saw.

[Meter](instances.rt) declares two instances with the same operation signatures. An inner scope handles only `debit.amount`. Calls to `credit.amount` and `debit.enabled` reach the outer scope, which can still cancel the entire computation. The next call to `debit.amount` after leaving the inner block uses the outer handler again.

[The cache](forward.rt) decides at each request whether to answer, cancel locally, or forward to the enclosing handler of the same operation. A clause marked `forward` returns `Route::Reply(value)`, `Route::Cancel`, or `Route::Forward(argument)`. It retains the operation in the function signature. While a forwarded request is outstanding the inner child remains pinned, and its relay holds the exclusive outer port loan. After the outer response the cache handles the next request again. The test distinguishes inner cancellation from outer cancellation by checking the two nested answer layers and both counters.

## Where a suspended call lives

An ordinary suspended caller stores its child future inline until the child returns or the caller is dropped. A recursive call would make the frame contain itself. In [the recursive example](recursive.rt) each caller retains a digit, lets its child borrow a local balance and commits the sum only after the child returns.

```rust
let mut pending = *balance;
let tail = boxed descend(depth - 1, &mut pending);
tail.saturating_add(digit as u16)
```

`boxed` selects an owned, pinned allocation for this call. It requires the allocator. Every cycle of local suspended calls must cross such a link. A fully handled block that runs to completion inside the caller does not need to store a child across an outer suspension. Pinning makes the recursive layout finite. Polling and dropping still take stack space proportional to the active depth.

Some callers need no frame. In this example `lookup` calls `visit`, which just requests a digit. Both return the underlying future directly. This optimization applies to private, monomorphic scalar functions without contracts whose entire body forwards simple scalar arguments to a local suspending call or operation. Public functions, functions with contracts and functions with work after resumption keep their frames.

Run `tests/native_effects/resumable/storage.sh` from `rattle/` with the standard library built. The native test checks one request at depth zero and 17 requests both on completion and on cancellation at the deepest call. The contract proves that success writes the result and cancellation preserves the caller's original balance. The negative test moves a write ahead of the recursive wait and requires the cancellation proof to fail. The MIR checks follow both forwarding constructors and check the pin, poll and finish targets. Mutations restore a redundant frame, bypass a constructor or omit a pin on a nonrecursive edge so the altered programs still type check.

## Verification boundaries

The [AnTT proof](../../../effects/resumable/proofs/Lib.antt) transports a wrapped future's reachability through each poll. For every seed reaching the old child in a pending state, the new child is reachable with the matching output on success, or is still pending on cancellation. The proof also tracks the reachability invariant of the local polling loop. The compiler checks the typed source after elaboration, including the producer's postconditions, drops and cancellation obligations. Negative cases cover overlapping loans, a repeated move, writing a borrowed slot, a mismatched response, lost linear state and a false postcondition at each of three suspension points.

The native verdicts cover generated Rattle code. The test checks exit status at runtime. No correspondence theorem connects the source pass to the effect calculus yet. The cell hides its contents from contracts, so the poll proof alone does not certify the identity of each response, the number of callbacks or eventual completion. Use fresh summaries with the corresponding producer source. Reading a stale standalone summary does not establish its authenticity.

This is single-shot handling. The callback can answer or stop. It cannot duplicate, store or call the continuation directly. Captured values that survive a suspension must admit cancellation by drop. The supported source subset uses direct named calls, one simple payload or none, and simple response types. It excludes unboxed recursive suspension cycles, operation law syntax, arbitrary control transfers through the boundary, general dynamic dispatch and general higher-order row inference. The normal Rattle verifier still checks contracts on the surrounding functions.

## Reusing a continuation after a choice

[Search](search.rt) asks one question through an intervening function. The reply contains two alternatives. The caller keeps the code following the choice in a reusable closure. It runs first with 40 and then with 2. The first branch replaces 1 with 40, the second sees 40 and replaces it with 2. The prefix and the handler each run once. Cancelling the request skips both branches.

[`Choice<R>`](../../../effects/resumable/src/choice.rt) owns the two alternatives. Its methods consume the pair and return both answers. A shared continuation needs the preconditions for both calls. An exclusive continuation needs the first precondition and a proof that every state allowed by the first postcondition permits the second call. Its postcondition exposes this intermediate state.

[The contract tests](branches.rt) prove the two state transitions with the second requiring exactly 40, and check independent shared reads producing two linear receipts. The verifier rejects changing the requirement to 41. It also rejects using an exclusive closure through shared access, moving out a captured ticket, concurrent reborrowing, consuming the same choice twice or losing one receipt.

This is an explicit two-branch continuation. Only the supplied closure is reused. A shared borrow alone does not prove independence in the presence of interior mutation. The shared example uses an immutable byte and proves each answer. No pinned frame is cloned, and no arbitrary call stack is inferred to support replay.

## An effectful task

Run `bash tests/native_effects/resumable/check.sh --poll-only` from `rattle/` with the same core artifacts. It rebuilds the resumable library locally, checks the task's theorem and native verdict, runs the executable and verifies why the invalid variants fail. The full script includes these checks.

[The task](task.rt) borrows a local from its pinned parent. It awaits a yield, an input request and another yield. The scope responds only to its own operation. The other waits pass through to the driver.

| Poll | Event | Outcome if the driver stops here | Finished yields |
|---|---|---|---:|
| 1 | The first yield wakes the driver | Cancel, retain 41 | 0 |
| 2 | The handler queues a response and wakes the driver | Cancel, retain 41 | 1 |
| 3 | The child takes the response and starts its last yield | Cancel, retain 41 | 1 |
| 4 | The child commits the response and returns | Complete with 42 | 2 |

### What the verifier checks

The yield future declares three phases. It starts in phase 0, may still be pending in phase 0 or 1 and can report `Ready` only in phase 2. Its `suspends` predicate forces the first poll to be pending. The [Ready proof](task.antt) shows how that poll result follows from a valid starting state. The completion contract and an effect-free assertion require phase 2 when `finish` consumes the yield. The compiler inserts this call at the end of each completed `await`. The parent and child cancellation clauses preserve the original slot. The generic scope proof separately preserves the child future's reachability. The driver owns a droppable scope, so after polling it may drop the wrapper.

The proof mutations mislabel the pending and ready phases, assert the wrong phase on completion, and try to finish a fresh future. The ownership mutations finish the same future twice, let the handler outlive its local channel, move a pinned task and demand `Send` for the local scope.

### What execution checks

Each poll receives a distinct waker. The driver expects one notification to the current waker on each pending poll and none on completion. Three fault cases suppress the queued reply's wake, duplicate it or direct it to the previous context. Each must stop before the next poll, preserve the original slot and finish only the first yield. A handler that refuses the request also leaves 41 intact.

These counts describe this task. A general executor can coalesce wakes and poll spuriously. Core's wake method has no delivery postcondition. The executable tests delivery and finish counts, while the proofs establish local state and cancellation properties. The runtime still needs a scheduler for external events, a context for each poll and pinned storage for the suspended future.

## What cancellation releases

[The reservation](reservation.rt) writes an amount before asking for approval. Its guard clears that amount unless explicitly committed. The async contract proves the final balance for both replies and a zero balance on cancellation, including before the first poll. The generic cancellation operation consumes the pending task. It charges the destructor's permission, requires the destructor's termination condition for totality, and exposes its drop predicate on return. This makes cleanup that can block distinguishable from an unconditional release. The tests reject a wrong refund, an incorrect cancellation guarantee, hiding the destructor's effects, promising termination without evidence, double cancellation and reuse of a cancelled task.

[The selector](cleanup.rt) returns a reference to one of its caller's two inputs. Its return clause wraps the reference in `Ok`. The cancellation clause reads the trace of two guards dropped in nested callers. The executable checks inner-before-outer cleanup on both exits, including that both guards have run before the cancellation clause inspects the trace. Changing the result to borrow a handler-local value fails lifetime checking. Giving the cancellation clause a different error type fails type checking. The guard trace is an execution check, separate from the proved reservation balance.

## Checking the translation against the reference machine

[The transfer probe](transfer.rt) asks two instances of the same operation for bytes. The first request crosses an inner handler before reaching the outer one. Its reply changes an exclusive slot. The second request reaches the inner handler. The final request runs after leaving that scope, with a key computed from the inner answer. Three kinds of guard record when each frame releases its resources.

[The independent model](transfer.py) expresses the same computation using the reference machine's `Call`, `Resource`, `Handle`, `Resume` and `Cancel`. It imports no lowering code. The test appends the model's expected observations **after** lowering. For two seeds, two response masks and four stopping policies, the native executable compares its final answer, slot and ordered events. The event word records the operation instance and key on entry, the reply on resumption and each guard on release. For these inputs all data fit in three bits, distinct from the event markers. The longest trace uses 13 hexadecimal digits.

With seed and mask both 1, these are the expected results. Inner cancellation produces a fallback key of 7. Outer cancellation immediately exits with 255.

| Stop | Answer | Slot | Event word in hex |
|---|---:|---:|---|
| Never | 3 | 2 | `810b902c832ba` |
| First left request | 255 | 1 | `81bca` |
| Right request | 3 | 6 | `810b90c876ba` |
| Second left request | 255 | 0 | `810b902c83ba` |

The final left request relies on deep reinstatement of the outer handler, including its state. Shallow resumption would need a distinct rule governing who handles that request. These examples require only deep resumption.

The unchanged probe must receive an unconditional native verdict. Nine deliberately corrupted copies of the generated code are compiled without proof and run against the unchanged observations. Each must fail at its predicted first case. They cover a same-typed port swap, wrong payload or reply, stale caller local, lost write, reset handler state, early cleanup, and incorrect cancellation transfers at both delimiters. These tests compare observable transitions on a bounded corpus. They do not inspect raw MIR layouts or prove a correspondence theorem for arbitrary source programs.

## Choosing an answer type

A request has a response type. A computation waiting for that response can produce a different result. The surrounding handler decides what to return to its caller. Without exit clauses it returns `Some(result)` on completion and `None` on cancellation.

[The nested example](answers.rt) checks permission partway through two state updates. Its gate replies with unit, the computation produces a `u16`, and the handler returns a `Result<u16, u8>`.

```rattle
handle { work() } with {
    Gate.check() => if stop == 1 { None } else { Some(()) },
    return total: u16 -> Result<u16, u8> => { perform Writer.append(0); Ok(total) },
    cancel => { perform Writer.append(9); Err(1) },
}
```

The two annotations on `return` are independent. The colon checks the completed value bound to `total`. The arrow checks the common type of both exits. You can write `return total => ...` when Rattle can infer both types. When both exits yield `None` and nothing else determines the element type, `return _ -> Option<u8> => None` supplies the missing information. An explicit transformation must cover both exits.

Each exit runs outside its own handler. In the example, the enclosing writer receives the final digit from the selected exit. It pairs the result with the digits so far. The outer state handler inspects that pair, increments successful answers and adds the final state. When the state handler cancels, it never receives a writer answer. Its cancellation clause supplies zero for the unavailable log.

| Stop condition | Result | Writer digits | Final state |
|---|---|---:|---:|
| None | `Ok(8)` | 250 | 5 |
| Gate refuses | `Err(1)` | 29 | 2 |
| Writer refuses second digit | `Err(2)` | 2 | 5 |
| State refuses second update | `Err(3)` | 0 | 2 |

The `charge` example requests the same operation from each exit. Both requests reach the outer instance. Even a request that appears only on cancellation must be handled by an enclosing scope or passed to the caller. Ordinary operation callbacks remain synchronous. Only the computation and the two exit expressions can suspend directly.

## Requiring one reply

The [suspended capture examples](capture.rt) reproduce the four cases and five checks from the [lexical examples](../capture/src/main.rt). An operation clause can bind its reply right explicitly.

```rattle
handle { replace(slot, value) } with {
    Ask.ask(input) once k => k.resume(input),
    return previous => !previous,
    cancel => false,
}
```

Here `k` authorizes one reply. It has neither Copy nor Drop. Its `resume` method consumes it and returns a private, linear receipt. The driver extracts that reply, polls the suspended computation again and eventually supplies the computation's result to the `return` clause. The method itself does not synchronously call the suffix. The one-reply obligation applies on normal return from the operation clause. It makes no promise that the driver runs forever or that an enclosing task cannot be cancelled.

The compiler wraps a mandatory reply in `::core::option::Option::Some`.
The [name-shadowing test](hygiene.rt) declares a function named `Some`
that always returns `None`. Calling it during lowering would turn a reply
into cancellation. Generated names refer directly to the dependencies.
Expressions you write inside a clause keep their usual name resolution.

| Lexical case | Suspended case |
|---|---|
| `run` | A borrowed slot crosses an ordinary call. The return clause negates its previous value. |
| `guarded` | An optional outer reply skips the nested request on cancellation. The inner request requires one reply. |
| `explore` | One response carries two choices. `branches! { shared ... }` captures the suffix and reads the same configuration twice. |
| `advance` | `branches! { sequential ... }` captures an exclusive borrow. The second branch observes the first write. |

The branch macro expects a pair with fields `.0` and `.1`. It captures just the synchronous suffix after the reply. It never duplicates a pinned future. The tests reject losing or reusing the reply right, forging or discarding its receipt, replying with the wrong type, and using a shared callback for an exclusive write.

## A refund that can wait

[The refund guard](refund.rt) must release the balance when its destructor returns. An amount above 100 permits a panic. Without prior authorization the destructor waits for an atomic acknowledgement before clearing the balance. A caller with authorization and a balance at most 100 proves unconditional termination and an empty permission set. The verifier rejects promising unconditional progress or removing the panic permission from the general caller.

The dispute task holds this guard over a request. The handler acknowledges the refund and cancels the request. The executable verifies the balance is clear after cancellation. A second build withholds the acknowledgement. Both programs receive unconditional native verdicts with the same cancellation postcondition. Only the first returns during the test. The one-second timeout on the second program is an observation. The postcondition describes the balance when cleanup returns and supplies no general liveness guarantee.

## Cancelling a worker task

From `rattle/`, run `bash tests/native_effects/resumable/threaded.sh` with matching development compiler, checked Linux logic and standard library interfaces, contracts and theorems. This isolated suite uses the existing library artifacts read-only. It builds the resumable library in a temporary directory, checks one proof at a time and requires unconditional executable verdicts. Each executable runs ten times with a timeout.

The [worker](threaded.rt) borrows the caller's state exclusively and creates its own handler. After one poll a reply is queued, and the worker notifies the caller through an atomic command word. Only then does the caller decide whether the worker should poll again or cancel. Completion commits 42. Cancellation drops the queued reply and leaves 41. The async function proves that completion writes its result and cancellation preserves the original value. The executable checks the two outcomes after joining.

The command crosses threads. The channel and its pending scope stay on the worker. Negative tests try sending the scope to another worker, moving the pinned task and overwriting the suspended loan. The upstream `tests/programs/migrating` example also checks a legal transfer of a pinned borrow to another thread when the underlying future is safe to send. The scheduler must still give both threads a turn. These runs supply no general scheduling or progress guarantee.

Pass `--extended` to include separately compiled futures in `separate`, cleanup across `destructors/layers`, level-polymorphic futures in `levels`, cancellation contracts in `by_hand/clauses`, opaque futures in `impl_trait` and the exact output of `tests/dialect/async_blocks`. The `levels/code` proof predates the two inferred callback permission checks. The script extends a temporary copy of its proof with both inclusion proofs. It leaves the upstream sources and shared artifacts untouched. Run the core-only `check.sh` separately for the async block, cancellation and delayed-future regressions.
