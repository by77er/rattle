# Request counts across crates and in native code

The [example app](../../../tests/native_effects/app/src/main.rt) passes a byte through two implementations of [`Tap::observe`](../../../tests/native_effects/requests/src/lib.rt). The [production handler](../../../tests/native_effects/adapters/src/lib.rt) returns the byte unchanged. The debug handler also tries to write it to standard error.

I added a second call to the production handler in a temporary copy of the app.

```rattle
let b = adapters::production(adapters::production(b'R'));
if adapters::debug(b) == b { 0 } else { 1 }
```

## Results

| Version | Checked upper bound on `observe` | Calls in x86-64 `app::main` | Standard error | Exit status |
| --- | ---: | --- | --- | ---: |
| Original | 2 | One call to `_write` | `R` | 0 |
| Extra production call | 3 | One call to `_write` | `R` | 0 |

Both versions passed their native verdicts. The executables were byte-for-byte identical. The binary alone cannot distinguish these two request counts.

The bounds apply to logical requests made by the initial thread through the checked helpers. The last three columns describe a Linux build and one run of each executable.

To reproduce the comparison, build the [request tool](README.md) first. Then run these commands from `rattle/` with the [experimental compiler](../../../tests/native_effects/README.md) installed.

```sh
bazel build --//bazel:rattle=//:native_effects //tests/native_effects/app
bash compiler/cli/requests/tests/boundaries.sh
```

The [script](tests/boundaries.sh) builds the variant in a temporary package, extracts MIR for both versions, checks the generated certificates, runs the binaries and disassembles `app::main` with GNU objdump. It also compares the complete files. Symbol names and binary layout may vary across builds.

## What the executable proves

The [entry-point proof](../../../tests/native_effects/app/proofs/Guarantee.antt) checks the permission `call_on "write" 2`. It leaves the trace predicate at `AnyIo`. The permission allows repeated writes to that descriptor. It promises neither a successful write nor a particular byte count.

The [native verdict](../../../logic/guarantees/src/Verified.antt) relates the executable to a linked program. The [program claim](../../../logic/guarantees/src/Guarantee.antt) can inspect system call requests and replies. It has no event for `Tap::observe`. The optimizer can eliminate the silent handler's call while preserving the byte and all observable behavior. Counting native call instructions would therefore answer a different question.

For a requirement such as “at most one attempt to write to standard error,” use `Claim.always` to bound matching `requested` events on every trace prefix. Counting [completed exchanges](../../../logic/guarantees/src/Calls.antt) would miss an outstanding call. A proof derived from handler contracts would need to bound attempts per handler invocation and account for other paths that can write, including retries.

## Checking the linked program

Checking the app in isolation failed because `Rattle.app.crate.src` has no definition of `requests::inspect`. The public MIR module of a dependency exposes type and implementation declarations. The helper body is private to its crate’s proof.

The [verdict step](../../proving/prover/src/verdict.rt) already has all the checked crates. It quotes the MIR that it hands to the backend and compares it with the proved code. The new check uses that quotation directly. It needs no change to a library's public interface.

1. [The generator](certify.py) joins the app and dependency projections to propose a helper list, costs and a mapping from a trait slot to implementation IDs. It uses the numeric IDs in the proof.
2. [The proof](Verdict.antt.in) looks up each body using the same [ordered lookup](../../../logic/guarantees/src/Crates.antt) as the linker. A missing body leaves an impossible obligation. AnTT checks the proposed cost against each actual body. A direct call to an ID outside the plan fails the check.
3. AnTT checks every linked implementation table against the proposed prices. It then checks the bound for the program and entry ID obtained from the ordinary verdict. This includes the statics supplied by the loader.

For the original program the bound is two. An additional production call in `main` fails at two and passes at three. The test also changes the imported production helper without changing `main`, changes the selected trait slot and substitutes the cheaper helper for the program entry. AnTT rejects each change.

## What a Linux trace establishes

