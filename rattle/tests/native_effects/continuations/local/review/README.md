# One charge for an accepted or refused quote

From `rattle/`, with the effects compiler and core built, run

```sh
python3 -B tests/native_effects/continuations/local/review/exercise.py --kernels
```

Set `ANTT_CORE` if the independent checker is outside
`build/cargo/release`. The test lowers [review.rt](review.rt) with
`LocalProgram`. It imports the existing `Continuations` and `LocalTransfer`
modules into the application specs, changing only their import namespace.

`Review.quote` charges a caller-owned byte counter. The helper requires
space for one more request. On success the accepted payment becomes the
reply. On refusal the accepted payment stays unchanged. Both exits must
return the counter incremented exactly once, even for an identity reply.

The [return proofs](proofs/Lib.antt) check that the callback postcondition
applies to the original amount. They pass the compiler's final counter
equation into [Bridge.measured](specs/Bridge.antt). For every finite
handler chain producing the observed decision, the model's final counter
equals this actual output counter. The model charges one publication and
retains the callback state computed during lookup. A refusal is checked
at every depth because the helper propagates an abstract error.

The model assumes a returning callback at each visited delimiter and a
final installed handler. This proof covers the generated helper's two
exits. It leaves open whether an arbitrary callback implements the source
chain, whether every source site maps to the intended tag and whether
the linked machine execution preserves that mapping.

The executable accepts 41 at count 254 and refuses 42 at 255. Four changes
to generated source must fail the application theorem. They remove a
charge, add a second charge, replace the payload with zero or store the
input instead of the reply. The kernels recheck the helper and caller
theorems, both return proofs, the bridge and the generic dispatch theorem.
The native verdict runs separately. The full linked executable is outside
this focused kernel check.

See the [focused run](evidence.txt) for tool and statement hashes.
