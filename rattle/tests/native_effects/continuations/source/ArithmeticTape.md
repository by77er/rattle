# Allocation choices in the arithmetic reader

[The arithmetic client](arithmetic.rt) makes four pairs of reads.
The first result is discarded, but it still costs two requests. Every
normal return must agree on all eight publications and their replies,
and the last price must be 41.

The original [recorded execution](RecordedService.antt.in) checks one
allocation sequence. [ArithmeticTape](ArithmeticTape.antt.in) covers
every legal stack allocation sequence from the same starting world,
including paths that pause before an allocation. The static clock
starts at address 4096 in this world.

Three handler instances occupy one byte each on the stack. The outer
price stays alive throughout. The clock inside `get_sample` dies before
the discount price is installed. The `reuse` witness therefore accepts
addresses 1, 2, 2 in order. Reusing address 1 instead would overwrite
the outer price, and the memory checker refuses that schedule.

[ByteSlot](ByteSlot.antt) tests a proposed allocation against the live
blocks. It finds a fallback for choices with no machine transition.
[Flexible](Flexible.antt) uses that proof at each allocation to preserve
every choice that the actual run could take. The linked program is
replayed with the relocated arguments and addresses. The proof checks
all 18 memory operations, including the loads from the new locations
and the frees.

The `uniform` theorem bounds active steps. Every finite prefix has a
compatible source cursor with an exact budget for the work already
performed and the remainder. On normal return the caller can accept
the answer. The theorem checks stack release immediately before the
halt. Machine stack and table exhaustion remain permitted, and the
bound on active steps does not require scheduler progress. The proof
covers this linked client and the checked source inventory. Other
programs still need their own correspondence evidence.

Run these commands from `rattle/` with the checked core and Linux logic.

```sh
dir=tests/native_effects/continuations/source
out=$(mktemp -d)
python3 -B compiler/cli/scoped/check.py --core --native -o "$out/arithmetic" "app=$dir/arithmetic.rt"
python3 -Bu "$dir/arithmetic_link.py" "$out/arithmetic" --work "$out/all" --mutations
```

The [native evidence](arithmetic-link.txt) records the unchanged binary
and seven rejected controls. Add `--kernels` to recheck the linked
caches separately.
