#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run from rattle/. Keep the scoped source, the proposed bounds and proof inputs together.
set -euo pipefail
root=tests/native_effects/checkout
dir=compiler/cli/requests
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
case ${1:-} in
    ""|--native) ;;
    *) echo 'usage: bash tests/native_effects/checkout/check.sh [--native]' >&2; exit 2 ;;
esac
mapfile -t logic <"$dir/tests/logic.args"
common=(--threads 1 --crate-name checkout --library-crates core)
base=bazel-bin/library/core/core
view=(--interface "$base.rti" --codegen-interface "$base.rtc")
below=(--contracts "$base.contracts")
sed '2a pub mod Budget' "$root/proofs/Lib.antt" > "$tmp/Lib.antt"

lower() {
    python3 -B compiler/cli/scoped/lower.py --infer-allowances --crate checkout "$1" -o "$tmp/main.rt"
}

attach() {
    bazel-bin/compiler/cli/requests/requests mir "${common[@]}" "${view[@]}" \
        --output "$tmp/input.ir" "$tmp/main.rt"
    python3 -B "$dir/certify.py" "$tmp/input.ir" "$root/bounds.json" > "$tmp/Budget.antt"
    for op in clock authorize audit save; do
        grep -q "^pub ${op}_expanded " "$tmp/Budget.antt"
    done
}

prove() {
    local dest=$1
    shift
    build/effects theorem "${common[@]}" "${logic[@]}" "${view[@]}" "${below[@]}" \
        --untracked --output "$tmp/$dest.theorem" "$@" "$tmp/main.rt"
}

budgets=(--antt "Lib.antt=$tmp/Lib.antt" --antt "Budget.antt=$tmp/Budget.antt")
plain=(--antt "Lib.antt=$root/proofs/Lib.antt")
source_file=$root/src/main.rt
lower "$source_file"
attach
prove original "${budgets[@]}"
build/effects typing "${common[@]}" "${logic[@]}" "${below[@]}" --output "$tmp/checkout.typing" "$tmp/original.theorem"
echo "PASS checkout theorem, four composed request bounds and typing"

if [[ ${1:-} == --native ]]; then
    audit=(python3 -B compiler/cli/scoped/check.py --infer-allowances)
    "${audit[@]}" --core --policy "$root/deterministic.json" checkout="$source_file" -o "$tmp/first"
    python3 -B tests/native_effects/semantics/route.py --existential "$tmp/first" checkout="$source_file"
    "$tmp/first/checked/app"
    echo "PASS deterministic native policy for all four operations"
fi

mutate() {
    sed "$1" "$source_file" > "$tmp/change.rt"
    if cmp -s "$source_file" "$tmp/change.rt"; then
        echo "Mutation no longer applies: $1" >&2
        exit 1
    fi
    lower "$tmp/change.rt"
}

reject() {
    local title=$1 expected=$2
    shift 2
    if prove "$title" "$@" >"$tmp/log" 2>&1 || ! grep -Fq "$expected" "$tmp/log"; then
        echo "Unexpected result for $title" >&2
        cat "$tmp/log" >&2
        exit 1
    fi
    echo "PASS rejected $title"
}

mutate 's/amount > journal.paid - journal.refunded/amount > journal.paid/'
reject refund_against_original 'error: `refund` has goals' "${plain[@]}"
mutate 's/journal.paid = order.amount;/journal.paid = 0;/'
reject wrong_amount 'error: `impl-Payment-for-Sandbox-authorize` has goals' "${plain[@]}"
mutate '/^    let approval = perform Payment.authorize/a\    let _duplicate = perform Payment.authorize(reserved, now, journal);'
reject double_authorize 'may have been moved' "${plain[@]}"
mutate '/^    if !refund(.*20)/i\    let _duplicate = journal;'
reject duplicate_journal 'may have been moved' "${plain[@]}"
mutate '/^    perform Storage.save/i\    let _again = perform Storage.save(approval, journal);'
reject double_save 'may have been moved' "${plain[@]}"
mutate 's/if now > order.deadline || cancel/if cancel/'
reject bypass_deadline 'goal settle-requires' "${plain[@]}"
mutate 's/if now > order.deadline || cancel/if now > order.deadline/'
reject bypass_cancel 'goal returns-clause-unnamed-3' "${plain[@]}"
mutate '/release(reserved, journal);/d'
reject missing_release "can't be dropped" "${plain[@]}"
mutate '/let approval = perform Payment.authorize/i\    let _early = perform Storage.save(Approval { id: 0, amount: 0 }, journal);'
reject early_save 'goal save-_early-requires' "${plain[@]}"

