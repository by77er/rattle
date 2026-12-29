# What changes when a payment can be interrupted?

A store reserves 42 cents, obtains approval and asks a provider to collect the
money. The provider can refuse. What happens if the order is canceled while an
attempt is outstanding? We need to release the reservation, keep the attempt on
record and flag the order for review. Retrying without a definite refusal could
charge the customer twice.

**Effects let the caller decide when to stop without passing that decision
through checkout.** That separation cost 34 extra lines over an explicit stop
signal and 14 over an ordinary future. All three kept the same downstream
contract and the same five reconciler statements through every change.
We found no proof-maintenance advantage in this example.

## Where the decision lives

In [ordinary Rattle](ordinary/cancel.rt), checkout takes a gateway and a
cancellation index. Each attempt checks the index before collecting payment.

```rust
let request = begin(&mut hold, token);
if request.attempt == cancel_at { return; }
if gateway.capture(request, fail_until) {
    commit(hold);
    return;
}
```

In the [effects version](effects/cancel.rt), checkout knows when an attempt
starts. It knows neither the selected provider nor the cancellation policy.

```rust
let request = begin(&mut hold, token);
perform Settlement.pending(request.attempt);
if perform Gateway.capture(request, fail_until) {
    commit(hold);
    return;
}
```

An [outer handler](effects/interrupt.rt) installs the provider. Inside it,
the caller handles each pending attempt with one rule.

```rust
Settlement.pending(attempt) => if attempt == cancel_at { None } else { Some(()) },
```

Returning `Some(())` continues checkout. Returning `None` drops the suspended
work. The caller must describe both outcomes at the handler boundary. That
repeats facts about the journal already stated on checkout.

An [ordinary future](async_control/checkout.rt) gives us a closer comparison
for dropping unfinished work. It awaits `pending` only at the selected attempt. When [both versions waited on every attempt](../continuations/README.md),
the median paired channel/future time ratio was 1.63 for cancellation and
1.61 with refunds.
The [driver](async_control/run.rt) polls once and drops the future. Both
suspendable versions allow cancellation before the first poll in their
contracts. The synchronous version can promise more, including the exact
attempt index when review is required.

## Which proofs change?

1. **One provider.** Both versions use the same [reservation](domain/base.rt).
   Starting an attempt consumes an approval. A definite refusal permits another
   attempt. Committing consumes the reservation, and its destructor releases the
   hold even on early exit.
2. **Second provider.** The new provider always refuses the first attempt.
   Both versions add an implementation and a selection branch. Neither edits
   checkout or an existing contract.
3. **Retries.** Both change the attempt limit on checkout and its caller from
   one to three. The [downstream reconciler](consumer.rt) already allowed
   three. It still requires an empty hold, payment within the order amount,
   authorization for any payment and zero payment for orders under review.
4. **Cancellation.** Both checkout and its caller need new guarantees about
   review. The effects handler and future driver add an intermediate function.
   The effects version also specifies the state at the handler boundary.
5. **Refunds.** Both add the same [refund code](domain/refunds.rt). It consumes
   the journal and processes two requests against one balance. For a payment of
   42, a refund of 14 leaves 28. A following request for 32 is refused in full.
   If the first request is too large, the second can still succeed.

**What if a caller actually depends on a single attempt?** We
[strengthened the reconciler](caller.py) to require at most one. Both
implementations proved it with two providers. Both rejected it when
retries became possible. A caller relying on that promise must change
its reasoning or use a different retry policy. The original proof
survived because its contract allowed the change in advance.

These are local guarantees for one journal. The providers are deterministic
stand-ins. Cancellation happens after recording the attempt and before calling
capture. The example cannot establish what a remote provider did, prevent
another process from issuing a duplicate payment or recover from a crash.

## Measurements

Each row compares a stage to its predecessor. Both ordinary cancellation
options start from the same stage 3. Times are medians in seconds through the
application proof and through the native verdict, measured from the same start.

