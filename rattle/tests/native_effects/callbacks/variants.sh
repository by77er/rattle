#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run from the Rattle root against an existing build of std, with RATTLE and
# RATTLE_LOGIC_ARGS as documented in tests/native_effects/variants.sh.
set -euo pipefail
root=tests/native_effects/callbacks
tmp=$(mktemp -d)
trap 'rm -r -- "$tmp"' EXIT
mapfile -t logic <"${RATTLE_LOGIC_ARGS:?supply logic arguments for std}"
deps=()
contracts=()
for name in core os access global alloc heap std; do
    base=bazel-bin/library/$name/$name
    deps+=(--interface "$base.rti" --codegen-interface "$base.rtc" --contracts "$base.contracts")
    contracts+=(--contracts "$base.contracts")
done
check() {
    local label=$1 expected=$2
    if "$RATTLE" theorem --sliced --untracked --threads 2 --crate-name callbacks \
        --library-crates core,os,access,global,alloc,heap,std --output "$tmp/out.theorem" \
        "${logic[@]}" "${deps[@]}" --antt "Lib.antt=$root/proofs/Lib.antt" "$tmp/lib.rt" >"$tmp/log" 2>&1; then
        if [[ -n $expected ]]; then
            echo "unexpected success for $label" >&2
            exit 1
        fi
    elif [[ -z $expected ]] || ! grep -Fq "$expected" "$tmp/log"; then
        echo "unexpected error for $label" >&2
        cat "$tmp/log" >&2
        exit 1
    fi
    echo "PASS $label"
}
source_file=$root/src/lib.rt
cp "$source_file" "$tmp/lib.rt"
check 'generic callback projections, union and guard' ''

check_typing() {
    "$RATTLE" typing --sliced --threads 2 --crate-name callbacks \
        --library-crates core,os,access,global,alloc,heap,std --output "$tmp/out.typing" \
        "${logic[@]}" "${contracts[@]}" "$tmp/out.theorem"
}
check_typing
echo "PASS callback typing"

# A caller cannot omit either argument's allowance.
sed '/pub fn client/,/^{/s/ ∪ (G-Fn.call-allows this-call next value)//' "$source_file" >"$tmp/lib.rt"
check 'client missing second callback' 'goal pair-allowed'
sed '/pub fn client/,/^{/s/(F-Fn.call-allows this-call first value) ∪ //' "$source_file" >"$tmp/lib.rt"
check 'client missing first callback' 'goal pair-allowed'

# Satisfy the precondition so the only missing obligation is permission.
sed '/pub fn skip/a\    requires { F-Fn.pre callback.now x }
     s/maybe(callback, x, false)/maybe(callback, x, true)/' "$source_file" >"$tmp/lib.rt"
check 'enabled callback exceeds empty budget' 'goal maybe-allowed'

# A new argument expression needs its own analysis. Fall back for the entire row,
# including when another supported call preceded the unsupported argument.
sed 's/next(value);/next({ value });/' "$source_file" >"$tmp/lib.rt"
check 'unsupported callback argument' 'goal pair-allowed'

# The permission of a zero-argument callback can come from its environment.
source_file=$root/captures.rt
cp "$source_file" "$tmp/lib.rt"
check 'captured write and consuming callback cleanup' ''
check_typing

sed '/^pub fn captured/,/^{/s/call_on "write" fd/no_effects/' "$source_file" >"$tmp/lib.rt"
check 'an empty argument list cannot hide a captured write' 'goal invoke-allowed'

# Retain partiality and the outer permission. Only the closure omits the drop.
sed 's/partial (λ _. call_on "write" 2)/partial (λ _. no_effects)/' "$source_file" >"$tmp/lib.rt"
check 'consuming a read-only closure still drops its guard' 'goal drop-value-guard-allowed'

# Deduplicating the permission does not re-establish a callback precondition.
cat >"$tmp/lib.rt" <<'RT'
pub fn twice<F: FnMut(&u8) -> u8>(step: &mut F, x: &u8) -> u8
    requires { F-FnMut.pre step.old x }
{
    step(x);
    step(x)
}
RT
check 'one precondition cannot justify two mutable calls' 'goal step-2-requires'
