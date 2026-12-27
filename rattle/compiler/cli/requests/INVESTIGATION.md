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

## Loops and threads

The [machine proof](Tree.antt.in) handles a loop when the body can be checked at cost zero for every initial local state. Each return to the loop head consumes one step of the finite prefix. The proof requires no termination assumption. The [tests](certificates.sh) check a loop with no calls and reject a version that polls once per iteration. A positive per-iteration cost still needs a bound on the number of iterations. The separate scalar retry proof handles a restricted counter pattern.

The [machine proof](Tree.antt.in) advances the count only when thread zero takes a step. Other threads preserve the invariant for thread zero. A whole-program bound would need to account for every live thread. One design is to split a parent's remaining budget when it spawns a child and prove that the sum of spent and reserved requests never exceeds the initial bound. A test with one request per thread should reject a global limit of one under either scheduling order.
