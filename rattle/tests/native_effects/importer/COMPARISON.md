# Two ways to import a delivery

The [ordinary Rattle implementation](explicit.rt) puts a pricing policy and
a substitution report in one `Import` struct. The [effectful implementation](effects.rt)
lets a caller choose the lookup policy and the audit handler separately.
Both read the same three rows through [one runner](runner.rt).

## What happens when the last lookup fails?

Consider four units of 91, five of 20 and eight of 99. Preview recognizes
91 as a legacy code for bolts and records it. The first two rows are worth
150¢. Neither policy recognizes 99. The clerk should see the correction
for 91 and no delivery total.

In ordinary Rattle, `normalize` asks the policy for a replacement and uses
`?` before recording the code. The refusal travels back through `value`
and `batch`. Look at the expression that adds up the rows.

```rattle
Some(self.value(a)? as u32 + self.value(b)? as u32 + self.value(c)? as u32)
```

With effects, `normalize` requests a product. Refusing to resume cancels
the calculation inside `preview`. The audit handler lives outside that
scope, so its earlier write survives. Here is the same addition in the effects version.

```rattle
value(a) as u32 + value(b) as u32 + value(c) as u32
```

## What changes when requirements change?

| Change | Ordinary Rattle | With effects |
|---|---|---|
| Recognize another alias | Edit `Policy::substitute`. | Edit `legacy`. |
| Count corrections instead of retaining codes | Replace `Report` and its `record` method. | Install a counter implementing `Audit`. |
| Offer both kinds of report under either policy | Parameterize `Import` over a recorder or add a choice to its report field. | Install either recorder around the same `preview` or `strict` call. |
| Explain why an import failed | Change the failure type and propagate the reason. | Record the unknown code in the handler before declining to resume. |

The first change is equally local. The third is where independent handlers
help. Neither pricing function needs to know which recorder is active.
The tradeoff is that a reader has to follow the enclosing handlers to see
where the calculation can stop.

## Measurements

| Measure | Ordinary Rattle | With effects |
|---|---:|---:|
| Nonblank, noncomment source lines | 69 | 77 |
| Propagation sites using `?` | 5 | 0 |
| Functions among `normalize`, `value`, `batch` taking `&mut self` | 3 | 0 |
| Functions among those three returning `Option` | 3 | 0 |
| Verified executable size, bytes | 83,936 | 102,832 |
| Handwritten AnTT proof files for the business logic | 0 | 0 |
| Deliveries matching the reference result | 500/500 | 500/500 |

The effects version adds eight lines and 18,896 executable bytes (22.5%).
It makes the arithmetic easier to read in isolation. The ordinary version
makes the early returns and mutable state easier to find. For a three-row
importer with a fixed report, I'd keep the ordinary version.

## Is it easier to prove?

Both programs passed Rattle's theorem, typing and native verdict checks.
Neither needed a handwritten proof for the pricing logic. The native
checks don't establish that the catalog is correct or that the two
programs agree for every possible input. We tested those outcomes
separately. **This comparison shows no reduction in proof effort.**

Consider a larger importer where every substitution needs approval.
A clerk can approve a replacement, a nightly job must refuse it, and a
test supplies a fixed decision. A request at the point of substitution
would let each caller choose its policy without threading a new argument
through pricing and aggregation. The explicit version could also extend
its existing `Import` context without adding parameters.

A stronger test would start with a proved rule such as “every accepted
replacement preserves the unit price.” Give the abstract lookup that
postcondition, prove it for each supplier, then add a supplier and count
which existing proofs need edits. An ordinary trait can carry a similar
contract. The suspended lookup here only declares a reply type, so it
cannot establish that rule by itself.

## Reproduce the comparison

Run `bash tests/native_effects/importer/check.sh` from `rattle/` after
building the development tools and libraries. It appends the same runner
to each source, builds both native programs and runs [the comparison](compare.py).
Line counts exclude the runner, blank lines and comment-only lines.
File sizes include the runner and depend on the toolchain. They measure
neither runtime nor peak memory.

The test covers both policies, every three-code sequence drawn from
10, 20, 91, 92 and 99, and two quantity triples, (4, 5, 8) and (0, 255, 1).
For each delivery it checks the status, total and ordered audit against
a separate table-based implementation. The Python CSV adapter is outside
Rattle's proof. The shared native entry point permits I/O and delegates
reading and writing to functions with explicit permissions.
