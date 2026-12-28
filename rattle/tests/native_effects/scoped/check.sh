#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# From rattle/ with the matching development compiler and core contracts.
set -euo pipefail
dir=tests/native_effects/scoped
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
check=(python3 -B compiler/cli/scoped/check.py --core)
python3 -B compiler/cli/scoped/test_lower.py
for test in clock instances higher; do
    "${check[@]}" app="$dir/$test.rt" -o "$out/$test"
done
pair=(provider="$dir/provider.rt" app="$dir/client.rt")
"${check[@]}" "${pair[@]}" -o "$out/pair"

reject() {
    local name=$1 reason=$2
    shift 2
    if "${check[@]}" "$@" -o "$out/$name" >"$out/$name.log" 2>&1 ||
       [[ -e "$out/$name" ]] || ! grep -Fq "$reason" "$out/$name.log"; then
        cat "$out/$name.log" >&2
        echo "Unexpected outcome for $name" >&2
        exit 1
    fi
    echo "Rejected $name at $reason"
}
sed 's/let source/let mut source/;s/\&mut destination }/\&mut source }/' "$dir/instances.rt" >"$out/alias.rt"
reject alias 'mutably borrowed while it is already borrowed' app="$out/alias.rt"
sed 's/{ value }/{ 0 }/' "$dir/client.rt" >"$out/bad.rt"
reject bad 'impl-provider-Tap-for-Silent-observe` has goals' provider="$dir/provider.rt" app="$out/bad.rt"

if [[ ${1:-} == --native ]]; then
    "${check[@]}" --native --suspend app="$dir/mixed.rt" -o "$out/mixed"
    "$out/mixed/checked/app"
    "${check[@]}" "${pair[@]}" --policy "$dir/observe.json" -o "$out/native"
    "$out/native/checked/app"
    sed 's/observe": 1/observe": 0/' "$dir/observe.json" >"$out/zero.json"
    reject zero 'cost ≤ 0' "${pair[@]}" --policy "$out/zero.json"
fi
