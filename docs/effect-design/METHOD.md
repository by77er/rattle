# Comparative study plan

Baseline is by77er/rattle at 22f14d214 (compiler source cf1105324). Evaluate independent choices before combining them.

* A. Existing direct trait dictionaries, contracts, ordinary explicit control and local closures. Include costs of hand proofs.
* B. Add checked summaries or scoped evidence, retaining ordinary control. Include an explicit state machine where needed.
* C. Add scoped, resumable operations and an inferred open row. Account for control and resource proofs.

Same cases for all three. Two clocks including aliasing and recursion. A callback used twice. Then::poll and cancellation. Two nested handlers with non-tail clause work. A silent operation erased before native execution. A bounded retry with ambiguous external outcome.

Assess what the user has to write, which guarantees follow and at which observation layer, negative mutations, separate compilation, trusted assumptions, compatibility and cost. Distinguish impossibility, lack of automation and missing measurements. Record disagreement and what could change the choice. Prefer the simplest sufficient mechanism per use case. No score based on novelty or amount of implementation work already done.
