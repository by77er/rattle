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
work=$(mktemp -d)
python3 -Bu tests/native_effects/continuations/source/freight_prefix.py
python3 -Bu tests/native_effects/continuations/source/freight.py \
    --mutations --kernels --native "$work/freight"
python3 -Bu tests/native_effects/continuations/source/freight_history.py \
    "$work/freight" "$work/history" --mutations --kernels
```

Set `ANTT_CORE` if the checker lives outside `build/cargo/release`.
The standalone prefix check replays both kernels on the observer and
accounting proofs. For the emission, route and C1 checks alone, run
`freight.py` without `--native`. The native command keeps the MIR, frame
inventories, generated companion, audit logs and both executables.
The history command checks the machine path. Its `--kernels` option
replays the linked proof and its dependencies. Both kernels checked
802,340 items. All 24 selected statements reported no axioms, including
the executable verdict, machine correspondence and every-step accounting.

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

## What actually ran

[FreightHistory.antt](FreightHistory.antt) constructs a terminating
execution of the linked program from its initial memory and projects
the calls from that same machine path. [FreightTrace.antt](FreightTrace.antt)
compares these calls with the C1 traces for the three native orders.

Every stock request must use the address **and allocation identity**
passed into `place`. For both parcels that reach the carrier, the
projection observes the write of `Asked` inside the request future,
then `fulfill` returning `Pending`. Replacing the same `Asked` value
inside the waiting loop does not count as a second publication.

- Acceptance checks the callback result, the write of `Answered`, the
  value returned by the request future and the price sent to dispatch.
- Refusal checks that the request future's destructor returns before
  the direct release call. The rejected request has no reply.
- Insufficient stock returns zero grams without asking the carrier.

The four C1 relay notices correspond to three reservations and one
dispatch made by `fulfill` with the carrier's poll still on the stack.
Release takes place outside that poll. A relay does not add another
request. Together the orders publish seven requests and receive six
replies, even though the external platform trace is empty.

The replay also compares **all ten stores** to the borrowed allocation
during the three calls to `place`. It checks field offsets and widths
against the linked `Bin` layout and checks each value in execution order
against the C1 updates. Each successful reservation writes the available
and held quantities. Dispatch writes shipped, held and freight. Release
writes released, available and held. The unavailable reservation leaves
the bin unchanged and produces no store.

This is a closed client. Reconstructing its syntax does not prove a general
interpretation of Rattle source. The [mixed path proof](mixed/README.md)
relates the abstract invariant to direct stock updates around a carrier
request for all byte quantities and any finite number of parked polls. The [linked replay](freight-history-evidence.txt) establishes
one execution of the three cases in `main`. Its counts describe that
execution. They do not enforce a request budget on other callers.

## Stopping between replies

A prefix of the checked execution can end while a quote is still pending.
[FreightPrefix.antt](FreightPrefix.antt) proves an accounting identity at
every machine step. The observer retains its open call stack and the
borrowed bin pointer, so continuing from the cut reconstructs the full
trace. For any nonnegative fee assigned to each observed event, the fees
on the two parts add up to the fee on the complete trace.

When each publication costs one, **requests so far equal replies plus
refusals plus one if a request remains outstanding**. Across this run,
no prefix exceeds seven requests or one refusal. Two snapshots illustrate
why counting replies alone misses work.

| Last observation | Requests | Replies | Refusals | Outstanding |
| --- | ---: | ---: | ---: | ---: |
| First parcel returns Pending | 2 | 1 | 0 | 1 |
| Carrier declines the second parcel | 5 | 4 | 1 | 0 |

The first row already includes the unanswered quote. The second retains
the declined quote's charge before the release request starts.
