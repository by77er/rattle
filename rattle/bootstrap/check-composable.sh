#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Join the clean compiler procedure and the scoped acceptance suites.
set -euo pipefail
if (( $# != 2 )); then
    echo 'usage: bash bootstrap/check-composable.sh NEW_OUTPUT LIBRARY_PARENT' >&2
    exit 2
fi
out=$(realpath -m "$1")
repos=$(realpath -e "$2")
cd "$(dirname "$0")/.."
repo=$(git rev-parse --show-toplevel)
if [[ "$out/" == "$repo/"* || "$out" =~ [[:space:]] ]]; then
    echo "choose an output path outside the repository without whitespace" >&2
    exit 2
fi
for tool in bazel rustup python3 strace taskset; do
    command -v "$tool" >/dev/null
done
# A local edit of the wrapper must not change the procedure for the recorded commit.
git diff --exit-code HEAD -- bootstrap/{verify-fork,check-composable}.sh bootstrap/release.py
revision=$(git rev-parse HEAD)
python3 -B bootstrap/release.py --check-inputs "$repos"
mkdir -- "$out"
printf '%s\n' "$revision" >"$out/revision"
printf '%s\n' "$repos" >"$out/libraries"
bash bootstrap/verify-fork.sh "$out/compiler"
cmp "$out/revision" "$out/compiler/passed"
cd "$out/compiler/source/rattle"
unset ANTT_HOME ANTT_CACHE_DIR
export ANTT="$PWD/build/cargo/release/antt"
export CORRESPONDENCE_TOOL="$PWD/bazel-bin/tests/native_effects/correspondence/correspondence"
jobs=${JOBS:-4}
bazel build --jobs="$jobs" --define=checked=off --output_groups=default \
    //compiler/cli/rattle:rattle.effects_dev //compiler/cli/requests //tests/native_effects/correspondence \
    2>&1 | tee "$out/tools.log"
install -m755 bazel-bin/compiler/cli/rattle/rattle.effects_dev build/effects
bazel build --jobs="$jobs" --define=checked=off --//bazel:rattle=//:native_effects \
    //effects //tests/native_effects/app //tests/native_effects/bench:inputs \
    2>&1 | tee "$out/inputs.log"
git diff --exit-code HEAD
bash tests/native_effects/check-project.sh "$out/project" "$repos"
python3 -B bootstrap/release.py --record "$out"