| Stage | Version | Lines | Edits | Clauses | Proof answers | Proof s | Verdict s | ns/case | Bytes |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | Explicit | 145 | +145/−0 | +55/−0 | 51 (+51/−0) | 8.54 | 16.81 | 22.81 | 83,192 |
| 1 | Effects | 145 | +145/−0 | +55/−0 | 51 (+51/−0) | 7.78 | 16.50 | 24.13 | 83,192 |
| 2 | Explicit | 157 | +12/−0 | +0/−0 | 54 (+3/−0) | 10.62 | 20.88 | 39.28 | 83,192 |
| 2 | Effects | 157 | +12/−0 | +0/−0 | 54 (+3/−0) | 9.68 | 21.55 | 32.11 | 83,192 |
| 3 | Explicit | 169 | +14/−2 | +2/−2 | 68 (+14/−0) | 10.38 | 19.61 | 22.24 | 83,264 |
| 3 | Effects | 169 | +14/−2 | +2/−2 | 68 (+14/−0) | 12.06 | 22.96 | 34.00 | 83,264 |
| 4 | Explicit | 172 | +8/−5 | +2/−2 | 77 (+9/−0) | 10.05 | 18.74 | 19.13 | 83,264 |
| 4 | Effects | 206 | +41/−4 | +16/−2 | 73 (+17/−12) | 26.94 | 38.80 | 42.19 | 102,208 |
| 4 | Future | 192 | +28/−5 | +10/−2 | 68 (+12/−12) | 10.21 | 18.48 | 28.32 | 83,984 |
| 5 | Explicit | 202 | +30/−0 | +12/−0 | 94 (+17/−0) | 10.03 | 18.36 | 22.08 | 83,264 |
| 5 | Effects | 236 | +30/−0 | +12/−0 | 90 (+17/−0) | 25.68 | 34.53 | 61.73 | 102,208 |
| 5 | Future | 222 | +30/−0 | +12/−0 | 85 (+17/−0) | 11.96 | 20.69 | 32.96 | 84,016 |

### Why does cancellation take longer to verify?

The median cancellation build took 38.80 seconds with effects and 18.48
seconds with a future. In those two runs the costs broke down as follows.

| Phase | Future | Effects |
|---|---:|---:|
| Setup through checking the resumable support crate | — | 14.18 s |
| Application theorem and typing, including setup for the future | 10.21 s | 12.75 s |
| Remaining work through the native verdict | 8.27 s | 11.86 s |

The effects driver checks the support crate in each fresh directory. That
first phase accounts for about 70% of the gap. It includes frontend setup,
so subtracting it cannot predict a cached build. The effects handler also
runs at every attempt, while the ordinary future only suspends on the
selected attempt.

### What if both clients start with checked dependencies?

We built and verified the support library once in a separate warmup.
Each timed build then checked a fresh application. The effects path restored
the library from memory, regenerated its MIR projection, ran the frame
audit and linked the support theorem into the native verdict. No application
proofs were cached. We required each executable to match its fresh build
byte for byte and ran the same probes.

With prebuilt support, median cancellation verification took 20.03 seconds
with effects and 17.98 with a future. That leaves a 2.05 second gap in
this run. The fresh-build gap was 20.32 seconds. These separate runs
also differ in driver startup and system load.

| Stage | Explicit | Future | Effects |
|---|---:|---:|---:|
| 4 | 18.64 (17.51–18.87) | 17.98 (16.90–18.86) | 20.03 (19.94–23.09) |
| 5 | 19.17 (16.79–24.32) | 19.34 (18.67–20.02) | 19.74 (19.29–20.51) |

Times include the full driver call, in seconds, with median and range
for three runs in rotating order. The [prebuilt run](results/prebuilt-d5dc85d4b.json)
used `d5dc85d4b`. The ordinary command-line driver continues to rebuild the
support crate.

### Did any existing generated answers change?

A [separate recheck](proof_changes.py) matched each opaque executable and
asked the new AnTT kernel to check its linked program. For names present
before and after each change, we compared the kernel’s statement
hashes. The last column counts changes among the five generated answers for the reconciler.

| Stage | Version | Shared names | Changed | Reconciler changed |
|---|---|---:|---:|---:|
| 2 | Explicit | 51 | 23 | 0 |
| 2 | Effects | 51 | 23 | 0 |
| 3 | Explicit | 54 | 9 | 0 |
| 3 | Effects | 54 | 9 | 0 |
| 4 | Explicit | 68 | 23 | 0 |
| 4 | Effects | 56 | 19 | 0 |
| 4 | Future | 56 | 22 | 0 |
| 5 | Explicit | 77 | 9 | 0 |
| 5 | Effects | 73 | 14 | 0 |
| 5 | Future | 68 | 10 | 0 |

All five reconciler statements stayed the same through every change
in each version. Introducing cancellation changed 19 existing statements
with effects and 23 with an explicit stop. Adding refunds reversed that
ordering, with 14 and 9 respectively. The sets of shared names differ,
so these counts alone cannot tell us which change was easier to prove.
The first future row compares against the explicit version at stage 3.

