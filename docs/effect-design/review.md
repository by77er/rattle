# Independent review of the comparison

**Keep A as the baseline. Test the policy checker separately from B's reusable summaries. Prototype scoped suspension separately from general rows.** The [six cases](METHOD.md) identify distinctions a checker must respect. They do not establish which implementation is cheapest. Calling B the production recommendation in [the handler dissent](case-for-handlers.md) is premature for a proposed compiler feature. B is a reasonable research priority where a client actually needs a checked dispatch bound.

## What was reproduced
> Follow-up from the study lead. The table records the intermediate review. [Final evidence](evidence/README.md) includes the separate typing check, isolated removals and confirmed results. [Tagged cancellation](guards.py) adds the missing serial numbers.

I reran [control.py](control.py) and [language_model.py](language_model.py). The former found 876 flat-order disagreements in 1,020 cases. Its two successful alternatives cannot distinguish two activations of one owner in the log. Replacing the per-owner stack with a queue would pass because each element is just its owner. Tag requests with serial numbers, vary the post-work by payload, and test a cancellation that releases exactly the live guards. The proposed three-request [combined case](case-for-handlers.md) is a good next test. Its two live inner guards require the middle request to resume. Canceling there tests cleanup of only the first guard.

The language model obtained 142 unequal exact sets and 210 undercounts in 225 ordered pairs. The latter number follows immediately from 14 nonempty choices of F times 15 choices of G. The model constructs words, then takes sets. It never solves a constraint, generalizes a variable or checks an imported scheme. In [the compiler comparison](compiler.md), equating tails rejects disjoint **exact** rows. Widening to a shared upper bound can accept both callbacks. The precision test is whether a client can subsequently recover *only* F's requirements.

I inspected the local compare-effects logs and fixture differences without rerunning the compiler. At inspection the following results were visible.

| Consumer group | probe-auto errors | probe-native | seven |
|---|---|---|---|
| service | quiet_holding, quiet_then | theorem and typing passed | no separate run seen |
| core | quiet_deadline, quiet_tick | theorem and typing passed | theorem and typing passed |
| runtime | quiet_detached | theorem and typing passed | shell error invoking --output, inconclusive |

Use the final completion markers for any updated results. A directory path records startup. The bare native logs concern different inputs. The [seven change](evidence/seven.diff) removes only the explicit allowance for full, so its core success isolates a useful omission. The [inference change](evidence/infer.diff) removes six allowances, with two other allowances retained from the strengthened baseline. Five failed goals do not establish a minimum of seven annotations over all possible programs or even all subsets. For the fixed fixtures, remove each declaration singly and keep imported core contracts fixed when testing runtime. The two numeric failures also rule out explaining the whole result solely by the generic owned-parameter guard. A countermodel for permission containment says nothing about an abort at execution. A historical regression attribution needs identical fixtures and dependencies on both compiler versions.

## A missing experiment for general rows

Most cases were selected for counts, lifetimes or ordering. A system of operation sets alone cannot answer those questions. Give rows a separate chance on *modular precision*, holding the control convention and quantitative policy fixed.

1. Publish an adapter factory taking no callback. It returns one reusable adapter whose method accepts a future client callback, runs it under a fresh private clock h and forwards all external demands. Schematic method type: for every E outside h's scope, accept a callback usable for fresh h with demand at most E ∪ {h.read}, then return with demand at most E. Assume a silent total clock implementation. Keep the callback result independent of h. The quantifier belongs inside the returned interface. No callback value exists when publishing the factory.
2. Compile the producer and a forwarding crate before authoring the client. Use the same adapter twice with disjoint external demands, then with overlapping ones. Include an external clock of the same trait as h. Check each result against its own narrow allowance. Reject dropping the external clock, leaking h through a returned closure, or adding an undeclared write. Separately return a pair of thunks wrapping F and G. Calling only the first must type-check under F's allowance alone.
3. Compare a generic method with callback projections and scoped masking, explicit effect witnesses, and independently quantified rows. Allow each the same abstract types and generic methods. First supply schemes by hand, then attempt inference. This separates expressibility from annotation cost and rank restrictions. A generic method can project the callback at method entry even though the factory could not. If that works, this example supplies no necessity argument for general rows. If every encoding fails, isolate scope or rank support before attributing the failure to rows.

Require a stable upstream interface and proof, a precise client diagnostic on each invalid edit and separate counts of annotations and rejected valid clients. Repeat with an ordinary explicit capability and then a common suspension convention. Otherwise a win might come entirely from the control interface.

## Compiler costs that could reverse the ranking

Use the same accepted programs, proof scope and optimizer settings. Compare explicit contracts, independent policy checking alone, exported summaries, then a generated explicit machine and scoped handlers with identical public suspension guarantees. Vary row representation within each applicable variant. Keep a direct, effect-free client as a control.

* **Sharing.** Build a chain of helpers where each level calls the preceding level twice. At depth d there are d+1 distinct helper bodies and 2^d leaf dispatches on full completion. With one repeated label the demand set stays constant. Measure serialized interface bytes, unique summary nodes, proof bytes and peak memory as depth increases. A slowdown could come from expanding proofs or arithmetic, even when row width is one.
* **Width and specialization.** Fix depth and vary distinct labels, then permute callback instantiations with the same normalized demand. Count solver constraints, generated bodies, cache entries and linked text bytes. Separately increase simultaneously pending activations at one site and measure peak saved bytes. Static site count cannot predict live storage.
* **Invalidation.** Time clean builds, unchanged rebuilds, a private edit preserving the public theorem, an imported destructor change and a widened public premise with one and ten clients. Compare incremental verdicts to fresh ones and count downstream rechecks. Record compiler revision, flags, threads, cache state and repeated wall-time samples by phase, including proof generation and checking. Keep failures and timeouts visible. The [fixture script](evidence/check.sh) uses untracked inputs and fresh outputs. Its logs cannot establish incremental reuse.

A smaller handwritten interface justifies a usability claim only after counting displaced annotations, generated obligations requiring human help and edits to clients. A faster failing check is no performance win over a successful proof.
