# Stack memory for a metered call

[ChargedWorld](ChargedWorld.antt) describes a request counter stored
in a byte of stack memory. The client must read it twice. The first
read sees zero, and the last read sees one. Keeping the value in the
script is insufficient. Each access must succeed under the machine's
alignment, provenance, lifetime and memory history checks.

| Operation numbers | Expected activity |
| --- | --- |
| 1–2 | Allocate the byte and store zero. |
| 3–8 | Install the arm, action and wrapper in three more stack blocks. |
| 9 | Read the action pointer from the wrapper. |
| 10–11 | Read the byte and write one. |
| 12 | Read the arm pointer from the action. |
| 13–15 | Free the wrapper, action and arm. |
| 16–17 | Read the byte again and free it. |

The storage proof accepts any legal placement of these four blocks.
In particular, the action and wrapper cannot overlap the counter.
[ChargedTape](ChargedTape.antt) extracts the allocator choices of a
machine run. It permits a substitute address only if the original
choice has no transition. The witness includes a proof that all four
blocks are dead and no thread-local cleanup is pending when this
script ends.

The standalone [kernel evidence](charged-memory.txt) covers this
memory script and the conditional bound on active machine steps.
Applying that bound to a particular client requires its thread
proof for every legal placement. Memory alone cannot establish that
a publication occurred between the two reads.

Run from this directory with the independent checker selected by
`ANTT_CORE` if it is outside the default build tree.

```sh
python3 -B nested_memory.py --charged --kernels --mutations
```
