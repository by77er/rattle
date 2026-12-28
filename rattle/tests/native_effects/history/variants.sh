#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run in rattle/ with std built by the matching compiler.
set -euo pipefail
root=tests/native_effects/history
rattle=${RATTLE:-build/effects}
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mapfile -t logic <"${RATTLE_LOGIC_ARGS:-compiler/cli/requests/tests/logic.args}"
common=(--sliced --threads 1 --crate-name history --library-crates core,os,access,global,alloc,heap,std)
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
reject() {
    local label=$1 file=$2 edit=$3 reason=$4
    cp "$root"/src/{lib,counters}.rt "$tmp/"
    sed -i "$edit" "$tmp/$file.rt"
    if cmp -s "$root/src/$file.rt" "$tmp/$file.rt"; then
        echo "Unchanged mutation $label" >&2
        exit 1
    fi
    if theorem "$label" "$tmp/lib.rt" >"$tmp/log" 2>&1; then
        echo "Unexpected acceptance of $label" >&2
        exit 1
    fi
    if ! grep -Fq "$reason" "$tmp/log"; then
        head -12 "$tmp/log" >&2
        exit 1
    fi
    echo "PASS rejected $label"
}
theorem history "$root/src/lib.rt"
"$rattle" typing "${common[@]}" --output "$tmp/history.typing" "${logic[@]}" "${contracts[@]}" "$tmp/history.theorem"
echo "PASS history theorem and typing"
reject duplicate lib 's/(x, y)$/\(x, x\)/' 'goal returns'
reject reverse lib 's/(share, (a, b))/(share, (b, a))/' 'goal returns'
reject fourth lib 's/if n == 4/if n == 5/' 'goal invariant_of'
reject twice lib '/(share, permit.dispatch(echo))/i\        permit.dispatch(echo);' 'may have been moved'
reject increment counters 's/self.count += 1/self.count += 2/' 'Counters.antt:'
