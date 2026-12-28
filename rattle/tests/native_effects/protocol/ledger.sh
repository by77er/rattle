#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run in rattle/ with std built by the matching compiler.
set -euo pipefail
root=tests/native_effects/history
rattle=${RATTLE:-build/effects}
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mapfile -t logic <"${RATTLE_LOGIC_ARGS:-compiler/cli/requests/tests/logic.args}"
common=(--threads 1 --crate-name history --library-crates core,os,access,global,alloc,heap,std)
interfaces=()
contracts=()
for name in core os access global alloc heap std; do
    base=bazel-bin/library/$name/$name
    interfaces+=(--interface "$base.rti" --codegen-interface "$base.rtc")
    contracts+=(--contracts "$base.contracts")
done
proofs=()
for f in "$root"/proofs/*.antt; do proofs+=(--antt "${f##*/}=$f"); done
for f in "$root"/specs/*.antt; do proofs+=(--spec "${f##*/}=$f"); done

theorem() {
    "$rattle" theorem "${common[@]}" --untracked --output "$tmp/$1.theorem" \
        "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" "${proofs[@]}" "$2"
}
src=tests/native_effects/protocol/ledger.rt

assemble() {
    python3 -B compiler/cli/scoped/lower.py "$1" -o "$tmp/lowered.rt"
    cat "$root/src/lib.rt" "$tmp/lowered.rt" >"$tmp/lib.rt"
}

cp "$root/src/counters.rt" "$tmp/"
assemble "$src"
theorem ledger "$tmp/lib.rt"
echo "PASS ledger theorem"
"$rattle" typing "${common[@]}" --output "$tmp/ledger.typing" "${logic[@]}" "${contracts[@]}" "$tmp/ledger.theorem"
echo "PASS ledger typing"
theorems=()
for name in core os access global alloc heap std; do
    theorems+=("bazel-bin/library/$name/$name.theorem")
done
host=("${logic[@]}")
host[1]=bazel-bin/bazel/linux_logic.hashes
host=("${host[@]:0:${#logic[@]}-2}" --logic RattleLinuxHost=logic/linux/host/src
       --checked-logic bazel-bin/bazel/checked_linux_logic)
"$rattle" verdict --threads 1 --crate-name history --output "$tmp/ledger" "${host[@]}" \
    "${theorems[@]}" "$tmp/ledger.theorem"
[[ ! -e $tmp/ledger.axioms ]]
echo "PASS ledger native verdict"
for _ in {1..20}; do
    timeout 15 "$tmp/ledger"
done
echo "PASS ledger 20 executions"

reject() {
    local name=$1 edit=$2 diagnostic=$3
    sed "$edit" "$src" >"$tmp/$name.rt"
    assemble "$tmp/$name.rt"
    if cmp -s "$src" "$tmp/$name.rt" || theorem "$name" "$tmp/lib.rt" >"$tmp/$name.log" 2>&1 ||
        ! grep -Fq "$diagnostic" "$tmp/$name.log"; then
        echo "Unexpected result for $name" >&2
        grep -E '^error|^    goal' "$tmp/$name.log" | head -10 >&2
        exit 1
    fi
    echo "PASS rejected $name"
}

reject duplicate 's/((1, 0), (2, 3))/((1, 0), (1, 3))/' 'impl-Admission-for-Fixed-tickets'
reject reversed 's/((1, 0), (2, 3))/((0, 1), (2, 3))/' 'impl-Admission-for-Fixed-tickets'
reject fourth 's/if ticket == 0 { return 0; }/if ticket == 5 { return 0; }/' 'impl-Refund-for-Local-credit'
reject bad_prefix 's/included(a, x, cut)/included(b, x, cut)/' 'goal returns-clause-unnamed-3'
reject non_interleaved 's/result.1 ≡ first + first ⊎ result.1 ≡ first + second/result.1 ≡ first + second/' 'goal returns-clause-unnamed-4'
reject repeated 's/step(d, second/step(b, second/' 'goal step-w-requires'