The [answer hashes](results/answers-de0e0490d.json) describe individual
statements, excluding proof bodies. A matching hash doesn't establish
that all dependencies are unchanged or that an incremental build could skip checking the answer.

### How much does the executable cost?

The first two stages produced byte-identical binaries for each pair, yet
the short second-stage runs differed by 7.17 ns per case. To reduce startup
noise we repeated the experiment with 9,437,184 cases per process.
The table shows median nanoseconds per case and the observed range over
20 runs. The ratio divides effects time by explicit time.

| Stage | Explicit | Effects | Future | Ratio |
|---|---:|---:|---:|---:|
| 1 | 17.19 (14.85–27.31) | 17.03 (15.31–24.65) | — | 0.99× |
| 2 | 12.50 (12.05–22.32) | 12.50 (11.89–22.85) | — | 1.00× |
| 3 | 18.93 (17.29–27.24) | 19.86 (17.18–34.82) | — | 1.05× |
| 4 | 18.81 (18.04–28.89) | 47.76 (46.11–58.04) | 20.57 (19.36–29.83) | 2.54× |
| 5 | 20.94 (19.46–28.93) | 52.01 (49.56–79.54) | 27.71 (25.48–35.79) | 2.48× |

At cancellation the effects executable took 2.32 times as long as the
ordinary future. This includes the cost of offering a decision on every
attempt. After adding refunds the ratio was 1.88. The benchmark does
not isolate the cost of one suspension.

### How to read the counts

- **Edits and clauses** count additions and removals in the application,
  excluding the common caller and test harness. We strip indentation, blank
  lines and whole-line comments before comparing lines. Clause counts use
  lines starting with `requires`, `ensures`, `canceled`, `effects` or `ghost`.
- **Proof answers** count exported names in the application's generated proof
  answer files, including the harness. Parentheses show names gained and lost.
  All five reconciler names persisted. Matching names say nothing about proof
  term identity or difficulty. Every build reproved the client. Neither version
  needed handwritten AnTT proofs.
- **Build times** cover three fresh builds per row with prebuilt tools and core.
  Suspended effects also build the resumable support crate. These times include
  lowering and checking. They cannot tell us how long a programmer spent writing
  or debugging a proof.
- **Runtime** divides the median of 20 process times by 73,728 cases per process
  (nine fixtures repeated 8,192 times). This includes startup and result checks.
  Runs used one CPU after warmup and reversed order between samples. We hid the
  five settlement inputs with `black_box`. This measures a small in-memory
  workload, with no network or scheduler latency.

## Reproduce the comparison

The [fixed-input run](results/fixed-6482b5781.json) used revision `6482b5781`.
The [opaque-input run](results/opaque-de0e0490d.json) used `de0e0490d` and
added the ordinary future. The [larger batches](results/batch-56ced5b23.json)
used `56ced5b23` and one fresh build per variant. All three records include the tool hashes, input cases,
build milestones, executable hashes and raw timings.

From `rattle/`, check the recorded source hashes, edit counts, proof answer
counts, medians and table with Python alone.

```sh
python3 -B tests/native_effects/settlement/report.py
```

To run the programs, use a clean checkout with the bootstrap compiler and
AnTT installed. Prepare the development compiler, request checker and core
inputs, then run the controls and timed builds. Choose fresh output paths.

```sh
bazel build --define=checked=off --output_groups=default \
    //compiler/cli/rattle:rattle.effects_dev //compiler/cli/requests
install -m755 bazel-bin/compiler/cli/rattle/rattle.effects_dev build/effects
bazel build --define=checked=off --//bazel:rattle=//:native_effects \
    //tests/native_effects/bench:inputs
export RATTLE=build/effects
dir=tests/native_effects/settlement
bash "$dir/domain/rejections.sh"
python3 -B "$dir/caller.py"
python3 -B "$dir/study.py" /tmp/fixed.json
python3 -B "$dir/study.py" --opaque /tmp/opaque.json
python3 -B "$dir/study.py" --opaque --repeats 1048576 --rounds 1 /tmp/batch.json
python3 -B "$dir/prebuilt.py" --reference /tmp/opaque.json /tmp/prebuilt.json
python3 -B "$dir/proof_changes.py" /tmp/opaque.json /tmp/answers.json
```

The [negative controls](domain/rejections.sh) require rejection of unauthorized
approval, a fourth attempt, reuse of a settled journal, excess refunds, a
destructor that keeps the hold and reuse of three moved values. The study checks
the client programs using this fork's development compiler. Compiler correctness
and general continuation preservation remain open.
