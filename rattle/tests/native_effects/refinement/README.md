# A suspended reservation, from a Rattle future to the model

A transaction lends its caller's empty byte to `reserve`. The producer
sets the byte to one and saves a guard. Approval replaces the byte with
the reply. Cancellation drops the guard and clears it. The caller can
use the byte again after the handler returns.

The example uses an ordinary suspended operation through a function
call. The clauses following `handle` describe the **body** of the
handler. They become Rattle clauses on the generated async block.
`result` in that block is the successful byte. The enclosing transaction
returns an `Option<u8>` because its handler can cancel.

```rust
handle
    requires { slot.old ≡ 0 × count.old ≡ 0 }
    ensures { slot.new ≡ result × count.new ≡ 1 }
    canceled { slot.new ≡ 0 × count.new ≤ 1 }
{
    reserve(slot)
} with {
    Reserve.ask(_key) => answer,
}
```

## Counting publications

The operation declaration names an exclusive counter.

```rust
suspend effect Reserve {
    fn ask(key: u8) -> u8 charges count;
}
```

The enclosing transaction supplies `count: &mut u8`. Inside the handled
block, every function whose inferred row contains `Reserve.ask` receives
that borrow as an extra parameter. Its contracts can mention `count.old`
and `count.new`. The producer body cannot reset or shadow the counter.
Calls pass the borrow on to the next producer. Each `perform` becomes
`port.request_counted(count, key).await`. The frame audit checks the
charged constructor and its poll and finish targets.

The runtime requires room for one more request before constructing
the future. On the first poll it increments the counter and publishes
`Asked` before waiting for a response. Subsequent polls only wait.
Successful completion establishes an increment of one. Cancellation
keeps the counter between its initial value and that value plus one.
This covers both an unpolled future and a request dropped after
publication. A second request breaks the producer's one-request proof
even when the producer ignores its answer.

Counters measure publications. They do not count handler invocations
or scheduler polls. Counted operations cannot use `forward`, and
simultaneously live operations need distinct counter names.

## One rule for different futures

[Endpoint.antt](proofs/Endpoint.antt) works with Rattle's generated
`Scope-Value Q R F H`. The request payload `Q`, responder's reply `R`,
inner future `F`, callback state `H` and inner result `A` can all differ.
The rule takes the future's reachability and destructor predicates,
evidence that the handler installed this future, and the final evidence
returned by `run`. The callback may change state while the future runs.

For a scope driven by `run`, the final `reaches` proof has two parts.
The first projects the inner future's progress. The second records the
handler's calls. Each accepted call stores the previous callback state,
argument and reply in a list, newest first. A proof of `FnMut.post`
connects each entry to the next callback state. A refusal adds a final
call whose reply is `None`. A pending poll without a call preserves
the evidence. The list exists only in the proof.

`Relay.reaches` gives the same inner progress guarantee for a
forwarding handler. Its list distinguishes `Reply(value)` from
`Forward(payload)`. A relay can transform the argument before
forwarding, so the witness stores the actual outgoing payload as well
as the incoming argument. While waiting for a parent reply, a poll
can preserve the list unchanged. Local cancellation ends the history
with a separate `Cancel` transition.

`endpoint` uses the first part to recover the inner future's final evidence.
`refine` proves any predicate on the outer answer given two cases.
For `Some x`, prove the predicate using inner readiness at `x`. For
`None`, use the inner pending state and destructor guarantee together.

The two uses in [Lib.antt](proofs/Lib.antt) have different goals.

| Client | Request | Reply | Inner result | Guarantee |
| --- | --- | --- | --- | --- |
| Reservation | `u8` | `u8` | `u8` | A matching machine path with the final byte and a bound on the counter |
| Admission | `u16` | `bool` | `u32` | Every successful answer is at most 70001 |
| Mandatory admission | `u16` | `bool` | `u32` | Normal return always produces `Some` |

The admission handler checks a payload of 300. The executable tries
both Boolean replies and a refusal. The proof of the numeric bound
works for every response permitted by the checked contract.

The mandatory handler calls the same `classify` function with a `once`
clause. Its generated closure promises to return `Some` whenever it
returns. The proof uses `Scope.reaches` to obtain the final callback
postcondition in the refusal case. The generic `no_refusal` lemma
eliminates that case. Changing the clause to `=> None` invalidates
the proof without changing the producer. Cancellation of an enclosing
task and divergence are separate questions.

## How the reservation return proof works

The application theorem imports the same operation tree and suspension
machine as the standalone model. The test adjusts the module path for
the application proof namespace. It uses the compiler's elaborated
application and the checked `resumable` library.

1. Rattle verifies the guard's destructor, the producer's normal and
   canceled contracts, and the enclosing async block. The generated
   future type stays abstract.
2. The postcondition of `Handler::handle` identifies the inner future.
   The postcondition of `run` supplies a final scope, its `Future.reaches`
   evidence and its `Drop.dropped` evidence. The driver drops that same
   scope on return.
3. `transaction-returns` uses the actual `Scope` contract. A successful
   outer answer establishes inner readiness. A refusal establishes
   inner `Pending`. Only the latter path needs the inner destructor's
   evidence to deduce restoration from the async block's canceled clause.
4. The reservation instance of `refine` constructs a path in the typed machine to the observed return
   value and final byte. `Matches` also relates the concrete counter to
   the path's cost. `project` uses the machine's `verified` theorem to
   derive the transaction's return guarantee and the one-request bound.

The model starts with the guard installed. It charges one abstract
request and zero requests for cleanup. Rattle proves that a
successful run counted one and a canceled run counted at most one.
Cancellation must also cover a future dropped before its first poll.
The executable checks the particular refusal and approval runs, both
of which reach the request.

The endpoint rule is conditional on the checked contracts. The
reservation supplies the separate producer-specific path construction.
It does not prove
lockstep correspondence with every scheduler poll, derive the counter
automatically from arbitrary source, or establish termination. The
proof allows any response byte. A callback with a trivial postcondition
gives no further constraint on the reply. Connecting this history to
the publication counter requires a separate channel invariant. The
relay proof records the forwarding decision. It does not establish
that the parent received the payload or that its reply reached the
child. The runtime tests separately check the supplied decisions.

## Run

From `rattle/`, with the effects compiler, core and checked logic built,
run

```sh
python3 -B tests/native_effects/refinement/check.py --native
```

Omit `--native` to skip the Linux verdict and execution. Both modes
check the application theorem, typing, frame audit and negative cases.
One mutation removes a successful callback from the proof. This leaves
the history at the old callback state and fails the check against the
updated state. Another mutation replaces the forwarded payload with
the original argument. These have the same type, but the handler's
postcondition applies to the payload it actually returned.

The other mutations disable rollback, claim a wrong
cancellation result, insert a second silent request, substitute the
callback's drop evidence for the suspended computation's, map success
to pending, replace a mandatory reply with refusal, violate the admission bound and increase the model's
request price.
