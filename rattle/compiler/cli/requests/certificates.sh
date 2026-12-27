#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run in rattle/ with matching native interfaces and contracts.
set -euo pipefail
dir=compiler/cli/requests
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mapfile -t logic <"${RATTLE_LOGIC_ARGS:-$dir/tests/logic.args}"
common=(--crate-name retry --threads 2 --library-crates core,os,access,global,alloc,heap,std)
interfaces=()
contracts=()
for n in core os access global alloc heap std; do
    base=bazel-bin/library/$n/$n
    interfaces+=(--interface "$base.rti" --codegen-interface "$base.rtc")
    contracts+=(--contracts "$base.contracts")
done
check() {
    local name=$1 expected=$2 diagnostic=${3:-goal fails}
    local root="$tmp/$name"
    local proofs=()
    for f in "$root"/proofs/*.antt; do proofs+=(--antt "${f##*/}=$f"); done
    if build/effects theorem "${common[@]}" "${mode[@]}" --untracked "${logic[@]}" \
        "${interfaces[@]}" "${contracts[@]}" "${proofs[@]}" --output "$root/out.theorem" "$root/src/main.rt" >"$root/log" 2>&1; then
        if [[ $expected ]]; then echo "Unexpected acceptance of $name"; exit 1; fi
        build/effects typing "${common[@]}" "${mode[@]}" "${logic[@]}" "${contracts[@]}" \
            --output "$root/out.typing" "$root/out.theorem"
        echo "PASS $name theorem and typing"
    elif [[ $expected ]] && grep -Eq " ${expected}( s)? =" "$root/log" && grep -Fq "$diagnostic" "$root/log"; then
        echo "PASS $name rejected at ${expected}"
    else
        cat "$root/log"; exit 1
    fi
}
attach() {
    local name=$1 rules=$2
    local root="$tmp/$name"
    bazel-bin/compiler/cli/requests/requests mir "${common[@]}" "${interfaces[@]}" \
        --output "$root/out.ir" "$root/src/main.rt"
    python3 "$dir/certify.py" "$root/out.ir" "$rules" >"$root/proofs/Budget.antt"
    echo 'pub mod Budget' >>"$root/proofs/Lib.antt"
}
mode=()
cp -r tests/native_effects/retry "$tmp/original"
attach original "$dir/tests/retry.json"
check original ''
mode=(--sliced)
mkdir -p "$tmp/simple"/{src,proofs}
cp "$dir/tests/counter_free.rt" "$tmp/simple/src/main.rt"
cp "$dir/tests/Invariants.antt" "$tmp/simple/proofs/"
cp tests/native_effects/retry/proofs/Lib.antt "$tmp/simple/proofs/"
cp -r "$tmp/simple" "$tmp/control"
sed -i '/let success =/i\        let _extra = a.attempt();' "$tmp/control/src/main.rt"
check control ''
attach simple "$dir/tests/bounds.json"
python3 "$dir/certify.py" --tree "$tmp/simple/out.ir" "$dir/tests/tree.json" >"$tmp/simple/proofs/TreeBudget.antt"
echo 'pub mod TreeBudget' >>"$tmp/simple/proofs/Lib.antt"
check simple ''
# Reuse the original proof text with changed MIR.
for case in duplicate absent smaller stale tighter forged tight_tree extra_tree unsupported_tree; do
    mkdir "$tmp/$case"
    cp -r "$tmp/simple"/{src,proofs} "$tmp/$case/"
done
cp "$tmp/control/src/main.rt" "$tmp/duplicate/src/main.rt"
sed -i 's/else { right.attempt() }/else { false }/' "$tmp/absent/src/main.rt"
sed -i '/^from Prim.Native.Nat use/s/$/, ◌-◌/; /^\(pub \)\?retry_budget /s/\.body (s 1)/.body (s 1 - 1)/g' "$tmp/smaller/proofs/Budget.antt"
check duplicate retry_budget
check absent once_budget
check smaller retry_budget
# A stale summary must be checked against the changed helper body.
sed -i '/^fn helper/s/{ a.attempt() }/{ let _extra = a.attempt(); a.attempt() }/' "$tmp/stale/src/main.rt"
check stale "quiet_helper_[0-9]+_valid"
# Regenerate the same program with an insufficient budget for two calls.
sed 's/"maximum": 2/"maximum": 1/' "$dir/tests/bounds.json" >"$tmp/tighter.json"
python3 "$dir/certify.py" "$tmp/simple/out.ir" "$tmp/tighter.json" >"$tmp/tighter/proofs/Budget.antt"
check tighter twice_budget
# Keep the checked summaries and the two-call certificate intact. The
# expanded theorem cannot claim a tighter bound using the same evidence.
sed -i '/^pub twice_expanded :/s/n ≤ 2/n ≤ 1/' "$tmp/forged/proofs/Budget.antt"
check forged twice_expanded "expected type"
# These bounds mention RattleDenotation.run_function itself. Try both a
# tighter claim and a changed memory-guarded function with an extra call.
sed -i '/^\(pub \)\?twice_tree /s/src.twice 2/src.twice 1/' "$tmp/tight_tree/proofs/TreeBudget.antt"
check tight_tree twice_tree
sed -i '/\*enabled = false;/a\        let _unused = a.attempt();' "$tmp/extra_tree/src/main.rt"
check extra_tree gated_tree
# The scalar retry proof succeeds, but a loop has no tree rule yet.
cat >>"$tmp/unsupported_tree/proofs/TreeBudget.antt" <<'EOF_PROOF'

pub retry_tree : FunctionLimit src.retry 100
retry_tree = prove_function src.retry 100 grind
EOF_PROOF
check unsupported_tree retry_tree
