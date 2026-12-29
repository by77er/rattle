# Experimental request diagnostics and proofs

The requests binary reuses the compiler front end through Session.check. It reads ordinary Rattle and writes a projection of resolved MIR, before optimization. It does not change contracts, generated code or AnTT. The policy checker is a Python 3 script. Neither component has a correctness proof.

## Try the clock example

From rattle/ run the following commands with the development compiler already installed at build/effects as in tests/native_effects/README.md. The two Bazel builds use different compilers, so run them in this order.

```bash
bazel build //compiler/cli/requests
bazel build --//bazel:rattle=//:native_effects //tests/native_effects/adapters:adapters.dev
bash compiler/cli/requests/test.sh
```

The tool accepts the mir step's arguments. The output is a diagnostic file, unsuitable as input to the compiler's MIR consumer. Each rule selects an operation by the declaring trait's full path. The bound applies to one invocation of the named root. An optional via filter selects a parameter or simple field access. Rules live separately from the functions so a library needs no new annotations. Generated paths may change when code is reorganized.

## Interpretation

* The checker counts requests along each explored path. It takes the maximum across branches and adds sequential requests. It follows local free functions and inherent methods relevant to the selected request. Trait calls are observed at dispatch and form the edge of this analysis. The checker does not inspect the handler's own calls or analyze unavailable external bodies. This is a scoped check, never a whole-program exclusion.
* A requires entry asks for an earlier branch observation at every counted call. For example, a field tested as false has value 0. A function name followed by #1 identifies the first call result tested along that path. A switch records a numeric MIR variant index. Check the type before interpreting 0 or 1. An observed value is historical. It does not establish that a mutable field retained its value or an acquired resource is still live.
* Receiver names describe where an argument came from. They cannot prove that two references do not alias. This prototype follows simple operand copies, single field projections, parameter passing and some discriminant reads. It is not a borrow or alias analysis. Unknown origins with a receiver filter, missing roots, recursion, opaque control flow such as loops and analysis limits can produce INCOMPLETE. Unknown branch inputs can cause extra paths. A missing required branch fact raises a flag.
* A PASS reports a path bound in the extracted model. A FLAG identifies a path to review, which may be infeasible. INCOMPLETE means the tool could not answer. Exit codes are 0, 1 and 2 respectively. An at-most-one bound allows zero. It does not establish completion, consumption or pairing.

## Generate checked request bounds

Run `bash compiler/cli/requests/certificates.sh` from rattle/ after the two builds above. The test uses tests/logic.args for this checkout's Bazel paths. Set RATTLE_LOGIC_ARGS to a file with one argument per line for other layouts.

The diagnostic and certificate generator share operation metadata. They answer different questions. For example, the diagnostic stops at a loop. The following proof rule bounds every direct call made by retry, even if the caller supplies an arbitrary limit.

```json
{"retry":{"root":"retry::retry","operation":"*","maximum":"limit"}}
```

Run the requests binary with the same mir arguments as your crate, then generate the proof module.

```bash
dir=compiler/cli/requests
python3 "$dir/certify.py" out.ir "$dir/tests/retry.json" > Budget.antt
```

Include the file with the other proof modules using `--antt Budget.antt=Budget.antt` and add `pub mod Budget` to proofs/Lib.antt. Run the crate's theorem and typing steps. The regression script shows the complete commands using temporary source copies. Generation alone proves nothing.

The emitted theorem references the compiler's own body, for example `src.retry.body`. A call spends its cost before any reply. Every possible reply must keep the remaining program within budget. The checker searches each loop for its own counter and estimates a cost `r` by adding calls along a path and taking the maximum across branches. For `i < bound` or `bound > i` it tries `spent ≤ r * i`, `spent ≤ cap` and `r * bound ≤ cap`. For `left > 0` or `0 < left` it tries `spent + r * left ≤ cap`. A positive minimum strengthens the relation between the counter and the request count to equality. AnTT checks entry, every charged prefix and every back edge. An unrelated comparison can cause a bad candidate to be rejected. The shared sound theorem proves by induction that these checks imply safety for every finite unfolding in the counting model. The checker has a syntax depth limit of 40. Exhausting it or reaching an unsupported instruction leaves an impossible obligation.

