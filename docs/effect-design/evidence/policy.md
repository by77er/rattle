# R1 · A checked two-request policy for a native Rattle application

The application can issue a silent request whose only visible result is its input byte. It can also issue a tracing request that writes that byte. Adding a second silent request preserves the executable in this experiment. The operation budget still changes. The result matters for any client that uses the count as part of its specification.

## Three deliverables

1. **Fixed request policy.** [tap.py](../../../rattle/compiler/cli/requests/tap.py) owns the proof inputs. It publishes one directory containing an application, proof source, audit log and unsigned metadata. The [AnTT obligations](../../../rattle/compiler/cli/requests/Tap.antt.in) pin the executable entry, slot selector, two implementation prices and upper bound. The check covers finite machine prefixes, every supplied Linux observation witness and the derived existential native claim. One proof for a cap of three was rejected at the cap of two even with the Python candidate comparison bypassed.
2. **Assumption audit.** [The prover](../../../rattle/compiler/proving/prover/src/verdict.rt) preserves each project's allowed axiom list. [The CLI](../../../rattle/compiler/cli/rattle/src/proofs.rt) rejects any companion-only additions before writing the executable. Both lists currently come from a common configuration. The check prevents future divergence from silently changing the ordinary receipt. We found no evidence that earlier versions accepted unauthorized axioms. The project lists include unused grants. The fixed policy requires an unconditional verdict.
3. **Adversarial verdict suite.** [Fast controls](../../../rattle/compiler/cli/requests/tests/test_tap.py) exercise the publisher. [Native controls](../../../rattle/compiler/cli/requests/tests/boundaries.sh) exercise real linking and proofs against changed applications, helpers and evidence. See the [run record](policy-results.txt).

## What the policy means

The checked claim is an upper bound of two requests to requests::Tap::observe from app::main, under the initial-thread Tree meter. It opens requests::inspect, adapters::production and adapters::debug. It counts method entry, excluding calls inside handlers, other threads and the synthetic entry call. It assigns zero to indirect calls. The all-thread control is a separate program and theorem. No general count of physical writes, retries or remote settlements follows.

The [27-row plan](../../../rattle/compiler/cli/requests/tap.ir) is trusted reviewed input. The native test regenerates the complete candidate from three compiler-produced projections. Exact comparison is intentionally restrictive. The verifier checks prices and helper summaries against linked quotes. The proof does not derive the source-name mapping from first principles or establish that an arbitrary application has no other path to the same business operation. A general policy feature still needs checked selector resolution and a correspondence proof between the chosen event definition and its meter.

The build used the development compiler. These checks do not verify the whole modified compiler, reproduce a bootstrap or independently recheck the backend. The compiler's existing ownership, termination, panic and conditional IO rules still apply. No new language rules or logical axioms were added to implement this policy.

## Reproduce

Follow [the native build instructions](../../../rattle/compiler/cli/requests/README.md#enforce-the-reviewed-tap-policy). Then run the following from rattle/ with the service and async repositories at the revisions recorded in the results. Finish Bazel builds before launching direct compiler checks because Bazel can refresh the external source links.

~~~sh
bash compiler/cli/requests/tests/boundaries.sh
bazel build --jobs=4 --//bazel:rattle=//:native_effects //tests/native_effects/bench:inputs
JOBS=1 bash ../docs/effect-design/evidence/compare.sh "$SERVICE" "$ASYNC"
# Set LOGS to the comparison log directory printed above.
bash ../docs/effect-design/evidence/r5.sh "$LOGS"
~~~

The service and async checks exercise unchanged libraries, explicit permissions and inferred permissions through separate clients. They test compatibility with the rebuilt compiler. The Tap policy applies only to the native fixture.