The backend's [`shows_mir_by_the_table`](../../backend/refinement/linux/specs/Lemmas/Claim.antt) gives evidence that an observed Linux trace can be explained by an execution of the linked MIR under its platform and compilation assumptions. The [`IsSeenOf`](../../../logic/linux/descriptors/src/Proofs/Seen.antt) witness includes the machine steps, initial state and the relation between the trace and the observed calls.

The generated `observe_native` theorem takes that evidence and proves the existence of an explanation of the same trace with at most two logical requests. It keeps the witness and its bound together. It does not recover a unique execution or add instructions to the executable. A physical count would require separate observations of dispatch.

The ordinary compiler and backend assumptions still apply. AnTT checks the statement in the supplied module. The mapping from the policy's spelling to the numeric trait and slot, the choice of policy and the translation of source into MIR still need review. The certificate does not verify the modified compiler.

## Counted loops

The [loop rule](Tree.antt.in) takes a function `left` that maps the current state to a remaining request budget. A request costs its weight before the handler returns. Each return to the loop head must satisfy

```text
spent so far + left(next state) ≤ original budget
```

The proof checks finite prefixes, including requests that never receive a reply. It allows an infinite loop that spends no budget. Termination needs a separate argument.

[`Counted.antt.in`](tests/Counted.antt.in) proves a retry tree with an arbitrary initial limit. A successful reply exits. Failure consumes one attempt and decrements the remaining limit. Keeping the same limit on failure breaks the proof. `counted_statement` applies the rule to a MIR loop with a user-supplied preservation proof on locals. The tree checker infers a pair of reserves indexed by one Boolean local. It takes the maximum across branches, adds charges along a path and follows assignments to the flag. A path may spend credit before returning to the loop head if the new flag value requires less credit. The preservation proof checks both states, regardless of the number of iterations. Numeric invariants such as `spent + left ≤ limit` are inferred separately in the scalar model.

## Multiple threads

The default theorem counts the initial thread through helpers and stops at handler dispatch. The [all-thread proof](Threads.antt.in) counts actual call transitions at every depth on every thread. Its price table assigns one to implementations of the selected operation and zero to other functions. Charging helper summaries as well as the calls inside them would double count requests.

Each thread carries a proof that it can continue with its assigned budget. The sum of those budgets cannot exceed the remaining allowance. A successful spawn divides the parent's budget. A failed spawn leaves the allowance with the parent. The scheduler may run any awake thread. The step proof preserves the other threads' reservations.

The [two-thread test](tests/Concurrent.antt.in) starts at a spawn with two credits. The parent and worker each make one call. AnTT checks both orders and proves the bound for every finite schedule from that state. Reducing the shared allowance to one fails because the split would require `1 + 1 ≤ 1`. This test uses a small machine state with a simulated callee.

The generated `observe_concurrent` theorem transfers a global bound to the Linux trace witness once the caller proves the thread invariant and initial budget. The [split test](tests/threads.sh) uses a small system crate because ordinary application crates cannot declare the spawn intrinsic. The [launcher](tests/launch.rt), worker, parent and observer all come from source. AnTT checks the types of all four MIR bodies. The source safety checks select the last three functions. The raw launcher needs a separate safety proof. Increasing the worker cost from two to three fails at a shared limit of three and succeeds at four. The [scheduler tests](tests/Concurrent.antt.in) cover nested spawns and a case where the failure path costs more than success. The estimator explores both outcomes at each spawn, so the work can grow exponentially with nesting depth.

## Native proof search

[The program index](Index.antt.in) lets AnTT look up the definitions used by the proof without repeatedly expanding the standard library. AnTT checks each selected entry against the linked program and proves that the indexed program equals the original. The bound therefore applies to the program used by the native verdict.

[The shared receiver example](tests/shared.rt) calls an imported generic helper twice through one reference. A bound of two passes and a bound of one fails at `1 ≤ 0`. In a variant using `adapters::production(adapters::production(0))`, each call acquires its own receiver. Two still passes, but at one the prover reaches its case split limit. That result leaves the proof unresolved. It does not establish a violation.