The counter_free.rt test drops the handler's ghost counter and postcondition. The ordinary source proof still needs a loop invariant and a decreasing measure. Adding a second attempt passes that source proof and fails the generated one. The suite also checks a smaller budget and an omitted call on one branch.

### What the theorem says

* A named operation counts the resolved trait and method slot plus listed concrete implementations. A star counts all direct calls. The default maximum is one. A minimum defaults to zero and applies only at normal return. Neither implies termination.
* By default each proof covers one invocation of one body. Helpers and handlers have opaque interiors. A named zero bound can miss a request inside a helper. An all-call zero bound also rules out harmless helper calls.
* The optional branch rules are narrow structural experiments. `when_set: [p, i]` requires an initial field load from local p, field i and checks the suffix with that result set to one. It forbids every direct call. `only_some` and `only_none` check zero cost on a projected body with a recognized tag-one or tag-zero arm replaced by skip. The former recognizes a stored direct-call result and the latter a method result. Check the tag convention, identity and control flow before interpreting these as domain rules. They do not prove ownership or resource lifetime.
* The proof uses a scalar semantics over MIR syntax. It models copies, constants, strict unsigned 64-bit addition on normal paths and unsigned comparison. Other values are unconstrained, stores have no scalar effect and switches consider all arms. The correspondence to Rattle's memory and execution semantics remains unproved. The mapping from names to numeric identities and the meaning of branch projections also require review. These certificates do not yet imply a machine-code guarantee.

## Reuse checked helper bounds

In tests/bounds.json the following rule permits two attempts through a chain of local helpers.

```json
{"twice":{"root":"retry::twice","operation":"retry::Attempt::attempt","maximum":2,"compose":true}}
```

The generator groups roots by operation. It visits callees first, adds costs along sequences and takes the maximum across alternatives. These are guesses. Each helper adds a binding to a plan with its numeric function ID, its actual body and a proposed upper bound. AnTT checks the body for every input state using only earlier bindings. The resulting proof of `Valid` is reused by all roots in the group. A root theorem contains both that evidence and the proof for the caller charged at the proposed rates. A helper can cost zero. Calling one twice spends its bound twice, even if a particular input would have made it cheaper.

The regression suite checks a harmless helper under a zero bound, a conditional call chain and two sequential uses of the same chain. It tries a stale certificate against a changed helper and a fresh certificate with a budget of one for two calls.

Composition currently accepts a named operation and a constant upper bound. It rejects recursion, opaque control flow, unavailable helper bodies and unsupported combinations such as a minimum or branch filter. Trait methods and recognized concrete implementations are endpoints. Other direct calls need a binding and indirect calls exceed the budget. Regenerate after changes to dispatch metadata. Name resolution, the ID-to-body mapping and terminal classification still depend on compiler metadata.

### Why can the caller use a helper's bound?

Each composed rule produces two theorems. For the example above, `twice_budget` charges the full allowance at each call. `twice_expanded` follows the helper bodies in the plan and adds the counts observed inside them. It proves that the resulting count stays at most two for every initial state and finite unfolding depth. Changing just the expanded claim to one makes AnTT reject the proof.

The proof in Budget.antt.in has two inductions.

1. `simulate` follows control flow by depth. At every step the expanded count is at most the amount charged so far, which is at most the caller's cap. A call preserves this relation if every amount it can spend is covered by its price.
2. `covers_plan` proves that premise by induction over the ordered helper bindings. A terminal spends its listed price. For a helper, `transfer` applies the first induction to its checked body using the evidence for earlier bindings. `expanded_bound` then applies the same argument to the root.

