#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run at the Rattle root against a matching compiler and std build.
set -euo pipefail
root=tests/native_effects/credits
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mapfile -t logic <"${RATTLE_LOGIC_ARGS:?supply logic arguments for std}"
common=(--sliced --threads 1 --crate-name credits --library-crates core,os,access,global,alloc,heap,std)
interfaces=()
contracts=()
for name in core os access global alloc heap std; do
    base=bazel-bin/library/$name/$name
    interfaces+=(--interface "$base.rti" --codegen-interface "$base.rtc")
    contracts+=(--contracts "$base.contracts")
done
source_file=$root/src/lib.rt
theorem() {
    "$RATTLE" theorem "${common[@]}" --untracked --output "$tmp/$1.theorem" \
        "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" --antt "Lib.antt=$root/proofs/Lib.antt" "$2"
}
reject() {
    local label=$1 expected=$2 edit=$3
    sed "$edit" "$source_file" >"$tmp/lib.rt"
    if cmp -s "$source_file" "$tmp/lib.rt"; then
        echo "mutation no longer applies for $label" >&2
        exit 1
    fi
    if theorem "$label" "$tmp/lib.rt" >"$tmp/log" 2>&1; then
        echo "unexpected success for $label" >&2
        exit 1
    elif ! grep -Fq "$expected" "$tmp/log"; then
        cat "$tmp/log" >&2
        exit 1
    fi
    echo "PASS rejected $label"
}

theorem baseline "$source_file"
"$RATTLE" typing "${common[@]}" --output "$tmp/out.typing" \
    "${logic[@]}" "${contracts[@]}" "$tmp/baseline.theorem"
echo "PASS shared credit theorem and typing"

reject double-dispatch 'may have been moved' \
    's/Some(permit) => permit.dispatch(echo),/Some(permit) => { permit.dispatch(echo); permit.dispatch(echo) },/'
reject lost-permit "can't be dropped" 's/Some(permit) => permit.dispatch(echo),/Some(permit) => 0,/'
reject dispatch-before-unlock 'has no method `dispatch`' '/let held = Locked::reserve(self.lock.lock());/a\        held.dispatch(echo);'
reject duplicate-callback 'may have been moved' '/^        send(serial)$/i\        send(serial);'
reject lost-permission 'goal send-allowed' '/^        effects { λ this-call self send/c\        effects {}'
reject skipped-shift 'goal returns' '/swap(\&mut self.second, \&mut self.third);/d'
reject fourth-credit 'goal returns' 's/result ≡ (1, 2, 3, 0)/result ≡ (1, 2, 3, 1)/'
reject second-debit 'goal returns' \
    '/let debit = guard.debit();/i\        retire(guard.debit());'
