#!/usr/bin/env bash
# Run from rattle/. First build //tests/native_effects/capture with the fork.
set -eu
root=tests/native_effects/capture
tmp=$(mktemp -d tests/native_effects/mutant_XXXXXXXX)
trap 'rm -rf "$tmp"' EXIT
cp -r "$root"/{src,proofs,BUILD.bazel} "$tmp/"
check() {
    sed "$1" "$root/src/main.rt" > "$tmp/src/main.rt"
    if "${BAZEL:-bazel}" build --//bazel:rattle=//:native_effects "//$tmp:capture" >"$tmp/log" 2>&1; then
        echo "unexpected acceptance of $1" >&2
        exit 1
    fi
    grep -E "$2" "$tmp/log" || { cat "$tmp/log"; exit 1; }
}
check '/let answer = k(reply);/a\        k(reply);' 'may have been moved'
check 's/let answer = k(reply);/let answer = reply;/' "can't be dropped"
check 's/FnMut(bool)/Fn(bool)/g' 'this closure changes what it captures'
