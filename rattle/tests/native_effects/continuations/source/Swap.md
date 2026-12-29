# Following two mutable receivers through a swap

[The program](../../scoped/forward.rt) increments two counters through
the same trait. Its first pair of calls swaps the handlers. Another call
forwards twice, so the original left handler receives the request again.
The later pair runs outside the swap.

| Call | Receiver | Increment | Reply from 10 and 20 | Reply from 254 and 253 |
| --- | --- | ---: | ---: | ---: |
| First in reverse | Right | 1 | 21 | 254 |
| Second in reverse | Left | 2 | 12 | 255 |
| Double forward in early | Left | 3 | 15 | 255 |
| First in pair | Left | 1 | 16 | 255 |
| Second in pair | Right | 2 | 23 | 255 |
| Double forward in main | Left | 3 | 19 | 255 |

[The saturated client](saturated/forward.rt) makes five consecutive calls
return 255. Comparing replies alone cannot tell which counter was used.
The linked check compares each pointer including its provenance, its
argument and its reply. It also checks the initial stores and every
one-byte write, including writes that leave a counter unchanged.

## What the proof establishes

[SwapText](SwapText.antt) prints both complete units from the two starting
bytes and the computed replies. It fixes the scopes, operands and six
increments. The checked witness requires the twelve emitted operands to
match those scopes. [Routes](../../semantics/src/Routes.antt) proves that
lookup agrees with installing every sibling against the outer dictionary.
[Swap](Swap.antt) composes those choices through the helper calls. For
any initial state, using the actual arguments gives the same replies
and final counters as consulting the source dictionaries.

[CounterThread](CounterThread.antt.in) finds the linked pair helper by
its compiled ID and resolves both calls from its body. The first pair
provides two distinct pointers. The initial stores distinguish the
source order from the reversed order. The proof constructs an execution
and bounds active steps. For each prefix whose allocation choices agree
with that execution, the observed entries and returns are a prefix of
the source signals. A normal return must have the full sequence,
exit status zero and no platform events.

The grammar describes this control flow with byte initializers and the
corresponding success checks. It does not cover arbitrary code in the
handler, branching on other replies or other initial placements. The
write check is for the constructed execution. The schedule theorem
concerns method entry and return. The compiler still supplies the
quoted inputs and linked program.

[Both kernels](swap-kernels.txt) checked 5,554 items with seven
axiom-free statements. Eight changed witnesses failed. Both native
verdicts passed and both binaries matched the ordinary builds.
Each linked run rejected swapped receivers, crossed replies, hidden
entries, aliased receivers, stale state and omitted initial writes.

## Reproduce

From `rattle/` with the development compiler, core and extractor built,

```sh
set -e
dir=tests/native_effects/continuations/source
out=$(mktemp -d)
python3 -B "$dir/swap.py" --kernels --mutations
for client in normal saturated; do
    file="$dir/saturated/forward.rt"
    if [ "$client" = normal ]; then file=tests/native_effects/scoped/forward.rt; fi
    python3 -B compiler/cli/scoped/check.py --core --native -o "$out/$client" "app=$file"
    "$out/$client/checked/app"
    python3 -B "$dir/counter_link.py" "$out/$client" --source "$file" \
        --work "$out/replay-$client" --mutations
done
```

Add `--kernels` to the last command for the larger linked replays.