# An extra silent observation satisfies every state postcondition.
mutate '/let logged = perform Log.approved/a\    let _second = perform Log.approved(\&approval);'
# Each mutable call now sees part of the handler's original loan.
sed -e 's/settle-approved-logged-allowed-goal,/settle-approved-logged-allowed-goal, settle-approved-_second-allowed-goal,/' \
    -e '/Log.approved-allows/s/k.args.rattle_scope_arg0/(record { old = k.args.rattle_scope_arg0.old; new = k.borrow-approved.new })/' \
    "$root/proofs/Lib.antt" > "$tmp/repeated.antt"
sed -n '/^pub settle-approved-logged-allowed /,/^$/p' "$root/proofs/Lib.antt" |
    sed -e 's/approved-logged/approved-_second/g' \
        -e '/Log.approved-allows/s/k.args.rattle_scope_arg0/(record { old = k.borrow-approved.new; new = k.args.rattle_scope_arg0.new })/' \
    >> "$tmp/repeated.antt"
prove repeated --antt "Lib.antt=$tmp/repeated.antt"
attach
sed '2a pub mod Budget' "$tmp/repeated.antt" > "$tmp/limited.antt"
reject repeated_audit 'audit_budget' --antt "Lib.antt=$tmp/limited.antt" --antt "Budget.antt=$tmp/Budget.antt"

if [[ ${1:-} == --native ]]; then
    mkdir -p "$tmp/second"/{src,proofs}
    cp "$tmp/change.rt" "$tmp/second/src/main.rt"
    cp "$tmp/repeated.antt" "$tmp/second/proofs/Lib.antt"
    if "${audit[@]}" --core --policy "$root/deterministic.json" checkout="$tmp/second/src/main.rt" \
            -o "$tmp/denied" >"$tmp/denied.log" 2>&1 ||
        [[ -e $tmp/denied ]] || ! grep -F 'rule2_rates' "$tmp/denied.log" | grep -Fq 'cost ≤ 1'; then
        tail -c 1200 "$tmp/denied.log" >&2
        exit 1
    fi
    sed 's/"checkout::Log::approved": 1/"checkout::Log::approved": 2/' \
        "$root/deterministic.json" >"$tmp/twice.json"
    "${audit[@]}" --core --policy "$tmp/twice.json" checkout="$tmp/second/src/main.rt" -o "$tmp/twice"
    python3 -B tests/native_effects/semantics/route.py --existential "$tmp/twice" checkout="$tmp/second/src/main.rt"
    "$tmp/twice/checked/app"
    cmp "$tmp/first/checked/app" "$tmp/twice/checked/app"
    echo "PASS duplicate silent request required two credits for the identical binary"
fi

# Exercise the same checkout in a Linux adapter. Only the outer boundary may
# write an audit record. Its nested Log binding overrides the silent default.
common=(--threads 1 --crate-name checkout --library-crates core,os,access,global,alloc,heap,std)
for name in os access global alloc heap std; do
    path=bazel-bin/library/$name/$name
    view+=(--interface "$path.rti" --codegen-interface "$path.rtc")
    below+=(--contracts "$path.contracts")
done
{
    sed 's/fn main()/fn deterministic()/' "$source_file"
    cat "$root/src/production.rt"
} > "$tmp/linux.rt"
lower "$tmp/linux.rt"
attach
prove linux "${budgets[@]}"
build/effects typing "${common[@]}" "${logic[@]}" "${below[@]}" --output "$tmp/linux.typing" "$tmp/linux.theorem"
echo "PASS Linux adapter, nested audit handler and typing"

if [[ ${1:-} == --native ]]; then
    mkdir -p "$tmp/adapter"/{src,proofs}
    cp "$tmp/linux.rt" "$tmp/adapter/src/main.rt"
    cp "$root/proofs/Lib.antt" "$tmp/adapter/proofs/Lib.antt"
    "${audit[@]}" --policy "$root/production.json" checkout="$tmp/adapter/src/main.rt" -o "$tmp/production"
    "$tmp/production/checked/app" >"$tmp/stdout" 2>"$tmp/stderr"
    [[ ! -s "$tmp/stdout" ]]
    printf '*' | cmp - "$tmp/stderr"
    echo "PASS Linux executable emitted order 42 on descriptor 2"
fi

source_file=$tmp/linux.rt
mutate 's/std::io::write(2,/std::io::write(1,/'
reject wrong_descriptor 'goal write-allowed' "${plain[@]}"
