#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run in rattle/ after building the native fixtures.
set -euo pipefail
root=tests/native_effects/history
rattle=${RATTLE:-build/effects}
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mapfile -t logic <compiler/cli/requests/tests/logic.args
interfaces=()
contracts=()
theorems=()
for name in core os access global alloc heap std; do
    base=bazel-bin/library/$name/$name
    interfaces+=(--interface "$base.rti" --codegen-interface "$base.rtc")
    contracts+=(--contracts "$base.contracts")
    theorems+=("$base.theorem")
done
proofs=()
for f in "$root"/proofs/*.antt; do proofs+=(--antt "${f##*/}=$f"); done
for f in "$root"/specs/*.antt; do proofs+=(--spec "${f##*/}=$f"); done
cat "$root/src/lib.rt" "$root/src/main.rt" >"$tmp/main.rt"
cp "$root/src/counters.rt" "$tmp/"
"$rattle" theorem --threads 1 --crate-name history --library-crates core,os,access,global,alloc,heap,std \
    --untracked --output "$tmp/history.theorem" "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" \
    "${proofs[@]}" "$tmp/main.rt"
echo "PASS history theorem"
logic[1]=bazel-bin/bazel/linux_logic.hashes
logic=("${logic[@]:0:${#logic[@]}-2}" --logic RattleLinuxHost=logic/linux/host/src
       --checked-logic bazel-bin/bazel/checked_linux_logic)
"$rattle" verdict --threads 1 --crate-name history --output "$tmp/history" "${logic[@]}" \
    "${theorems[@]}" "$tmp/history.theorem"
[[ ! -e $tmp/history.axioms ]]
echo "PASS history native verdict"
for _ in {1..20}; do
    rc=0
    "$tmp/history" || rc=$?
    [[ $rc == 6 ]] || { echo "unexpected exit code $rc" >&2; exit 1; }
done
echo "PASS 20 joined executions"
