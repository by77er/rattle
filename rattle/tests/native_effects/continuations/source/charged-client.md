# Charging a request before dispatch

The [provider](charged.rt) increments a caller-owned byte for each
`Input.read`. Its parser adds one to the reply. The [client](counted.rt)
installs a handler returning 41 and starts with zero calls. It returns
success only if the parser produced 42 and the counter is one.

A final counter of one alone leaves room for an error. The handler
could have run before the counter changed. In the checked execution
the order is observable.

| Event | Counter |
| --- | ---: |
| Initialize the byte | 0 |
| Reader loads the byte | 0 |
| Reader stores the increment | 1 |
| Enter the adapter | 1 |
| Caller loads the byte | 1 |
| Release the counter block | |

[Counter](Counter.antt) projects every byte-wide allocation, read, write
and free, together with every entry to the adapter. The expected history
names the same block and provenance throughout. The source interpreter
supplies the expected count and the typed reply. The comparison also
checks the parser's return and the program's exit status.

## From a proposed trace to a proof

The [driver](charged_link.py) checks both complete source files against
the emitted units. It connects their operation and helper sites to
quoted typed bodies and looks up those bodies in the linked program.
[Auto](Auto.antt) searches the linked functions for a candidate execution
using space for twelve nested calls and a new address every 4,096 bytes.
A failed search yields no certificate. These search settings place no
limits on the language.

[Closure](Closure.antt) checks every call edge, callee environment,
argument, return and continuation against Rattle's denotation.
[AutoWorld](AutoWorld.antt) independently reconstructs the memory
responses with the machine's memory and history operations. The two
proofs use the same event list. Together they establish a terminating
execution from machine initialization. The output executable must equal
the original byte for byte.

## Reproduction

From `rattle/`, with the compiler, core, typed extractor and kernel
checker configured as in the [source checks](README.md#reproduction),
run the following commands.

```sh
dir=tests/native_effects/continuations
out=$(mktemp -d)
bash "$dir/local/fixtures.sh" "$out/charged" charged
python3 -B "$dir/source/charged_link.py" "$out/charged" \
    --work "$out/proof" --mutations --kernels
```

The negative checks keep the linked program fixed. They propose a
delayed write, two writes, an omitted write, a total of two and a
missing dispatch. Five more claims move the request after its reply,
duplicate it, change the handler depth, omit the reply or replace 41
with 42. Two further checks propose the other branch's counter read
pattern and the wrong exit status.

## The two short-circuit paths

The reply is a byte. When the parser returns anything other than 42,
the pattern match in `main` skips its guard. The increment still has to
happen before dispatch. Only the last counter read disappears.

| Handler reply | Parser result | Exit | Memory operations |
| ---: | ---: | ---: | ---: |
| 0 | 1 | 1 | 16 |
| 41 | 42 | 0 | 17 |
| 255 | 256 | 1 | 16 |

The boundary cases produced identical optimized binaries with SHA-256
`9249a4137b3153daa4c0ab0c397e6a43495f5d12f9e949de4f75e76c747b20a9`.
The checker rejected the client with reply zero against the theorem
for 255. Reproduce this check with the following commands.

```sh
for byte in 0 255
do
    bash "$dir/local/fixtures.sh" "$out/$byte" charged "$byte"
done
cmp "$out/0/handled" "$out/255/handled"
python3 -B "$dir/source/charged_link.py" "$out/255" --work "$out/max"
python3 -B "$dir/source/charged_link.py" "$out/0" --work "$out/min" \
    --against "$out/255" --mutations
```

## All schedules

[Rebase](Rebase.antt) proposes new arguments, payloads and pointers
for arbitrary addresses. The [linked proof](ChargedThread.antt.in)
rechecks all eight call frames with those arguments. It checks the
[16 or 17 memory operations](charged-memory.md) in order against the same
addresses, including the counter update before the arm pointer load.

Every legal initial state is the same. The proof extracts allocation
choices from each run. Every finite prefix stays within one request.
Every normal return agrees with the source on the handler reply, parser
result and exit status. No live stack blocks remain at the final return
node. The number of non-pause steps is bounded independently of these
choices. The machine can still exhaust stack or table space or pause
forever. On every returning schedule, `every_update` checks the same
ordered byte accesses and dispatch against the addresses actually
chosen by the machine. This rules out a late or duplicate write even
when the final byte and the reply would still agree.
`updates_prefix` checks the observed part of that timeline even when
the computation pauses or runs out of stack or table space.

[ReadProtocol](ReadProtocol.antt) uses the shared [protocol](Protocol.antt)
to keep the invocation stack as it reads the
machine history. Entering the adapter publishes the request. Returning
from a helper inside it leaves the request pending. Only the adapter's
own return supplies the reply. `trace_prefix` checks this order on
unfinished paths and `trace_complete` requires the entire source trace
on normal return.

The compiler accepted the combined proof. For reply 41, the original
executable and the executable built with the extra proof have
SHA-256 `afdea6deb14e9207c0dbd8ae61e5f25bb4d1ef146f7fe2eed2629cd8d02ea002`.
[Both kernels](charged-protocol-kernels.txt) checked the linked protocol
at `11f6ebd4b` on 801,217 items. No files contained only statements.
All 38 selected statements reported no axiom dependencies. For
`trace_prefix`, 14,200 of 28,442 supporting items used native answers.
The [combined theorem](charged-kernels.txt) at `90683b2bd` passed
both kernels on 801,330 items. All 42 selected statements reported
no axiom dependencies. For `preservation`, 14,343 of 28,678 supporting
items used native answers. The replay includes the allocation family
and proof for all legal starts. It predates the separate typed history
and one-shot action checks. The source
grammar here admits a single charged read with an immediate reply.
This example has no cancellation, retry or forwarding.

## What a pending request costs

`outstanding` splits the source trace at the current machine step.
The number of adapter entries already observed plus the requests in
the remaining trace equals the source count. Immediately after entry
the suffix still contains the reply, which costs zero. On normal return
`spent` checks the exact count. Both checks use the same adapter
selection as the ordered trace.

## Recovering the result from calls

[ReadPath](ReadPath.antt) follows actual parser and adapter invocations
and their matching returns. It checks the byte reply and the incremented
word, including results later discarded. The decoder takes no predicted
answer as input. `all_actions` checks the recovered result, counter
timeline and total charge on the same normally returning path for every
legal start. It uses the [one-shot theorem](OneShot.md) to recover the
source answer and ordered events.

The new native checks passed for replies 41 and 255, with unchanged
executables. For 255 the checker rejected the stale reply-0 client
despite identical executable bytes. On the 41 client it rejected the
previous twelve mutations and three additional ones that dropped the
adapter, changed the parsed word or changed the reply byte.
[Both kernels](charged-action-kernels.txt) checked the reply-41 proof
at `aa5e6f692` on 801,639 items with 48 axiom-free statements. For
`all_actions`, 14,265 of 28,622 supporting items used native answers.
