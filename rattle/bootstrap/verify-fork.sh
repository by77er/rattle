#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Reproduce the compiler checks from an isolated committed checkout.
# Usage from rattle/ in a trusted tree: bash bootstrap/verify-fork.sh NEW_DIRECTORY
set -euo pipefail
[[ $# == 1 ]] || { echo "pass a fresh output directory" >&2; exit 2; }
repo=$(git rev-parse --show-toplevel)
head=$(git rev-parse HEAD)
out=$(realpath -m "$1")
# The bootstrap uses space-separated crate listings.
if [[ "$out/" == "$repo/"* || "$out" =~ [[:space:]] ]]; then
    echo "choose an output path outside the repository without whitespace" >&2
    exit 2
fi
mkdir -- "$out"
printf '%s\n' "$head" >"$out/revision"
git -C "$repo" worktree add --detach "$out/source" "$head"
cd "$out/source/rattle"
export JOBS=${JOBS:-4}
# Use this bootstrap's tools and caches even in a provisioned CI shell.
unset ANTT ANTT_CORE ANTT_HOME ANTT_CACHE_DIR MAX_TYPE_DEPTH WORK BIN
phase() {
    local name=$1
    shift
    printf '%q ' "$@" >>"$out/commands"
    printf '\n' >>"$out/commands"
    "$@" 2>&1 | tee -a "$out/check.log"
    echo "$name" >>"$out/phases"
}
(cd ../antt && rustup target add x86_64-unknown-linux-musl)
phase bootstrap ./bootstrap.sh
phase compare diff --recursive --brief build/stage4 build/stage5
cmp build/stage5/rattle build/rattle
sha256sum build/rattle >"$out/bootstrap.sha256"
# The manual proof suite and the verdict filegroup are separate targets.
phase regression bazel test --jobs="$JOBS" --define=checked=off //...
phase proofs bazel test --jobs="$JOBS" --define=checked=off //compiler:proved
phase verdicts bazel build --jobs="$JOBS" --define=checked=off //compiler:verdicts
phase verified bazel build --jobs="$JOBS" --define=checked=off //compiler/cli/verified
phase listing bootstrap/recheck/listing.sh build/listing
THREADS=1 bootstrap/recheck/mir.sh build/listing compiler/cli/verified >build/verified.mir
bootstrap/recheck/caches.sh compiler/cli/verified >"$out/caches"
mapfile -t caches <"$out/caches"
test -s build/verified.mir
test -s "$out/caches"
# WORK must be fresh. recheck.sh clears generated sources and caches there.
# Preserve the actual listings from both kernels for subsequent validation.
KERNEL=both WORK="$out/recheck" MIR=$PWD/build/verified.mir LISTING=$PWD/build/listing RUN_UNDER="${RUN_UNDER:-}" \
    phase recheck bootstrap/recheck/recheck.sh verified build/verified "${caches[@]}"
sha256sum build/{verified,verified.mir,listing,cargo/release/antt,cargo/release/antt-core} >"$out/recheck.sha256"
test "$(git rev-parse HEAD)" = "$head"
git diff --exit-code HEAD
printf '%s\n' "$head" >"$out/passed"
