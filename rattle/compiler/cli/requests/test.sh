#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
dir=compiler/cli/requests
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
args=(--library-crates core,os,access,global,alloc,heap,std)
for name in core os access global alloc heap std; do
  base=bazel-bin/library/$name/$name
  args+=(--interface "$base.rti" --codegen-interface "$base.rtc")
done
extract() {
  bazel-bin/compiler/cli/requests/requests mir --crate-name "$1" --output "$tmp/$1.ir" "${args[@]}" "$2"
}
extract rows tests/native_effects/rows/src/lib.rt
extract limits_demo "$dir/tests/limits.rt"
python3 "$dir/tests/check.py" "$tmp"
