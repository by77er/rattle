# Checking the six client guarantees again

This page records the pre-change baseline. See the [compiler integration results](integration.md) for the subsequent implementation and independent consumers. The [R3 study](scoped.md) extends those tests to callback permissions. See [R4 forwarding](forwarding.md) for suspension and cancellation across callers. [R5 settlement](settlement.md) tests order-wide budgets, worker ownership and recovery.

[R1 native policy](policy.md) records the reviewed Tap claim, compiler assumption audit and adversarial verdict controls.

The historical experiment reported eight handwritten limits reduced to two, with six clients still able to require an empty machine allowance. We tested the same local snapshots against the available fork compiler. These tests concern modular proof obligations. They cannot measure program performance, and they are not a run of the aggregate compiler verdicts.

## Reproduction

Use local clones of [rattle-service](https://github.com/by77er/rattle-service) and [rattle-async](https://github.com/by77er/rattle-async) that contain the Git objects listed in the two manifests. The script reads the specified blobs even if a branch has advanced. It also accepts plain source directories with matching contents. Use Python 3, Git, GNU patch and Bash on Linux. Keep fixtures outside any working Git tree.

Use the Rattle subdirectory of the fork with a built effects compiler, matching standard-library interfaces, contracts and checked logic. The check script uses existing Bazel outputs and does not build missing prerequisites. The compiler in this run was build/effects with SHA-256 `47cb83afd3c59d0b3f2c9b02bbef3f535c5f13f096e49d6833020e3138b757aa`, identical to bazel-bin/rattle_effects. The local compiler checkout was cf1105324. The study branch base 22f14d214 only adds CI changes. This identifies the tool we used, without independently establishing its source provenance.

```bash
export RATTLE_ROOT=/absolute/path/to/rattle/rattle
export RATTLE=build/effects
python3 prepare.py /path/to/rattle-service /path/to/rattle-async /tmp/effect-study
for variant in explicit infer seven; do
  for package in service core runtime; do
    bash check.sh /tmp/effect-study "$variant" "$package" || echo "Review $variant/$package"
  done
done
```

Each run prints a fresh scratch directory. The check generates a sliced theorem and then checks typing. Runtime here names the async library package. It imports a freshly generated interface and contracts for the corresponding core variant. A failed theorem step never counts as successful typing. The checks use the same six client functions within the libraries, so they test caller obligations without testing export to an independent client crate.

The explicit patch first reproduces the common experimental changes, including local proof refactoring and the six probes. infer.diff removes only six empty clauses. seven.diff removes only the clause on Budget::full. The six probes themselves retain their own written limits throughout. Counts always exclude these test functions. All three prepared trees were compared byte for byte with the input trees used in the tests. The driver here consolidates the local scripts, using the repository logic.args file. The local call table path used in the original runs resolves to the same directory. The seven-clause service inputs are byte-identical to explicit service and use that result.

## Why an empty allowance can disappear

In [effects.rt](../../../rattle/compiler/types/src/effects.rt) the candidate generator conservatively refuses to infer an empty limit for a function with owned generic inputs. Returning a wrapper with all inputs moved into fields is different from returning one field and destroying the rest. A syntax check cannot certify that every exit moves every relevant value. The restriction introduced in a716ff653 affects Holding::new, Then::new and detached. Inspect moves and cleanup edges before proposing a tighter limit. Keep the independent body proof.

The restriction introduced in cf1105324 accepts only known scalar operands in the relevant binary expression check. The code in deadline and next_tick involves casts, locals and nested arithmetic outside that fragment. Treating every comparison as quiet could silently admit an overloaded operation into a candidate. Recover precision using the selected operation and its preconditions. This causal explanation comes from inspecting the filters. The comparison did not rebuild each intervening revision in isolation.

The generated DoesNoMore goals ask whether the callee's advertised allowance fits the caller's empty allowance. A countermodel that selects an abort operation demonstrates a failure of containment at that interface. It does not exhibit a particular execution aborting.

## Result on this binary

All three libraries passed sliced theorem and typing checks with the eight explicit limits and their six consumer probes. Restoring five of the six removed clauses also sufficed. The seven-clause run checked core and the importing runtime package. Service was identical to the eight-clause control. The seven-clause runtime harness hit a shell error after theorem generation during an edit to the driver. We checked the completed theorem separately with the matching inputs and the typing command succeeded. The final reproduction script contains both commands.

| Omitted on its own | Package | Consumer | Result |
|---|---|---|---|
| Budget::full | core | quiet_full | Theorem and typing passed |
| deadline | core | quiet_deadline | deadline-allowed failed |
| next_tick | core | quiet_tick | next_tick-allowed failed |
| detached | runtime | quiet_detached | detached-allowed failed |
| Holding::new | service | quiet_holding | new-allowed failed |
| Then::new | service | quiet_then | new-allowed failed |

In the original two-clause variant all three packages failed with probes, with the same five allowance failures in aggregate. No successful result is attributed to a function merely because its name did not appear in a failed run. To isolate the omissions, run the following after preparing the fixtures.

```bash
python3 isolate.py /tmp/effect-study
for n in 1 2 3 4 5 6; do
  case "$n" in
    1|2|3) package=core ;;
    4) package=runtime ;;
    5|6) package=service ;;
  esac
  bash check.sh "/tmp/effect-study/omit$n" explicit "$package" || echo "Review $n"
done
```

Each isolated fixture removes one line from the explicit variant while keeping the probe. The first is identical to seven. The runtime isolation uses explicit core. See [diagnostic extracts](results.txt). These tests establish one removable clause among the six tested individually. They neither exhaust the power set nor rule out a different implementation, proof or public specification. In particular, a successful library theorem by itself need not give its callers an empty allowance.

**Control without probes.** The explicit and two-limit libraries also passed theorem and typing checks in all three packages when the six quiet callers were absent. This is why a library-only check would miss the five broken client obligations. Those runs used the corresponding snapshots before adding probe functions. They are not further tests of a separately compiled consumer.
