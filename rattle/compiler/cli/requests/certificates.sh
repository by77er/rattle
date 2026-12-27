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
    elif [[ $expected ]] && grep -Eq " ${expected}( s| external)? =" "$root/log" && grep -Fq "$diagnostic" "$root/log"; then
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
python3 "$dir/certify.py" --tree --local-link "$tmp/simple/out.ir" "$dir/tests/tree.json" >"$tmp/simple/proofs/TreeBudget.antt"
echo 'pub mod TreeBudget' >>"$tmp/simple/proofs/Lib.antt"
# Confirm the test witness actually resolves both methods in the local
# program. An upper bound alone could also hold for a failed lookup.
peek=$(awk -F '\t' '$1 == "impl" && $3 == "retry::Channel::peek" {print $2}' "$tmp/simple/out.ir")
send=$(awk -F '\t' '$1 == "impl" && $3 == "retry::Channel::send" {print $2}' "$tmp/simple/out.ir")
[[ $peek =~ ^[0-9]+$ && $send =~ ^[0-9]+$ && $peek != "$send" ]]
witness=$(awk -F '\t' '$1 == "local_impl" && $3 == "retry::impl-Channel-for-Fixed" {print $2}' "$tmp/simple/out.ir")
trait=$(awk -F '\t' '$1 == "op" && $2 == "retry::Channel::send" {print $3}' "$tmp/simple/out.ir")
cat >>"$tmp/simple/proofs/TreeBudget.antt" <<EOF_PROOF

pub resolves_peek : (t : Target) (cfg : CompilationConfig) →
    method_of (local_program t cfg).declarations (witness_of $witness no_args) $trait 0 []
        ≡ some (record { id = $peek; generic_args = [] })
resolves_peek t cfg = refl

pub resolves_send : (t : Target) (cfg : CompilationConfig) →
    method_of (local_program t cfg).declarations (witness_of $witness no_args) $trait 1 []
        ≡ some (record { id = $send; generic_args = [] })
resolves_send t cfg = refl
EOF_PROOF
check simple ''
# Reuse the original proof text with changed MIR.
for case in duplicate absent smaller stale tighter forged tight_tree extra_tree unsupported_tree tight_send tight_read changed_helper swapped bad_meter; do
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
# The scalar retry proof succeeds, but this tree needs a numeric invariant.
cat >>"$tmp/unsupported_tree/proofs/TreeBudget.antt" <<'EOF_PROOF'

pub retry_tree : FunctionLimit src.retry 100
retry_tree = prove_function src.retry 100 grind
EOF_PROOF
check unsupported_tree retry_tree
# Same root, same callee signatures, different operation budgets.
sed -i '/^\(pub \)\?send_tree /s/src.repeat_delivery 2/src.repeat_delivery 1/' "$tmp/tight_send/proofs/TreeBudget.antt"
sed -i '/^\(pub \)\?read_tree /s/src.repeat_delivery 4/src.repeat_delivery 3/' "$tmp/tight_read/proofs/TreeBudget.antt"
check tight_send send_tree
check tight_read read_tree
# Changing only a leaf invalidates the shared helper proof.
sed -i 's/let _a = c.peek()/let _a = c.send()/' "$tmp/changed_helper/src/main.rt"
check changed_helper send_bodies_checked
# Exchange the two concrete method IDs only in the read price map.
# The generic proof still checks. The finite implementation table must fail.
sed -i "/^read_rates external =/,/^}/ {s/$peek/SWAP/g;s/$send/$peek/g;s/SWAP/$send/g;}" "$tmp/swapped/proofs/TreeBudget.antt"
check swapped read_prices
# The machine preservation proof must depend on the actual cost update.
sed -i '/^  cost_step d (calls /s/= charge_call d i/= suc (charge_call d i)/' "$tmp/bad_meter/proofs/TreeBudget.antt"
check bad_meter 'advance n d .* live' 'expected type `Account'
mkdir -p "$tmp/quiet"/{src,proofs}
cat >"$tmp/quiet/src/main.rt" <<'RT'
pub trait Poll {
    fn poll(&self);
}

