#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run from rattle/ with the pinned standard library and MIR extractor.
set -euo pipefail
root=tests/native_effects/resumable
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
python3 -B compiler/cli/scoped/test_suspend.py
python3 -B tests/native_effects/scoped/frame_mir.py --storage
python3 -B compiler/cli/scoped/check.py --suspend --native -o "$out/good" "recursive=$root/recursive.rt"
timeout 15 "$out/good/checked/app"
echo 'PASS recursive return and cancellation'

# Make a parent commit before its pinned child returns. A later cancellation
# must now falsify the original caller's balance guarantee.
src=$out/good/recursive/src/recursive.rt
sed '/let tail =/i\        *balance = digit as u16;' "$src" >"$out/early.rt"
mapfile -t logic <compiler/cli/requests/tests/logic.args
deps=()
for name in core os access global alloc heap std resumable; do
    base=bazel-bin/library/$name/$name
    if [[ $name == resumable ]]; then base=$out/good/resumable/resumable; fi
    deps+=(--interface "$base.rti" --codegen-interface "$base.rtc" --contracts "$base.contracts")
done
if "${RATTLE:-build/effects}" theorem --crate-name recursive --threads 1 \
    --library-crates core,os,access,global,alloc,heap,std "${logic[@]}" "${deps[@]}" \
    --untracked --output "$out/early.theorem" --antt Lib.antt=effects/proofs/Lib.antt \
    "$out/early.rt" >"$out/early.log" 2>&1 || ! grep -Fq 'goal await-tail-canceled' "$out/early.log"; then
    head "$out/early.log" >&2
    exit 1
fi
echo 'PASS rejected early commit across a pinned child'
