#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run from the Rattle root with RATTLE and RATTLE_LOGIC_ARGS as in
# tests/native_effects/variants.sh. Use --explicit for the older compiler.
set -euo pipefail
root=tests/native_effects/scopes
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mapfile -t logic <"${RATTLE_LOGIC_ARGS:?supply logic arguments for std}"
interfaces=()
contracts=()
for name in core os access global alloc heap std; do
    base=bazel-bin/library/$name/$name
    interfaces+=(--interface "$base.rti" --codegen-interface "$base.rtc")
    contracts+=(--contracts "$base.contracts")
done
common=(--threads 1 --library-crates core,os,access,global,alloc,heap,std)
source_file=$root/src/lib.rt
case "${1:-}" in
    --explicit)
        # The same two clauses the forwarding crate asks for.
        sed '/^pub fn with_loan/,/^{/ { /^    ensures /a\    effects { λ this-call f. F-Fn.call-allows this-call f (record { now = 7 }) }
             }
             /^pub fn scoped/,/^{/ { /^    ensures /a\    effects { λ this-call f external. F-Fn.call-allows this-call f ((record { now = (record { tick = 7 }) }), external) }
             }' "$source_file" >"$tmp/explicit.rt"
        source_file=$tmp/explicit.rt
        ;;
    '') ;;
    *) echo 'usage: variants.sh [--explicit]' >&2; exit 2 ;;
esac

# Check the producer against the same exported contracts used by its client.
prove() {
    local name=$1 file=$2 base=$tmp/$1
    "$RATTLE" interface --crate-name "$name" --output "$base.rti" --codegen-output "$base.rtc" \
        "${common[@]}" "${interfaces[@]}" "$file"
    "$RATTLE" contracts --crate-name "$name" --output "$base.contracts" --untracked \
        "${common[@]}" "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" "$file"
    "$RATTLE" theorem --sliced --crate-name "$name" --output "$base.theorem" --untracked \
        "${common[@]}" "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" --contracts "$base.contracts" \
        --antt "Lib.antt=$root/proofs/Lib.antt" "$file"
    "$RATTLE" typing --sliced --crate-name "$name" --output "$base.typing" \
        "${common[@]}" "${logic[@]}" "${contracts[@]}" "$base.theorem"
    interfaces+=(--interface "$base.rti" --codegen-interface "$base.rtc")
    contracts+=(--contracts "$base.contracts")
    echo "PASS $name theorem and typing"
}

reject() {
    local label=$1 expected=$2 source=$3 edit=$4
    sed "$edit" "$source" >"$tmp/mutation.rt"
    if cmp -s "$source" "$tmp/mutation.rt"; then
        echo "mutation no longer applies for $label" >&2
        exit 1
    fi
    if "$RATTLE" theorem --sliced --crate-name mutation --output "$tmp/$label.theorem" --untracked \
        "${common[@]}" "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" \
        --antt "Lib.antt=$root/proofs/Lib.antt" "$tmp/mutation.rt" >"$tmp/log" 2>&1; then
        echo "unexpected success for $label" >&2
        exit 1
    elif ! grep -Fq "$expected" "$tmp/log"; then
        cat "$tmp/log" >&2
        exit 1
    fi
    echo "PASS rejected $label"
}

reject escape "a borrowed value doesn't live long enough" "$source_file" \
    '/^pub fn scoped/,/^}/s/f(\&private, external)/\&private/'
# Keep the callback pre/postconditions true and vary only the value relative
# to the written guard. The failing obligation must be the call allowance.
reject wrong-tick 'goal f-allowed' "$source_file" \
    '/^pub fn guarded/,/^}/ { /^    effects /!s/7/8/g; }'
prove scopes "$source_file"
prove forwarding "$root/relay.rt"
reject wrong-descriptor 'goal relay-allowed' "$root/app.rt" \
    '/^pub fn log1/,/^}/s/relay(\&write1, external)/relay(\&write2, external)/'
prove clients "$root/app.rt"
