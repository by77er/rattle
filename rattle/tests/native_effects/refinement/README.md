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
    reserve(slot, count)
} with {
    Reserve.ask(_key) => answer,
}
```

## How the return proof works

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
4. `refine` constructs a path in the typed machine to the observed return
   value and final byte. `Matches` also relates the concrete counter to
   the path's cost. `project` uses the machine's `verified` theorem to
   derive the transaction's return guarantee and the one-request bound.

The model starts with the guard installed. It charges one abstract
request and zero requests for cleanup. The program increments an
exclusive byte immediately before the request. Rattle proves that a
successful run counted one and a canceled run counted at most one.
Cancellation must also cover a future dropped before its first poll.
The executable checks the particular refusal and approval runs, both
of which reach the request.

This is an endpoint refinement conditional on the checked contracts.
It constructs a matching path for this producer. It does not prove
lockstep correspondence with every scheduler poll, derive the counter
automatically from arbitrary source, or establish termination. The
proof allows any response byte. The runtime tests separately check the
two supplied handler decisions.

## Run

From `rattle/`, with the effects compiler, core and checked logic built,
run

```sh
python3 -B tests/native_effects/refinement/check.py --native
```

Omit `--native` to skip the Linux verdict and execution. Both modes
check the application theorem, typing, frame audit and negative cases.
The mutations disable rollback, claim the wrong cancellation result for the
wrapper, overcharge a request, substitute the
callback's drop evidence for the suspended computation's, and increase
the model's request price.
