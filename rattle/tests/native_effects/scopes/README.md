# A private borrow through a generic callback

Run from the Rattle root with a matching effects compiler, standard library and checked logic.

```sh
export RATTLE=build/effects
export RATTLE_LOGIC_ARGS=compiler/cli/requests/tests/logic.args
bash tests/native_effects/scopes/variants.sh --explicit
bash tests/native_effects/scopes/variants.sh
```

The first command checks written allowances on the producer. The second asks inference to recover them. Both use the same downstream contracts. The script checks three crates in sequence, including sliced theorem and typing for each. The Bazel target alone covers just the producer.

* **scopes** lends a local scalar or clock to a callback. The callback accepts any lifetime for the local borrow and can return the external borrow. A separate comparison uses a guarded existential over private values with tick 7.
* **forwarding** imports the producer and requires the precise callback allowance at each argument. Only the private argument is reconstructed. The external argument remains the caller's value.
* **clients** tests silence, two distinct write descriptors, repeated use of one descriptor, and a callback permitted to write only for ticks other than 7. This last client must still prove an empty allowance.

The mutations try to return the local borrow, supply tick 8 under the written guard for 7 and substitute a callback writing to descriptor 2 at a site permitting only descriptor 1. Each must fail at its own check.

This is direct style. The clock is a one-field value and the callback result has the external lifetime. The value contract alone does not prove pointer identity. Repetition tests permission composition, with no claim about invocation counts, suspended control or arbitrary callback state.
