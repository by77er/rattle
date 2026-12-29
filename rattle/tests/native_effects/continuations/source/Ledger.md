# Charging a forwarded operation

Suppose a cache forwards key 2 and the parent refuses. There is one
publication, one relay and one cancellation. The relay cannot spend a
second request. The cancellation must refer to an outstanding charge.

[Ledger](Ledger.antt) proves a prefix property for every program built
with the [C1 source constructors](../../semantics/src/Continuations.antt).
Assign any natural-number price to each operation identity, including
its instance and payload. For any prefix of the execution,

```text
cost of replies and cancellations so far ≤ cost of publications so far
```

If the next event is a reply, cancellation or relay, its price must also
fit in the remaining balance. A relay keeps the balance. A reply or
cancellation consumes it. Giving one key a price of one and all others
zero tests that key in isolation. This is an aggregate statement per
identity. It cannot distinguish two visits with identical keys.

The proof proceeds by induction on the source. Sequencing reserves enough
credit for the continuation. Handling a request runs its clause with
zero credit of its own. The interrupted computation keeps the credit for
the eventual decision. An outer clause may cancel the operation that
the current clause is waiting for. Consequently the proof does not
require every publication to have a reply or cancellation event of its own.

[MachineLedger](MachineLedger.antt) transfers the bound to every step
of a recorded execution when its observation matches the source trace.
The second theorem accepts a family indexed by the allocation choices
of the actual machine prefix. This can also cover a run that never
reaches its intended return. Both require a separately checked observation
of the linked code. Neither theorem derives that observation from arbitrary
Rattle syntax.

Run the focused suite from `rattle/` with the development tools built.

```sh
python3 -B tests/native_effects/continuations/source/world.py --kernels --mutations
```

[Both kernels](world-evidence.txt) checked the eight selected ledger
statements without axiom dependencies. Of the 201 supporting items for
`Ledger.prefixes`, 35 used native answers. Erasing a publication,
doubling relay credit, ignoring refusal and switching the machine prefix
with the suffix each failed the elaborator check.
