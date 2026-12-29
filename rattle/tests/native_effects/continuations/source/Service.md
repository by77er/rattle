# Servicing a suspended request with direct calls

Suppose a caller has reserved a quote and is waiting for a price.
The [direct program](nested.rt) consults a clock and a price source
four times each. The final price is zero. Counting the last reply
alone would miss seven reads, including two temporary overrides.

[DirectRun](DirectRun.antt) evaluates each helper twice. One evaluation
can see every enclosing handler. The other passes only the receivers in
the helper's inferred row. The proof works for any interpretation of
literals, requests, sequencing and missing calls. In particular, it
preserves the complete sequence of resolved requests before choosing
any replies.

[Service](Service.antt) converts that sequence into a typed direct
expression and a cost plan. It proves that the source plan covers
the expression using inferred arguments. The request price can vary
by effect, and each implementation can update shared state. A caller
may resume when the following premises hold.

- The parked caller satisfies the suspension invariant, including
  ownership and the cancellation path for each saved resource.
- The source plan fits the caller's reservation.
- Each direct implementation satisfies its contract. Under the parked
  request's precondition, the source expression guarantees its required
  reply and state.

The conclusion supplies an actual resume step in the C1 model. It
preserves the source reply and state, bounds the charge and restores
the invariant for the caller's continuation.

## What the example checks

[Example](Example.antt) gives the caller nine units. It reserves eight
for the direct reads and retains one for releasing a saved token.
Each direct read costs one and increments a counter.

| Path from the parked caller | Counter at exit | Budget accounted for |
| --- | ---: | ---: |
| Resume after all eight reads | 8 | 8 |
| Cancel and release the token before dispatch | 1 | 9 |

The counter starts at zero on both paths. Cancellation retains the
eight reserved units and adds one for cleanup. No direct read runs on
that path. The [negative checks](mutations.py) reject charging seven
reads, losing the token, releasing it for free and resuming with the
old counter.

