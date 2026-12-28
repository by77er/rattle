# Generate a linear frame from the two branches

The compiler already lowers a move closure into an environment with a call method. [suspend!](../../../effects/src/frames.rt) gives it **one** closure for both outcomes. A live permit or exclusive reference can appear in both branches because only one branch runs. Splitting this into two closures would try to capture the same linear value twice.

~~~rust
use effects::suspend;
use effects::forward::{Cancel, Resume};

let child = suspend! {
    resume (answer: u8) { *slot = answer; answer }
    cancel { 0 }
};
let pending = suspend! {
    after child;
    resume (answer: u8) { *status = answer; answer }
    cancel { *status = 1; 0 }
};
if stop { pending.cancel(); 0 } else { pending.resume(reply) }
~~~

The frame wrapper has neither Drop nor Copy. Both transitions consume it. The optional `after` uses [forward](../../../effects/src/forward.rt), so a child advances without running the parent. The final reply runs the child before the parent. Cancellation follows the same inside-out order on returning paths. An abort or a blocked inner cleanup gives no outer cleanup guarantee.

## Behavioral and permission contracts

The [client](client.rt) supplies a generated chain to a generic controller in a [separate crate](producer.rt). The compiler chooses the capture layout. No frame fields or per-call impls appear in either crate. A second chain uses the ordinary closure spelling to prove the exact return values and state changes. The compiler checks cancellation and normal completion independently. The permit example moves a single charged ticket into the two branches.

The shorthand uses the default closure contract. [Rattle's macro rules](../../../docs/MACROS.md) prohibit imported macros from adding clauses or accepting them as arguments. To export stronger facts, use `effects::frames::suspend(move |event: Option<R>| ...)` with explicit closure clauses. Some carries a reply, None selects cleanup. Moving an exclusive capture into a local in the body makes this a consuming closure. The wrapper projects the callback's permission and postcondition at exactly that event.

The forwarding traits require an unconditional callback. The unit-returning Cancel adapter can discard only a Copy answer. For an owned answer or a callback with a precondition, use the consuming `resume_into` or `cancel_into` methods directly. These check the selected precondition and return the answer. See `run` in the producer for a total, empty-allowance specification using a closure triple.

The suspension boundary is explicit. This lowering does not discover arbitrary callers, capture a machine stack, infer a cancellation policy or duplicate a continuation. Repeated requests can use the existing Advance protocol on the child. Each waiting parent is consumed once.

## Verify

From rattle/ with build/effects and matching core exports, run

~~~sh
bash tests/native_effects/generated_frames/variants.sh
~~~

The driver checks the three crates with sliced theorem and typing steps, then checks failure reasons for changes to ownership, cancellation, preconditions and postconditions. The conditional callback denial is a proof-generation limitation for the Unconditional bound. No native or whole-compiler verdict is claimed here.
