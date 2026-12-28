#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Join the existing clean compiler procedure and the scoped acceptance suites.
set -euo pipefail
if (( $# != 2 )); then
    echo 'usage: bash bootstrap/check-composable.sh NEW_OUTPUT LIBRARY_PARENT' >&2
    exit 2
fi
cd "$(dirname "$0")/.."
out=$(realpath -m "$1")
repos=$(realpath -e "$2")
for tool in bazel rustup python3 strace; do
    command -v "$tool" >/dev/null
done
for name in rattle-service rattle-async; do
    git -C "$repos/$name" rev-parse --git-dir >/dev/null
done
revision=$(git rev-parse HEAD)
mkdir -- "$out"
printf '%s\n' "$revision" >"$out/revision"
bash bootstrap/verify-fork.sh "$out/compiler"
cmp "$out/revision" "$out/compiler/passed"
cd "$out/compiler/source/rattle"
export ANTT="$PWD/build/cargo/release/antt"
jobs=${JOBS:-4}
bazel build --jobs="$jobs" --output_groups=default \
    //compiler/cli/rattle:rattle.effects_dev //compiler/cli/requests //tests/native_effects/correspondence
install -m755 bazel-bin/compiler/cli/rattle/rattle.effects_dev build/effects
bazel build --jobs="$jobs" --//bazel:rattle=//:native_effects \
    //effects //tests/native_effects/app //tests/native_effects/bench:inputs
git diff --exit-code HEAD
bash tests/native_effects/check-project.sh "$out/project" "$repos"
cmp "$out/revision" "$out/project/complete"
git diff --exit-code HEAD
cp "$out/revision" "$out/checks-passed"