The expanded model allows arbitrary initial helper states, replies and finite depths. Even a partial helper prefix can be followed by the caller's continuation. This conservatively includes extra paths for upper bounds. It would be inappropriate for proving minimum counts or completion. The proof relates two scalar interpretations of the same MIR bodies. It still assumes the plan associates the right bodies with function IDs and leaves the connection to Rattle's memory, call semantics and machine code open.

## Prove a bound on Rattle's execution tree

For a direct call count, use the same resolved metadata and a separate proof module. From rattle/ with the retry example's MIR in out.ir, run

```bash
dir=compiler/cli/requests
python3 "$dir/certify.py" --tree out.ir "$dir/tests/tree.json" > TreeBudget.antt
```

Add `pub mod TreeBudget` to proofs/Lib.antt and supply `--antt TreeBudget.antt=TreeBudget.antt` at the theorem step. Run typing as usual. The script certificates.sh exercises both modes together. The tree module can also stand alone. Every rule supplies a root, an operation and a natural number maximum. Use `"operation":"*"` for all direct calls, or a fully qualified method name to count that request across local helpers.

For example, `gated` in tests/counter_free.rt reads a flag through a mutable reference, clears it and attempts a request on the enabled branch. Its rule generates

```antt
pub gated_tree : FunctionLimit src.gated 1
gated_tree = prove_function src.gated 1 grind
```

`FunctionLimit` quantifies over every context and argument list. It checks every finite prefix of the tree produced by [run_function](../../../logic/semantics/denotation/src/Denotation.antt). Each invocation spends one before its answer. Every possible reply, choice and memory result is covered. Builtins such as memory operations and table reservations spend zero. A fault ends a path. This theorem does not establish fault freedom, termination, or the safety of the memory accesses.

The proof uses Rattle's tree laws to add bounds across sequential computations. It takes the maximum across both arms of a conditional. AnTT computes the cost from the referenced MIR body and checks its proof together. The generator only selects the function and claimed limit. No scalar state projection or helper summary appears in this theorem.

Supported forms include calls, operand copies, equality, inequality, greater-than, strict addition and subtraction, negation with `not`, aggregate construction, field extraction, discriminants, static addresses, taking the address of a dereference or one of its fields, direct and single-field loads and stores through a dereference, stack storage, conditionals, switches, unreachable statements, blocks, exits, returns and empty bodies. A loop can pass when its body costs zero, when every charged path leaves the loop, or when a Boolean state change pays for a charged path back to the loop head. The named helper planner allows an opaque root whose quoted body is checked directly. It still refuses opaque helper summaries. Unsupported instructions and exhaustion of the 64-level syntax inspection depth leave an impossible obligation. Execution prefixes have no such depth limit.

### Follow a named operation through helpers

The two methods on `Channel` in tests/counter_free.rt have identical implementations. The following rules count them separately in the same execution.

```json
{
  "send": {"root":"retry::repeat_delivery","operation":"retry::Channel::send","maximum":2},
  "read": {"root":"retry::repeat_delivery","operation":"retry::Channel::peek","maximum":4}
}
```

Each delivery calls `inspect_channel`, which peeks twice, and then sends once. The outer function makes two deliveries. In tree mode, named rules automatically follow acyclic local helpers. An unavailable helper body, recursion, ambiguous method identities or unsupported MIR can prevent certification. No source annotation is needed.

The generator proposes helper costs and maps the requested path to a trait ID and slot. AnTT checks the following claims.