Run the [source checks](README.md#reproduction) to regenerate this
example and its [kernel evidence](evidence.txt). The direct program's
native verdict is separate. The parked caller is an AnTT model. A
machine execution linking this caller to a compiled service remains open.

## Following the reads into the machine

For the direct sample, [the linked verdict](DirectThread.antt.in)
uses the program from the executable theorem. It resolves generic
method calls in the actual caller environments. Four promoted constants
supply the receivers. Each address comes from that constant's position
in the program's static table. The checker runs the machine's initializer
and verifies each lookup and load against the resulting memory.

The call tree includes four quotes. Each quote calls the clock method,
a helper and the price method. Matching every call to its return leaves
eight method replies. These must agree with the source keys, order and
values. The number of replies must equal the cost of the direct program
with one unit per read. The proof joins that check to the thread and
memory events of the same terminating execution.

After the [source reproduction](README.md#reproduction), run from
`rattle/` with the same output path and kernel checker.

```sh
python3 -B "$dir/direct_link.py" "$out" --work "$(mktemp -d)" --kernels --mutations
```

The verdict uses the concrete function, trait implementation and static
identifiers from this fixture. These names and the source bytes are
inputs to the checker. It proves a legal execution starting at Rattle
main for one static placement. The parked caller above remains a model.

### Other executions from the same placement

[Forced](../local/Forced.antt) checks more than existence for this sample.
For the initialized machine state above, every finite path has a common
upper bound on its number of non-pause steps. A halted path returns zero
or exhausts stack or table space. It cannot fault, issue platform events
or return another value. The machine permits an arbitrary number of
scheduler pauses, even in a halted state.

The proof follows calls, returns, reservations, static lookups and loads.
The replay supplies a successful response for each memory operation.
The checker also proves these operations have just one machine choice.
It excludes arbitrary internal choices and proves no thread-local cleanup
is available on return. The [cross-crate read](../local/README.md#every-returning-schedule-of-the-cross-crate-read)
also records the allocator's address choices.

The observation comes from the scheduled thread at each machine step.
Every finite path records a prefix of the expected calls and replies.
On normal return the prefix is complete. `every_return` pairs those
calls with their replies and checks the eight service receipts and
their charge against the source. An exhausted execution can stop early.

`trace_prefix` checks the order of entries as well as replies. If the
program stops inside the first clock call, the trace already contains
the clock request. It cannot contain the price request yet. Replacing
each clock label with price or hiding all entries fails even when all
eight returned values are unchanged. `trace_complete` checks all sixteen
events on normal return.

The [original linked execution](direct-kernels.txt) at `f516d06fa`
passed both kernels on 799,496 items. The 17 selected statements
reported no axioms. The later `budget` theorem counts entry into each
of the two read methods on every finite machine path. Even a call
waiting for its reply consumes a unit. The [focused checks](world-evidence.txt)
cover the general argument. [Both kernels](direct-path-kernels.txt) also passed
the linked budget proof at `7ce0528cd` on 799,615 items. All 22
selected statements reported no axioms.

### Passing the measured result back

`deliver` takes the byte and the number of read entries from a returning
machine execution. The [caller](Example.antt) can resume with the decoded
byte. Its proof counter advances once per observed read. `reserved` also
checks that even a partial execution leaves room for one unit of cleanup
in the nine-unit budget. The caller and its token are modeled in AnTT.
Only the service runs in the linked executable. Stack or table exhaustion
does not supply a reply, and the cancellation example applies before
service begins.

## Direct calls in a mixed action table

[DirectAction](DirectAction.antt) embeds a direct computation into a table
that can also contain suspended operations. An entry takes the resolved
receiver, its input state and the history so far. It returns a tagged
reply and the updated state. The caller records the publication. The
entry records the mutation and reply. The theorem works for arbitrary
implementations of the suspended entries and arbitrary receiver types.

`through` proves equality of the value, state and ordered history with
the direct tree. `checked` transfers the original implementation contract
and request bound to the action evaluator. Its conclusion rules out a
cancellation from a direct operation and accounts for every request even
if a reply is ignored. The initial state, operation preconditions, law
for each implementation and the static bound remain explicit premises.

For the eight reads in this example, `action_dispatch` relates every
normally returning machine path at the stated placement to this action
evaluator. The model's counter is the number of actual method entries.
The caller can resume with the observed result and that counter.
`action_prefix` also checks a path that stops inside a method.

[Focused evidence](direct-action-evidence.txt) includes both kernels on
7,251 items and 54 statements without axiom dependencies. All 40 source
and action mutations and seven linked controls failed. The native
verdict preserved the executable. [Both kernels](direct-action-kernels.txt)
checked the linked action result at `a003ae2ae` on 800,198 items. All
31 statements reported no axiom dependencies. For `action_dispatch`,
14,463 of 29,073 supporting items used native answers. This replay
predates the method cursor proofs below.

### Suspended callers

[ActionMixed](ActionMixed.antt) runs the direct body when a caller is
parked. The evaluator supplies the reply, updated state and event log.
The cost is the sum of the fees for operations published in that log.
`project_path` maps each finite execution to the suspension model,
preserving both endpoints and both balances. `reflect_path` constructs
a matching execution for every model path. Under the method contracts,
`verified` bounds the work by the reservation and the reservation by
the cap, even partway through cleanup.

In [Example](Example.antt), polling leaves eight units reserved and
zero spent. Serving the request spends eight. Canceling instead spends
one unit on cleanup and raises the total reserved to nine. The proof
rejects charging for a poll, skipping the cleanup charge, restoring stale
state or erasing the cost of service. Dispatch here is atomic. This
model does not establish how an arbitrary compiled caller stores its
state between instructions.

### Inside a direct method

[DirectSteps](DirectSteps.antt) separates publication, receiver mutation
and reply. A pause after mutation leaves the new state and computed reply
in the cursor. Continuing sends that reply without running the method
again. Each transition shortens the remaining event list, including
zero-price calls. At any cut, the following equations hold.

```text
issued = resolved + outstanding
issued + remaining cost = total cost ≤ reservation
```

`ActionMixed.execute` converts a completed path to the caller's dispatch
step. In the linked eight-read example, `cursor_prefix` recovers a reachable
cursor for every finite machine path. `cursor_meter` proves that its issued
cost equals the number of method entries observed on that same path.
`cursor_return` shows that a modeled caller can resume with the decoded
machine result and exact cost. The poll in that caller is a modeled wait.
The executable only runs the direct service. Its trace hides ghost counter
updates, so there can be more than one compatible cursor at a pause.

`ActionMixed.interrupted` constructs a continuation from any reachable
cursor, appends its steps to the observed prefix and proves a safe resume
under the original reservation. In the native service verdict,
`cursor_continuation` shows that the observed method entries plus the
work left in the source cursor total exactly eight. Machine exhaustion
can prevent this continuation from actually running.

[Both kernels](cursor-kernels.txt) checked the linked cursor proof at
`2539bbac1` on 800,377 items. All 35 selected statements reported no
axiom dependencies. For `cursor_meter`, 14,471 of 29,097 supporting
items used native answers. This replay covers prefix recovery, metering
and the normal return, before the later continuation and byte changes.

### Recovering the call tree

For [values.rt](values.rt) the source requires eight reads and returns
41. [extended.rt](extended.rt) adds a helper, two more quote calls and a
fifth installation. It returns 41 after twelve reads. The modeled caller
derives its reservation and postcondition from the source before row
inference. No trace edits are needed for the second program.

```sh
dir=tests/native_effects/continuations/source
out=$(mktemp -d)
for name in values extended; do
  python3 -B compiler/cli/scoped/check.py --core --native -o "$out/$name" "app=$dir/$name.rt" || exit 1
  python3 -B "$dir/check.py" "$dir/$name.rt" --bundle "$out/$name" --kernels || exit 1
  python3 -B "$dir/direct_link.py" "$out/$name" --source "$dir/$name.rt" \
    --work "$out/replay-$name" --mutations || exit 1
done
```

[AutoService](AutoService.antt.in) searches the linked bodies up to
depth 32 and four loop turns. The verifier replays the proposed calls
and memory operations and checks the result against the original
source. These search limits affect which witnesses can be constructed.
The prefix theorem then covers every machine schedule at the chosen
placement. Cleanup checks every memory block. The observer identifies
clock and price through the specific quote helper and checks their
callee IDs. The all-path proof requires read-only accesses.

[Both kernels](extended-kernels.txt) checked the extended source on
7,257 items with 55 axiom-free claims. The native checks passed on both
clients with unchanged binaries. At `f6b9b7b8b` both kernels also
checked the linked [eight-read](values-linked-kernels.txt) and
[twelve-read](extended-linked-kernels.txt) clients on 800,598 and 800,651
items respectively. Each reported 31 axiom-free statements, including
the recovery of a source continuation after each prefix at the selected
placement.

The [continuation replay](cursor-continuation-kernels.txt) at `7cbc37438`
covers the original eight-read client's continuation from any prefix.
Both kernels checked 800,391 items. The 36 selected statements reported
no axiom dependencies. For `cursor_continuation`, 14,522 of 29,201
supporting items used native answers.

## Stack allocations

The arithmetic client uses stack storage. Two executions can choose
different addresses even when they return the same byte. [ReplayTape](ReplayTape.antt)
extracts the allocation sequence from the checked memory operations.
`realize` constructs an execution with that sequence and the recorded
history. For another schedule, only the allocations made so far must
match. A pause before the first allocation therefore needs no address
assumption. A different address at an allocation falls outside this proof.
[The arithmetic extension](ArithmeticTape.md) handles arbitrary legal
choices and includes reuse of a freed byte.

[RecordedService](RecordedService.antt.in) bounds active steps under
that condition. At any cut the caller can continue from the observed
requests within its reservation. At return it can consume the decoded
reply. The native verdict passed with identical executable bytes.
Eight mutations failed, including an incorrect first allocation at zero.

```sh
dir=tests/native_effects/continuations/source
out=$(mktemp -d)
python3 -B compiler/cli/scoped/check.py --core --native -o "$out/arithmetic" "app=$dir/arithmetic.rt" &&
python3 -B "$dir/direct_link.py" "$out/arithmetic" --source "$dir/arithmetic.rt" \
  --work "$out/recorded" --recorded --mutations --kernels
```

The [linked byte-range replay](byte-linked-kernels.txt) at `ee659da52`
reran the original nested witness after the source reader was extended
to all decimal byte values. Both kernels passed 800,404 items. All 36
selected statements reported no axiom dependencies. For
`cursor_continuation`, 14,526 of 29,205 supporting items used native
answers. This run used the manual call tree.
