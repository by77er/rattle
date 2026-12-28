#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run at the Rattle root against a matching compiler and std build.
set -euo pipefail
root=tests/native_effects/guards
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mapfile -t logic <"${RATTLE_LOGIC_ARGS:?supply logic arguments for std}"
common=(--sliced --threads 1 --crate-name guards --library-crates core,os,access,global,alloc,heap,std)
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
echo "PASS nested guard theorem and typing"

reject lost-guard "can't be dropped" '/first.cancel(\&mut cursor);/d'
reject premature-mutation 'assigned while it is borrowed' \
    '/let second = Guard/a\    inner.value = 0;'
reject missing-permission 'goal cancel-allowed' \
    '/^pub fn nested/,/^{/s/^    effects .*/    effects {}/'
reject wrong-descriptor 'goal write-allowed' 's/std::io::write(2,/std::io::write(1,/'
reject reversed-order 'goal cancel-requires' \
    's/first.cancel/temporary.cancel/;s/second.cancel/first.cancel/;s/temporary.cancel/second.cancel/'
# Leave the same descriptor allowance and the same release order, but
# bypass the cancellation protocol for the first guard.
reject skipped-cancellation 'goal returns' \
    's/first.cancel(\&mut cursor);/first.release(\&mut cursor, false);/'
# Preserve both state changes and the permission. Only the IO evidence fails.
reject missing-write 'impl-Guard-a-cancel-io-ensures-as-written' \
    '/let payload =/,/^        };/d'
# Mutate just the one-call prefix. The two-call postcondition is unchanged.
reject wrong-prefix 'goal cancel-always' \
    's/Writes 2 \[ 0, reply \] io.old calls/Writes 2 [ 9, reply ] io.old calls/'