* **Resolution.** `lookup_prices` follows Rattle's `method_of` through the witness, generic instantiation, method table and trait check. `resolve` handles both method references and direct calls. Every successful lookup must charge the same amount as the selected slot. A method entry cannot also be a helper to open.
* **Helper bounds.** The proof checks every helper against its own `run_function` body. `linked` carries the result through the function prologue, argument and return checks and `Program.enter`. The generated `send_linked` theorem bounds a traversal that opens those helper bodies. The traversal permits arbitrary replies and finite prefixes.
* **Machine steps.** The generated `send_machine` theorem quantifies over [Starts and Steps](../../../logic/semantics/machine/src/Machine.antt). For every finite run starting at this root, `measured` counts the selected requests on thread zero. The synthetic call that starts the thread is excluded. The stack invariant reserves the helper budget on entry and restores the caller's continuation with that allowance already spent. Entering a method charges its price once. Nested calls inside the handler do not count, including callbacks. Other threads may run and change memory. Their requests are outside this count.

### Loop and scheduler proofs

`counted_loop` takes a remaining budget for each loop state and a proof of `Preserves`. It proves the bound for all finite prefixes of `iterate`. For MIR use `counted_statement` with a budget on locals. The [retry proof](tests/Counted.antt.in) shows how a failed attempt spends a credit. The [automatic rule](Tree.antt.in) first checks the cost of one iteration. For a positive cost it propagates the required budget backwards from each exit. A path back to the loop head must retain the amount needed in its new state. The checker selects one Boolean local and propagates costs twice from zero. AnTT checks the resulting candidate for both incoming values, including returns, breaks and back edges. Unknown writes allow either value. The [tests](tests/loops.sh) include both flag polarities, optional calls, weighted counters and countdowns.

The [thread checker](Threads.antt.in) has two proof rules. The deterministic estimator computes `max(fallback, parent + child)` recursively. It follows calls, returns, reservations and spawns. It produces no bound for arbitrary memory requests, system calls, choices, faults, aborts or exhausted inspection depth. The depth limits the proof search. The resulting theorem covers every finite execution prefix. [Split.antt.in](tests/Split.antt.in) shows how to use `thread_check`, `thread_fits` and `inferred_entry` on a linked machine program.

The symbolic rule `Survey` asks AnTT to find a budget for the parent and assigns the remainder to the child. It checks the failure continuation with the original allowance and quantifies over every possible reply to memory requests, system calls and choices. A fault ends that path's count. The ordinary verdict handles program safety separately. At the inspection limit, a path can continue if it returns to a designated thread state with exactly the original budget. A [polling example](tests/Concurrent.antt.in) proves a zero-call bound across arbitrarily many memory replies. The proof supplies the recurring state and its unfolding equation.

For a manual proof, supply a predicate `ticket t n` expressing that thread `t` can continue with budget `n`. Prove `Closed` for every possible next step, including every reply and both outcomes of a spawn. [The scheduler proof](Threads.antt.in) derives `all_threads` for funded machine states and `from_entry` for runs from a funded entry. [The example](tests/Concurrent.antt.in) includes an explicit split and two schedules. Global counting includes thread entry and nested calls. The generated global rates charge only matching method IDs. The default initial-thread theorem uses a separate meter.

### Link conditions and scope

For an arbitrary program, `Table` checks the implementation slots against runtime function prices. `Entries` requires that the root and helpers at the specified IDs have the checked bodies. Imported implementations can be assigned prices by the caller through `external`, subject to the same table condition.

For a concrete check, regenerate the IR with the current requests binary, then run

```bash
python3 "$dir/certify.py" --tree --local-link out.ir "$dir/tests/tree.json" > TreeBudget.antt
```

This adds a local program built with Rattle's `link` from the extracted function, type and impl lists and their compiler-generated definitions. `send_local_machine` checks the table and entry conditions for this fragment. The fragment omits imported bodies, statics, thread locals and system call implementations. It requires local implementation metadata. The name-to-ID extraction and completeness of the fragment relative to a final build still need independent validation. A missing witness can fault, so the regression test separately proves that the example witness resolves both methods to their intended IDs.

All these claims are upper bounds. They allow early termination, failed lookup and faults. They establish neither fault freedom nor that the maximum is attainable. Keep the ordinary verification steps. The scalar retry and branch projections still have separate semantics.

### Build from a policy

