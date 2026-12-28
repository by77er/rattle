# R3 · Permissions at callback boundaries

The unit of inference is one function. A caller can constrain the operations allowed by a callback at a particular input without knowing the implementation. Rattle already gives that input a logical value. Shared borrows expose it through `now`. The new candidates use that value and the trait witness already in the signature. No new effect syntax, axioms, runtime representation or ownership rules are required.

## Caller results

The baseline is R2 commit `378c02e49`. The service and async snapshots are [789d9fb](https://github.com/by77er/rattle-service/tree/789d9fb93e6ef798697026e61920ef11f444fd8e) and [9760a3c](https://github.com/by77er/rattle-async/tree/9760a3cc0c571c3e7591f9cf216fabe855634e33). In each case the written permission works on R2. The table names the failed R2 obligation when that one helper permission is omitted.

| Helper | What the caller needs | R2 without clause | R3 without clause |
|---|---|---|---|
| end | Consume one span with the supplied outcome | end-allowed | Pass |
| finish_two | Both spans see the returned outcome | finish_two-allowed | Pass |
| attempt | The mutable callback gets this socket | attempt-allowed | Pass |
| with_loan | The callback receives the value 7 | with_loan-allowed | Pass |
| scoped | Only the local clock is fresh | scoped-allowed | Pass |

The first three use the libraries. The last two are language probes. These are five independent checks of inferred limits with explicit behavioral contracts. See the [run summary](scoped-results.txt).

## What the caller gets

The callback in [attempt](clients/attempt.rt) must work for a fresh borrow on each invocation. Its precondition and state transition are still written.

~~~rust
pub fn attempt<S, R, F: FnMut(&S) -> R>(socket: &S, work: &mut F) -> R
    requires { F-FnMut.pre work.old socket }
    ensures { F-FnMut.post work.old socket result work.new }
{
    work(socket)
}
~~~

The generated limit is `λ this-call socket work. F-FnMut.call_mut-allows this-call work socket`. A [separate client](clients/runtime.rt) specializes the adapter to the library's TcpStream. A baseline workaround ties the callback to one named socket lifetime. That changes the public quantifier and cannot support the private loan below.

For [two spans](clients/service.rt), the compiler proposes a union. Each receiver is consumed once by the code. Both projections retain the same outcome through `(record { now = outcome })`. The postcondition requires both completion facts and the original outcome. Giving each projection its own existential witness via `at_some` left two proof goals open in the explicit control. The prover can supply one outer witness, but did not supply both under a union. This is a proof automation limit.

## Which reference can escape?

The [producer](../../../rattle/tests/native_effects/scopes/src/lib.rt) has a caller-selected lifetime `'a` and a callback bound `for<'b> Fn(&'b Clock, &'a Clock) -> &'a Clock`. Its private clock has tick 7. The candidate names the value at the loan, never a reference that the caller could retain. The [relay](../../../rattle/tests/native_effects/scopes/relay.rt) requires the exact permission and also checks a handwritten existential alternative guarded by tick 7. The [clients](../../../rattle/tests/native_effects/scopes/app.rt) include a callback that can write for every other tick. Proving an empty allowance at 7 distinguishes precise inference from permitting a write at an arbitrary clock. Ownership separately rejects returning the private reference.

The [candidate generator](../../../rattle/compiler/types/src/effects.rt) handles a unique callback witness, including higher-ranked bounds. For a generic owned method receiver it requires a by-value self parameter. Direct arguments may be parameters or shared borrows of parameters. The additional local case requires an existing postcondition, simple parameters, one fresh binding initialized with an unsigned integer literal or a struct with one unsigned integer field, and one final callback invocation borrowing that binding. The input tuple in the selected bound determines the expected type. Testing syntax alone caused a regression because Rattle can read `7f32` as integer digits with a suffix. The tests include this case and an unsuffixed literal inferred as signed. Both must remain valid with the default limit. Representation differences, conversions and cleanup still require the ordinary proof. Unsupported syntax retains the existing default. A failed proof cannot silently widen the limit.

## Benchmark design

Use [the setup commands](integration.md#reproduce-with-independent-clients) through the bench inputs build. Set SERVICE and ASYNC to the absolute paths of the two checkouts, then run from the Rattle subdirectory.

~~~sh
export RATTLE=build/effects RATTLE_LOGIC_ARGS=compiler/cli/requests/tests/logic.args
JOBS=2 bash ../docs/effect-design/evidence/compare.sh "$SERVICE" "$ASYNC"
bash ../docs/effect-design/evidence/embedded.sh "$SERVICE" "$ASYNC" --explicit
bash ../docs/effect-design/evidence/embedded.sh "$SERVICE" "$ASYNC"
bash tests/native_effects/scopes/variants.sh --explicit
bash tests/native_effects/scopes/variants.sh
bash tests/native_effects/callbacks/variants.sh
bash tests/native_effects/variants.sh
~~~

The comparison retains all six R2 obligations. It adds service wrappers in the client crate and builds the generic async adapter separately, with core alone. The extra [extraction test](embedded.sh) uses temporary Git archives. It replaces the call in Logging's Ending::step and the individual attempt in poll_with with helper calls. It exports the helpers for the test. Both versions preserve the library's surrounding code. The two omitted clauses are on newly extracted helpers. They do not reduce the annotation count of either unmodified checkout.

## What would invalidate these results?

The library test removes the second span permission and substitutes another socket. The scope test attempts to return the private borrow, violates the explicit tick guard, and changes the descriptor. Each negative must fail for the expected reason. The [callback tests](../../../rattle/tests/native_effects/callbacks/variants.sh) also check that a second mutable invocation needs a renewed precondition. [Captured work](../../../rattle/tests/native_effects/callbacks/captures.rt) includes a write through a captured descriptor and a read-only callback whose captured guard writes when dropped. Omitting the respective permissions must fail at the invocation and at the generated cleanup.

These are sliced theorem and typing checks. The compiler types crate is checked separately with the bootstrap compiler. The experiment runs no network traffic and establishes neither a whole-compiler verdict nor a runtime performance result.

## Decision

Keep projection as the first choice when an interface can name the callback and its arguments. A handwritten guarded existential remains useful for a public API that deliberately hides a representation. Revisit general rows when a real consumer needs to pass an unknown set of operations through an abstraction and projections lose a required guarantee. These tests do not infer an entire poll loop, quantify over callback multiplicity or account for logical requests. In particular, overlapping write permissions may collapse in a union even when a callback executes twice.
