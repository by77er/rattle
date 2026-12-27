# Request counts across crates and in native code

The [example app](../../../tests/native_effects/app/src/main.rt) passes a byte through two implementations of [`Tap::observe`](../../../tests/native_effects/requests/src/lib.rt). The [production handler](../../../tests/native_effects/adapters/src/lib.rt) returns the byte unchanged. The debug handler also tries to write it to standard error.

I added a second call to the production handler in a temporary copy of the app.

```rattle
let b = adapters::production(adapters::production(b'R'));
if adapters::debug(b) == b { 0 } else { 1 }
```

## Results

| Version | Estimated upper bound on `observe` | Calls in x86-64 `app::main` | Standard error | Exit status |
| --- | ---: | --- | --- | ---: |
| Original | 2 | One call to `_write` | `R` | 0 |
| Extra production call | 3 | One call to `_write` | `R` | 0 |

Both versions passed their native verdicts. The executables were byte-for-byte identical. The binary alone cannot distinguish these two request counts.

The estimates come from a diagnostic join of three MIR projections. Neither estimate has a checked whole-program certificate. The last three columns describe a Linux build and one run of each executable.

To reproduce the comparison, build the [request tool](README.md) first. Then run these commands from `rattle/` with the [experimental compiler](../../../tests/native_effects/README.md) installed.

```sh
bazel build --//bazel:rattle=//:native_effects //tests/native_effects/app
bash compiler/cli/requests/tests/boundaries.sh
```

The [script](tests/boundaries.sh) builds the variant in a temporary package, extracts MIR for both versions, prints the generated helper references, runs the binaries and disassembles `app::main` with GNU objdump. It also compares the complete files. Symbol names and binary layout may vary across builds.

## What the executable proves

The [entry-point proof](../../../tests/native_effects/app/proofs/Guarantee.antt) checks the permission `call_on "write" 2`. It leaves the trace predicate at `AnyIo`. The permission allows repeated writes to that descriptor. It promises neither a successful write nor a particular byte count.

The [native verdict](../../../logic/guarantees/src/Verified.antt) relates the executable to a linked program. The [program claim](../../../logic/guarantees/src/Guarantee.antt) can inspect system call requests and replies. It has no event for `Tap::observe`. The optimizer can eliminate the silent handler's call while preserving the byte and all observable behavior. Counting native call instructions would therefore answer a different question.

For a requirement such as “at most one attempt to write to standard error,” use `Claim.always` to bound matching `requested` events on every trace prefix. Counting [completed exchanges](../../../logic/guarantees/src/Calls.antt) would miss an outstanding call. A proof derived from handler contracts would need to bound attempts per handler invocation and account for other paths that can write, including retries.

For a requirement about logical requests, keep the count on MIR. Relating each request to an event during native execution would require an additional proof across optimization. One option is an instrumented build that records dispatches and a proof that removing those records preserves the ordinary behavior. The current verdict provides no such correspondence.

## Where cross-crate certification stops

1. The [extractor](src/main.rt) emits local bodies. Starting at `app::main` leaves `adapters::production` unresolved. Starting at `adapters::production` leaves `requests::inspect` unresolved.
2. For these builds, the IDs agree across the three projections. Combining the bodies and removing duplicate operation and implementation records lets [`discover`](certify.py) compute one request each for `inspect`, `production` and `debug`. Each call site contributes separately.
3. The [proof generator](certify.py) imports `Rattle.app.crate.src` and emits `src.inspect`, `src.production` and `src.debug`. Those definitions belong to two other crates. The joined records alone cannot supply a valid proof.
4. Even with qualified names, [the machine theorem](Tree.antt.in) requires evidence that the linked function bodies and dispatch tables agree with the ones used for the count. The local fragment omits the imported bodies and other program data.

I ran the app theorem check with the original proof and then with the generated proof added. The original passed. AnTT rejected the generated proof at `src.inspect`. I tried two qualified imports. The app could not import `Rattle.requests.crate.src`. It could import `Rattle.requests.mir`, but that module had no accessible `inspect` body. The [library definitions](../../proving/goals/src/library.rt) explain why. Public MIR exposes type and implementation declarations. Function bodies belong to the defining crate’s proof.

The next implementation step is to export a checked helper theorem from each defining crate, keyed by crate and function ID. Instantiate those theorems during linking, when the [linker](../../proving/prover/src/link.rt) has the actual crate lists. Check lookups against the [ordered link](../../../logic/guarantees/src/Crates.antt). Its lookup returns the first matching ID, so a set of records cannot establish which definition was selected.

A regression test should check the original app at two, reject the variant at two and accept it at three. Replacing an imported body or changing a method slot should invalidate the old proof even when names stay the same.

## Loops and threads

The [diagnostic tests](test.sh) report incomplete analysis for the loop in `repeat` and recursion in `again`. The [certificate tests](certificates.sh) reject the retry loop in the general request proof. The separate scalar retry proof handles a restricted counter pattern. Extending the general proof requires a loop invariant relating the current MIR state to the remaining budget at every back edge, including paths that return early. A finite upper bound on requests still permits an infinite loop that makes no requests.

The [machine proof](Tree.antt.in) advances the count only when thread zero takes a step. Other threads preserve the invariant for thread zero. A whole-program bound would need to account for every live thread. One design is to split a parent's remaining budget when it spawns a child and prove that the sum of spent and reserved requests never exceeds the initial bound. A test with one request per thread should reject a global limit of one under either scheduling order.