[enforce.py](enforce.py) builds a standalone application from source. A reviewed JSON document names an executable entry, one scope and one or more independent inclusive limits. No proof-writing step is needed for the request limits. The application still has to prove its ordinary contracts.

~~~json
{
  "root": "sample::main",
  "scope": "all",
  "limits": {
    "sample::Probe::read": 1,
    "sample::Probe::mark": 1
  }
}
~~~

Build the development compiler, extractor and native example with the three build commands in the next section. From rattle/ use a new output directory for every invocation.

~~~sh
dir=compiler/cli/requests
python3 -B "$dir/enforce.py" "$dir/tests/dual.json" "$dir/tests/dual.rt" ./checked-dual --core
root=tests/native_effects
python3 -B "$dir/enforce.py" "$dir/tests/initial.json" "$root/app/src/main.rt" ./checked-app \
    --dep requests="$root/requests/src/lib.rt" --dep adapters="$root/adapters/src/lib.rt"
python3 -B "$dir/tests/test_enforce.py"
bash "$dir/tests/enforce.sh"
~~~

The driver takes crate roots and optional dependencies in build order. By default it links std. Use --core for core alone. For conventional src/ roots it loads the crate's ordinary proofs/ and specs/ modules. The policy cannot supply proof text, prices, IR, precompiled application theorems, compiler flags or an axiom list. Keep the checkout stable and trusted for the duration of a build. The driver uses fresh scratch files and the matching prebuilt standard-library artifacts.

* **initial** uses the initial-thread meter, expands verified helper summaries, excludes handler internals and assigns indirect calls zero. The final checked statements include every finite machine prefix, every supplied Linux witness and the native corollary.
* **all** uses the global meter. Its entry survey includes spawned workers and nested calls to priced endpoints. It requires a successful survey at the requested bound for every operation. The global native corollary preserves the existential observation witness. Neither scope counts arbitrary system activity outside its meter.

For each operation the driver resolves the named trait and method index from fresh compiler exports. It rejects duplicate keys, missing and ambiguous selectors, and unsupported scopes. The final AnTT types are built directly from this resolution and the input limits, separately from the proof search. They pin the linked entry, slot function, local endpoint prices and limits. The checker also validates the linked implementation table. The front end, projection and policy driver remain trusted to translate names and select the intended semantics. No formal correctness proof of that translation is claimed.

A successful run publishes app, Lib.antt, audit.log and policy.json together. A failed proof, unsupported program shape or search limit leaves no new bundle. A refusal alone does not establish that a violating execution exists. This path targets the existing finite proof fragments. It does not synthesize general loop invariants, prove liveness or accept arbitrary build configurations.

### Enforce the reviewed Tap policy

From rattle/ with the bootstrap compiler installed, build the development compiler and extractor together. The native artifacts must match that compiler's source hash.

~~~sh
bazel build --jobs=3 --output_groups=default //compiler/cli/rattle:rattle.effects_dev //compiler/cli/requests
install -m755 bazel-bin/compiler/cli/rattle/rattle.effects_dev build/effects
bazel build --jobs=4 --//bazel:rattle=//:native_effects //tests/native_effects/app:app
python3 -B compiler/cli/requests/tap.py ./checked-tap
~~~

[The policy driver](tap.py) accepts only the reviewed three-crate example. It checks an inclusive bound of two on the initial thread starting at app::main. The selected operation is requests::Tap::observe. The existing Tree meter opens the three helper bodies and charges method entries. The synthetic startup call, indirect calls, other workers and work inside method implementations are outside this measure. A different scope needs a separate policy. Do not use this result as a global transport limit.

[The pinned plan](tap.ir) records the trait ID, slot, implementations and helper calls for the example. No user-supplied projection determines prices. The [acceptance obligations](Tap.antt.in) additionally fix the entry, slot function, both unit prices and cap. AnTT must accept the finite-prefix bound and the bound on each supplied Linux witness as well as the existential native corollary. Entry and bodies come from the same Program and quoted layers as the ordinary verdict. Mapping source names to these IDs remains a review obligation. The integration test regenerates the candidate from all three MIR exports and demands exact equality. A changed source that still proves the fixed claim may pass.