pub fn spin<P: Poll>(p: &P, wait: bool) {
    while wait {
        let _value = wait;
    }
}
RT
cp tests/native_effects/retry/proofs/Lib.antt "$tmp/quiet/proofs/"
echo 'pub mod TreeBudget' >>"$tmp/quiet/proofs/Lib.antt"
echo '{"spin":{"root":"retry::spin","operation":"*","maximum":0}}' >"$tmp/spin.json"
bazel-bin/compiler/cli/requests/requests mir "${common[@]}" "${interfaces[@]}" \
    --output "$tmp/spin.ir" "$tmp/quiet/src/main.rt"
python3 "$dir/certify.py" --tree "$tmp/spin.ir" "$tmp/spin.json" >"$tmp/quiet/proofs/TreeBudget.antt"
check quiet ''
cp -r "$tmp/quiet" "$tmp/polling"
sed -i 's/let _value = wait;/p.poll();/' "$tmp/polling/src/main.rt"
check polling spin_tree

# The general loop and scheduler lemmas are checked with explicit witnesses.
cp -r "$tmp/quiet" "$tmp/invariants"
proof="$tmp/invariants/proofs/TreeBudget.antt"
cat "$dir/tests/Counted.antt.in" "$dir/tests/Concurrent.antt.in" >>"$proof"
check invariants ''
cp -r "$tmp/invariants" "$tmp/no_decrement"
sed -i '/^-- One request per iteration/,$s/(inl k)/(inl (suc k))/g' "$tmp/no_decrement/proofs/TreeBudget.antt"
check no_decrement 'reply_ok false .*'
cp -r "$tmp/invariants" "$tmp/double_spend"
sed -i 's/starting : Credit fork_point 2/starting : Credit fork_point 1/;s/pending_job 1, /pending_job 0, /;s/steps 2 (2, 0, grind, starting/steps 1 (1, 0, grind, starting/' "$tmp/double_spend/proofs/TreeBudget.antt"
check double_spend 'fork_closed _ _ starting' '1 + 1 ≤ 1'
cp -r "$tmp/invariants" "$tmp/small_fork"
sed -i 's/asymmetric 4 20 asymmetric 4/asymmetric 3 20 asymmetric 3/' "$tmp/small_fork/proofs/TreeBudget.antt"
check small_fork choose_asymmetric "found no value"

source "$dir/tests/loops.sh"
source "$dir/tests/threads.sh"

# Returning a field of an owned input drops the remaining hash map.
# Mirrors compiler/types/src/interner.rt without rebuilding the compiler.
mkdir -p "$tmp/projection"/{src,proofs}
cp tests/native_effects/retry/proofs/Lib.antt "$tmp/projection/proofs/"
cat >"$tmp/projection/src/main.rt" <<'RT'
use std::collections::HashMap;

#[derive(Drop)]
pub struct Index {
    pub count: u64,
    pub others: HashMap<u32, u64>,
}

impl Index {
    pub fn finish(self) -> u64
        ensures { result ≡ self.count }
    {
        self.count
    }
}
RT
check projection ''
cp -r "$tmp/projection" "$tmp/quiet_projection"
sed -i '/pub fn finish/a\        effects {}' "$tmp/quiet_projection/src/main.rt"
if build/effects theorem "${common[@]}" "${mode[@]}" --untracked "${logic[@]}" \
    "${interfaces[@]}" "${contracts[@]}" --antt "Lib.antt=$tmp/quiet_projection/proofs/Lib.antt" \
    --output "$tmp/quiet_projection/out.theorem" "$tmp/quiet_projection/src/main.rt" >"$tmp/quiet_projection/log" 2>&1; then
    echo "Unexpected acceptance of an empty limit on a hash map drop"
    exit 1
fi
grep -Fq 'drop-self-others-allowed' "$tmp/quiet_projection/log" || { cat "$tmp/quiet_projection/log"; exit 1; }
echo "PASS explicit empty limit rejected for hash map drop"
