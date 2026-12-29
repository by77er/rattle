#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
cd "$(dirname "$0")/../../.."
here=tests/native_effects/correspondence
tool=$(realpath -e "${CORRESPONDENCE_TOOL:-bazel-bin/$here/correspondence}")
temp=$(mktemp -d)
trap 'rm -r -- "$temp"' EXIT
# Recheck the shared control model in the actual application theorem.
mkdir -p "$temp/input/src" "$temp/input/proofs"
cp tests/native_effects/resumable/nested.rt "$temp/input/src/"
cp "$here/proofs/"*.antt tests/native_effects/semantics/src/Trees.antt "$temp/input/proofs/"
sed "s/from effects\.Trees/from Rattle.app.crate.proofs.Trees/" \
    tests/native_effects/semantics/src/Suspension.antt >"$temp/input/proofs/Suspension.antt"
python3 -B compiler/cli/scoped/check.py --core --suspend --native -o "$temp/app" \
    "app=$temp/input/src/nested.rt"
timeout 15 "$temp/app/checked/app"
python3 -B "$here/transitions.py" "$temp/app"
python3 -B "$here/layout.py"
python3 -B "$here/loans.py"
python3 -B "$here/cross_crate.py"
python3 -B "$here/compare.py" "$tool" "$temp/app"

# These controls ask AnTT itself to reject changed programs. A failure
# outside the expected equation (e.g. a type error) does not count.
mapfile -t logic <compiler/cli/requests/tests/logic.args
args=()
for base in bazel-bin/library/core/core "$temp/app/resumable/resumable"; do
    args+=(--interface "$base.rti" --codegen-interface "$base.rtc" --contracts "$base.contracts")
done
for proof in "$temp/app/app/proofs/"*.antt; do
    args+=(--antt "${proof##*/}=$proof")
done
reject() {
    local name=$1 equation=$2
    if "${RATTLE:-build/effects}" theorem --threads 1 --crate-name app --library-crates core \
        "${logic[@]}" "${args[@]}" --untracked --output "$temp/$name.theorem" \
        "$temp/$name.rt" >"$temp/$name.log" 2>&1; then
        echo "unexpected proof of $name" >&2
        exit 1
    fi
    grep -Fq "| $equation = refl" "$temp/$name.log" || { head -c 1600 "$temp/$name.log"; exit 1; }
    echo "AnTT rejected $name at $equation"
}
source_file="$temp/app/app/src/nested.rt"
sed 's/let mut slot = 7;/let mut slot = 7u8;/;s/combine(\&mut slot,/combine(\&mut count,/;s/count = count.saturating/slot = slot.saturating/' \
    "$source_file" >"$temp/swapped.rt"
reject swapped outer_fields
sed 's/let second = next(first,/let second = next(*slot,/' "$source_file" >"$temp/stale.rt"
reject stale requests
sed 's/let second = next(first, rattle_scope_arg1).await;/let second = first;/' \
    "$source_file" >"$temp/skipped.rt"
reject skipped match_tree