The driver always constructs its own proof. Optional `--candidate FILE` checks reproducibility and cannot introduce definitions. Even a different valid proof fails that comparison. Optional `--app` and `--adapters` select theorem files to recheck. Logic, dependencies and options are fixed. The tool publishes a new directory containing the executable, checked source, audit log and policy metadata only after both checks succeed. The hashes identify local artifacts. They are unsigned and require a trusted build environment. A nonzero exit supplies no verdict, including when proof search runs out of resources.

The compiler keeps the Program and companion axiom grants separate. AnTT's [check_last](../../antt/src/project.rt) reports the complete allowed list, including unused grants. Both projects currently derive their grants from the same logic configuration. The CLI rejects additions to the companion list before publication. The ordinary sidecar therefore covers the union. The fixed driver supplies no opt-ins and refuses a conditional sidecar. The generic driver below supports conditional checking and arbitrary claims.

For fast publication controls run `python3 -B compiler/cli/requests/tests/test_tap.py`. The full boundary script below also checks changed linked code, conditional evidence, fresh outputs and actual binaries.

### Check a native program

Use the experimental compiler for the entire build. From `rattle/` run the [three-crate test](tests/boundaries.sh) after building the request tool and installing the compiler.

```sh
bash compiler/cli/requests/tests/boundaries.sh
```

The script builds the ordinary application, a variant with an extra request in `main` and another with a changed imported helper. It extracts the MIR projections with the same dependency interfaces used to build the crates. Here is the generation step for the original app, using short filenames.

```sh
dir=compiler/cli/requests
python3 "$dir/certify.py" --verdict app.ir "$dir/tests/app.json" \
    --dependency adapters.ir --dependency requests.ir > Lib.antt
```

Use [verdict.sh](verdict.sh) to check the generated file and produce the binary. Give it an unused output path, the certificate, then the ordinary standalone verdict arguments excluding `--output`. The [test script](tests/boundaries.sh) constructs the arrays of logic options and theorem files for this example.

```bash
bash "$dir/verdict.sh" ./checked-app Lib.antt --threads 2 --crate-name app \
    "${logic[@]}" "${theorems[@]}" "$adapters" "$original"
```

The wrapper passes `--antt Lib.antt=Lib.antt` to the experimental verdict step and uses a fresh cache. It requires both the quoted input and the companion module in the cache before publishing the binary. This catches older compilers that ignore the extra argument. Use the generated file unchanged. As with any hand-authored proof, replacing the statement could change the guarantee. The compiler first checks the ordinary project through `Program`. It then reuses the cached modules to check the companion proof and reports any errors from that check directly.

The generator accepts one or more named upper bounds rooted at the app's `main`. It merges repeated imports and rejects duplicate function IDs. Each call site still contributes separately. The [verdict](../../proving/prover/src/verdict.rt) supplies the ordered list of quoted crate bodies to the [companion proof](Verdict.antt.in). The check runs before the compiler writes the executable. Ordinary builds without a companion proof retain the existing verdict.

### Infer a global limit at the executable entry

Add `--all-threads` to `--verdict` to require an inferred global bound instead of the default initial-thread proof. The policy still names an operation, the application's `main` and a maximum. Run the [complete example](tests/global.sh) with `bash compiler/cli/requests/tests/global.sh`. It builds the same program against `core` and against the full standard library. Both builds accept one request and reject a zero limit before publishing a binary.

This mode checks the actual executable entry and the method prices against the linked implementation table. It follows calls inside helpers and handlers, so it does not charge helper summaries. The [index proof](Index.antt.in) checks each selected function, type and implementation against the executable and proves that looking there first preserves the program. The proof can then treat unrelated code as an unknown parameter. Supply `--dependency` for each imported crate whose bodies the proof needs.

