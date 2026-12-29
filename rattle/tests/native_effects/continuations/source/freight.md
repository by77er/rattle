# Borrowing inventory across a carrier quote

[freight.rt](freight.rt) reserves items from a bin before asking a carrier
for a price. The parcel weight depends on the reservation. Accepting the
price ships the held items. Declining it skips dispatch and returns the
items to the original bin. The refusal handler cannot release them itself
while the suspended computation still borrows the bin. Instead, `place`
matches on the handler result and calls `release` after cancellation.

`fulfill` only sees the operations it uses. The [emitted code](freight.emitted.rt)
shows the work needed to pass both an exclusive stock reference and a
carrier port through the call chain. The compiler keeps `shipping` as a
transparent future constructor. The two awaits are in `fulfill` and the
async block in `place`.

The bin starts with eight items at 250 grams each. The carrier accepts up
to one kilogram for 475 cents. The native entry point tests these receipts
and verifies that no items remain held in any case.

| Units | Published operations in C1 | Sent | Available | Shipped | Released | Cents |
| ---: | --- | --- | ---: | ---: | ---: | ---: |
| 4 | reserve, quote, dispatch | yes | 4 | 4 | 0 | 475 |
| 5 | reserve, quote (declined), release | no | 8 | 0 | 5 | 0 |
| 9 | reserve | no | 8 | 0 | 0 | 0 |

## Reproduce

From `rattle/` with the native compiler, matching core and logic artifacts,
request extractor, AnTT and antt-core built, run

```sh
python3 -Bu tests/native_effects/continuations/source/freight.py \
    --mutations --kernels --native "$(mktemp -d)/freight"
```

Set `ANTT_CORE` if the checker lives outside `build/cargo/release`.
Omit `--native` to run only the emission, route and C1 checks. The native
command keeps the MIR, frame inventories, generated companion, audit logs
and both executables under the chosen new directory.

The [focused results](freight-evidence.txt) include the tool hashes,
statement hashes and executable digest. The recorded native check reused
the just-built resumable theorem after fixing a missing source mount in
the scratch directory. The command above builds that dependency anew.

## What the checks establish

- [Freight.antt](Freight.antt) uses C1's nested delimiters, typed
  requests, state updates and refusal. Each of the three proofs checks
  the full trace and final bin. Both successful reserve and failed
  reserve pass through the inner delimiter. Dispatch passes through it
  after resumption. Release runs outside it. Forwarding never charges
  twice and the refused quote still costs one publication. For **every
  u8 quantity**, `every_order` checks the abstract result, stock
  conservation, zero remaining holds, shipment, release, price and
  publication count. Quantities 1 through 8 cost three requests. Zero
  and quantities above 8 cost one.
- [FreightGrammar.antt](FreightGrammar.antt) reconstructs both complete
  files, deriving the expected tuples in both entry points from C1
  execution. The grammar fixes the fixture's method bodies and control
  flow. Six mutation tests change a release, price, expected result,
  receiver, await or state update and require the matching reconstruction
  theorem to fail. The model uses natural arithmetic on inputs whose
  successful reservations never saturate.
- The scoped checker verifies the emitted program, including its frame
  and call projections. [FreightLoan.antt](FreightLoan.antt) adds equations
  over that same executable's linked functions. They follow stock through
  the wrapper capture, tie reserve and dispatch to constructor argument 1
  and check the save and restore mapping for that receiver. Release
  traces back to the matching argument of `place`.

This is a closed client. Reconstructing its syntax does not prove a general
interpretation of Rattle source. The receiver checks concern static MIR
provenance. The three native observations test final receipts, leaving the
dynamic correspondence of every intermediate MIR step with C1 open. The
publication totals are C1 results, with no executable request policy.
The dual-kernel option covers the C1 and grammar module tree. The compiler
verdict and receiver extension are separate native checks.
