# Whole-value and integer permission inference

## Results

On [rattle-service 789d9fb](https://github.com/by77er/rattle-service/tree/789d9fb93e6ef798697026e61920ef11f444fd8e) and [rattle-async 9760a3c](https://github.com/by77er/rattle-async/tree/9760a3cc0c571c3e7591f9cf216fabe855634e33), all three producers pass with both compilers. Only the external clients distinguish the lost guarantees. The baseline is [63de7c0](https://github.com/by77er/rattle/tree/63de7c00457f969ea47a2328c5a73d38f09e2e6f).

| Application call under an empty allowance | Previous compiler | Changed compiler |
|---|---|---|
| Holding::new | new-allowed failed | Passed |
| Then::new | new-allowed failed | Passed |
| detached | detached-allowed failed | Passed |
| Budget::full | Passed in isolation | Passed |
| deadline | deadline-allowed failed | Passed |
| next_tick | next_tick-allowed failed | Passed |

The previous compiler failed the other two core caller obligations together. We compiled the initial Budget client independently using only its function and import against those same core exports. It passed theorem and typing. Each failed allowance concerns the contract available to the caller. It does not show the function performing a forbidden operation.

On the pinned comparison the previous compiler reproduced the five failed caller obligations. The changed compiler passed all nine package checks across current, explicit and infer, plus all nine separate consumer checks. The fully explicit control writes eight limits. The prior [working comparison](README.md) kept seven. The new inferred run keeps two, on Holding::cancel and Budget::ask. The test-only caller annotations are excluded throughout. The actual library heads gain five usable guarantees without adding any annotations to the implementations.

[Run summary](integration-results.txt) includes the compiler hashes, original failure goals, and accepted checks. The changed types crate passed its Bazel theorem and typing test using the pinned bootstrap compiler. The local [reservation example](../../../rattle/tests/native_effects/reservations/src/lib.rt) passed sliced theorem and typing with the new compiler. This run covered 43 direct variant checks and six callback checks. The full native dependency suite, whole-compiler verdict and bootstrap comparison are outside these results.

## Reproduce with independent clients

Use a checkout of the fork with its bootstrap compiler installed at rattle/build/rattle. Use local Git clones of rattle-service and rattle-async that contain the blobs in this folder. Set SERVICE and ASYNC to their absolute paths. From the fork's rattle/ directory run the following.

~~~sh
bazel build --jobs=4 --output_groups=default //compiler/cli/rattle:rattle.effects_dev
install -m755 bazel-bin/compiler/cli/rattle/rattle.effects_dev build/effects
bazel build --jobs=3 --//bazel:rattle=//:native_effects //tests/native_effects/bench:inputs
JOBS=2 bash ../docs/effect-design/evidence/compare.sh "$SERVICE" "$ASYNC"
export RATTLE=build/effects
export RATTLE_LOGIC_ARGS=compiler/cli/requests/tests/logic.args
bash tests/native_effects/variants.sh
bash tests/native_effects/callbacks/variants.sh
~~~

The bench target prepares the interfaces, exported contracts and checked logic used for iteration. It does not check all dependency theorems. Use the ordinary build targets in the [native examples](../../../rattle/tests/native_effects/README.md) for that. Run the compiler crate proof independently with the bootstrap compiler using `bazel test //compiler/types:types_test`. Different compiler revisions need different artifact directories or a fresh build of the inputs.

The runner checks two jobs concurrently by default. Use JOBS=1 for smaller machines. Each job writes fresh scratch outputs. The runner prints a log directory containing the temporary source trees and a log per variant and package. Each log starts with the path to the proof outputs. A failed producer stops its external client. Require all packages in a variant to pass because runtime imports core contracts and core has its own separate proof.

## What the benchmark measures

* **Current** uses the checkout HEADs without changes to the functions or proofs. The script exposes Holding and Then via two test-only reexports to permit external calls. Two of the core sources and the timer code have stronger postconditions than the study snapshot. The client functions in this folder request six empty limits.
* **Explicit** uses the pinned [study changes](explicit.diff), including specification and proof refactoring and eight written limits.
* **Infer** removes exactly the [six empty clauses](infer.diff) from Explicit. The pinned controls still contain six internal consumers with their own written requirements. All three variants also check the same independent clients. No library clone is edited.

Each producer exports a fresh interface and contracts. Its theorem takes those exact contracts as the final contracts input. The separate consumer imports the same files and calls the actual API. Both stages must pass sliced theorem and typing checks. This is modular evidence for the selected interfaces. It is not a linked application verdict, a benchmark of incremental speed or a proof of compiler correctness.

## What changed

The old inference path retains precedence. Only after it declines a helper with a postcondition and plain named inputs does the compiler try whole-value construction or integer calculations. No input projection, discarded temporary or arbitrary named conversion qualifies for the new constructor rule. The integer rule follows simple bindings and both conditional arms. Arithmetic safety and behavioral clauses remain ordinary proof obligations.

This is a source-level candidate generator. It does not solve arbitrary moves from typed MIR. Names such as Some, None and integer limits can be shadowed. Resolution and the body proof still govern whether the proposed limit holds. A shadowed function with a broader allowance can therefore produce a proof error. Use an explicit contract for intentionally broader behavior. Retain explicit limits at stable public boundaries.