The generated symbolic proof starts at the executable entry and inspects 48 transitions per path. A path still running at that point must return to the entry state with its original budget. Other cycles can be handled in AnTT with `surveyed_prefix` and a separate recurrence proof. Long paths or large case splits can still exceed proof-search limits. The [three-crate test](tests/boundaries.sh) checks [two calls](tests/shared.rt) to `requests::inspect` against the full standard library and rejects a budget of one. Its separate initial-thread test also exercises the handler that writes to standard error.

The [worked example](INVESTIGATION.md) describes the result and trust assumptions.

## Checking the call projection

The scoped policy driver passes `--emit-mir` to `enforce.py`. This asks
for a static cross-check as part of the same executable verdict. For each
projected function, [the generator](calls.py) proposes an ordered sequence
of calls. [AnTT](Calls.antt.in) reads the body from
`executable_program.functions` and checks equality by reduction. The
sequence retains destinations, function IDs or trait and slot, argument
local numbers and boundaries for blocks, storage, branches and switch arms.
A missing function cannot pass as an empty sequence.

The [negative check](../../../tests/native_effects/semantics/check_link.py)
uses the original theorem and changes only the projected positions of a
handler and its argument. The budget stays the same. The verdict must fail
on the equality for that function.

This is a static projection. It ignores nonlocal operand values, generic
witnesses, indirect calls, loop and witness bodies and individual assignments.
It does not prove reachability or that two uses of a local read the same
value. The separate request bound applies to the execution tree. Paths,
the choice of source functions and the mapping to numeric identities still
depend on the frontend and extractor.

The scoped driver's `--native` path uses the same checks without a quota.
For a generated future's `poll`, the quoted body has an extra dispatch
switch. The checker recovers the initial body from tag zero and rebuilds
the complete switch with the denotation's `entries` function. It checks
the tag local, all resume arms and the static call projection of the
initial body. This does not establish which tag will be observed at
runtime or prove an invariant on the contents of saved fields.

## Matching a coroutine to the linked program

Run `requests --coroutines PATH mir …` with the same arguments as
`requests mir`. The extra file is tab-separated. Each frame identifies
its creator, enclosing item, poll, finish and optional destructor.
Variables, places, types and program points are numbered within a frame.
Source offsets are UTF-8 bytes. An expansion has its own coordinates.
An await records its recovery label, input child, poll result, reply
destination, witness, cleanup range and kept variables.

The scoped driver collects these files with `--suspend`. Its native
verdict and request policies compare every projected coroutine with the
linked poll. To reproduce the layout checks on ordinary async code, run
`python3 -B tests/native_effects/correspondence/layout.py` from `rattle/`.
The check uses `build/antt` and the compiler's item and text specifications
to derive method IDs. A linear coroutine must have no function at the drop
ID. Other coroutines must have a matching cleanup dispatch. Its suspended
cases restore the same locals and fields as the corresponding poll.
The initial case checks the constructor argument prefix.

The [layout reconstruction](frame_binding.py) follows the emitter's
parameter storage and drop flag order. Each live variable needs a distinct
field at that suspension. A later suspension can reuse it. AnTT compares
the entire list of recovery records to the [linked body](Binding.antt.in).
The extractor and the generation of proof inputs remain trusted for
completeness. The inventory includes explicit loan origins. For each await, the
extractor runs the borrow solver and records the local lifetimes in the
proof generator’s pending context. For example, in [choose](../../../tests/native_effects/correspondence/loans.rt)
the reborrow survives the first await. Returning it exits the function.
Only the other branch reaches the second await, by which time the
reborrow has ended. Moving the write before the branch is rejected.

These lifetimes describe the automatic derivation. The extractor supplies
no handwritten proof choices, macro hints or dependency contracts. Its
local lifetime list does not account for every external borrow. The normal
typing and proof checks still have to pass. Runtime destruction order and
the relation between erased and source types need separate proofs.
