#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
cd "$(dirname "$0")/../../.."
dir=tests/native_effects/importer
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
for name in explicit effects; do
    cat "$dir/$name.rt" "$dir/runner.rt" >"$out/$name.rt"
    flags=()
    if [[ $name == effects ]]; then flags+=(--suspend); fi
    python3 -B compiler/cli/scoped/check.py --native "${flags[@]}" -o "$out/$name" app="$out/$name.rt"
done
python3 -B "$dir/compare.py" "$out"
for name in explicit effects; do
    install -Dm755 "$out/$name/checked/app" "build/importer/$name"
done
