# Stack memory for a metered call

[ChargedWorld](ChargedWorld.antt) describes a request counter stored
in a byte of stack memory. The handler reads zero and stores one.
The client compares the parser result with 42 before testing the
counter. When the reply is 41, the parser returns 42 and the client
reads one. Every other reply skips this last read. Both branches
must pass the machine's alignment, provenance, lifetime and memory
history checks.

| Operation numbers | Expected activity |
| --- | --- |
| 1–2 | Allocate the byte and store zero. |
| 3–8 | Install the arm, action and wrapper in three more stack blocks. |
| 9 | Read the action pointer from the wrapper. |
| 10–11 | Read the byte and write one. |
| 12 | Read the arm pointer from the action. |
| 13–15 | Free the wrapper, action and arm. |
| 16–17 if the result is 42 | Read the byte again and free it. |
| 16 otherwise | Free the byte. |

The storage proof accepts any legal placement of these four blocks.
In particular, the action and wrapper cannot overlap the counter.
[ChargedTape](ChargedTape.antt) extracts the allocator choices of a
machine run. It permits a substitute address only if the original
choice has no transition. The witness includes a proof that all four
blocks are dead and no thread-local cleanup is pending when this
script ends. The final memory is identical on both paths. The
access history distinguishes them, with 17 entries on a match
and 16 on a mismatch.

The standalone [kernel evidence](charged-memory.txt) covers this
two memory scripts and the conditional bound on active machine steps.
Applying that bound to a particular client requires its thread
proof for every legal placement. Memory alone cannot establish that
a publication occurred. The short path still incurs its request
charge even though the client never reads the updated byte.

Run from this directory with the independent checker selected by
`ANTT_CORE` if it is outside the default build tree.

```sh
python3 -B nested_memory.py --charged --kernels --mutations
```
