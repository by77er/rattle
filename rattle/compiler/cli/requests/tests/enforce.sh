#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# From rattle/ after building the requests extractor and native sample.
set -euo pipefail
dir=compiler/cli/requests
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
tool=(python3 -B "$dir/enforce.py")
app=tests/native_effects
deps=(--dep requests="$app/requests/src/lib.rt" --dep adapters="$app/adapters/src/lib.rt")
reject() {
    local name=$1 diagnostic=$2
    shift 2
    if "${tool[@]}" "$@" "$tmp/$name" >"$tmp/$name.log" 2>&1 ||
        [[ -e $tmp/$name ]] || ! grep -Fq "$diagnostic" "$tmp/$name.log"; then
        cat "$tmp/$name.log"
        echo "Unexpected result for $name"
        exit 1
    fi
    echo "PASS rejected $name"
}
"${tool[@]}" "$dir/tests/dual.json" "$dir/tests/dual.rt" "$tmp/both" --core
"$tmp/both/app"
grep -Fq 'pub survey1' "$tmp/both/Lib.antt"
echo 'PASS all threads, two operations'
for slot in read mark; do
    sed "s/::$slot\":1/::$slot\":0/" "$dir/tests/dual.json" >"$tmp/low.json"
    rule=0
    if [[ $slot == mark ]]; then rule=1; fi
    reject "$slot" "weight rule${rule}_rates_global" --core "$tmp/low.json" "$dir/tests/dual.rt"
done
sed 's/::read/::missing/' "$dir/tests/dual.json" >"$tmp/missing.json"
reject missing 'expected one sample::Probe::missing' --core "$tmp/missing.json" "$dir/tests/dual.rt"
"${tool[@]}" "$dir/tests/initial.json" "$app/app/src/main.rt" "$tmp/original" "${deps[@]}"
"$tmp/original/app" 2>"$tmp/stderr"
printf R | cmp - "$tmp/stderr"
cmp "$tmp/original/app" "bazel-bin/$app/app/app"
echo 'PASS initial thread, three crates, identical executable'
mkdir -p "$tmp/extra"
cp -r "$app/app/src" "$app/app/proofs" "$tmp/extra/"
sed -i "s/production(b'R')/production(adapters::production(b'R'))/" "$tmp/extra/src/main.rt"
reject extra_request '.cost ≤ 2' "${deps[@]}" "$dir/tests/initial.json" "$tmp/extra/src/main.rt"
