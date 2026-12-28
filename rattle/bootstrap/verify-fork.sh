#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Reproduce the compiler checks from an isolated committed checkout.
# Usage from rattle/ in a trusted tree: bash bootstrap/verify-fork.sh NEW_DIRECTORY
set -euo pipefail
[[ $# == 1 ]] || { echo "pass a fresh output directory" >&2; exit 2; }
repo=$(git rev-parse --show-toplevel)
head=$(git rev-parse HEAD)
out=$(realpath -m "$1")
mkdir -- "$out"
printf '%s\n' "$head" >"$out/revision"
git -C "$repo" worktree add --detach "$out/source" "$head"
cd "$out/source/rattle"
exec > >(tee "$out/check.log") 2>&1
jobs=${JOBS:-4}
export JOBS="$jobs"
(cd ../antt && rustup target add x86_64-unknown-linux-musl)
./bootstrap.sh
diff --recursive --brief build/stage4 build/stage5
sha256sum build/rattle >"$out/bootstrap.sha256"
bazel test --jobs="$jobs" --define checked=off //...
bazel test --jobs="$jobs" //compiler:proved //compiler:verdicts
bazel build --jobs="$jobs" --define checked=off //compiler/cli/verified
bootstrap/recheck/listing.sh build/listing
bootstrap/recheck/mir.sh build/listing compiler/cli/verified >build/verified.mir
bootstrap/recheck/caches.sh compiler/cli/verified >"$out/caches"
mapfile -t caches <"$out/caches"
KERNEL=both MIR=$PWD/build/verified.mir LISTING=$PWD/build/listing RUN_UNDER="${RUN_UNDER:-}" \
    bootstrap/recheck/recheck.sh verified build/verified "${caches[@]}"
sha256sum build/verified >"$out/recheck.sha256"
printf '%s\n' "$head" >"$out/passed"
