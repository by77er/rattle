#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
root=tests/native_effects/forwarding
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
RATTLE=${RATTLE:-build/effects}
mapfile -t logic <"${RATTLE_LOGIC_ARGS:-compiler/cli/requests/tests/logic.args}"
common=(--threads 1 --library-crates core)
interfaces=(--interface bazel-bin/library/core/core.rti --codegen-interface bazel-bin/library/core/core.rtc)
contracts=(--contracts bazel-bin/library/core/core.contracts)
theorem() {
    "$RATTLE" theorem --sliced --crate-name "$1" --output "$out/$1.theorem" --untracked \
        "${common[@]}" "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" \
        --antt Lib.antt=effects/proofs/Lib.antt "${@:3}" "$2"
}
prove() {
    local name=$1 file=$2 base=$out/$1
    "$RATTLE" interface --crate-name "$name" --output "$base.rti" --codegen-output "$base.rtc" \
        "${common[@]}" "${interfaces[@]}" "$file"
    "$RATTLE" contracts --crate-name "$name" --output "$base.contracts" --untracked \
        "${common[@]}" "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" "$file"
    theorem "$name" "$file" --contracts "$base.contracts"
    "$RATTLE" typing --sliced --crate-name "$name" --output "$base.typing" \
        "${common[@]}" "${logic[@]}" "${contracts[@]}" "$base.theorem"
    echo "PASS $name theorem and typing"
    interfaces+=(--interface "$base.rti" --codegen-interface "$base.rtc")
    contracts+=(--contracts "$base.contracts")
}
reject() {
    local label=$1 src=$out/$1.rt log=$out/$1.log
    local source=$root/${4:-client}.rt
    sed "$2" "$source" >"$src"
    if cmp -s "$source" "$src" || theorem "$label" "$src" >"$log" 2>&1; then
        echo "Expected rejection of $label" >&2
        exit 1
    fi
    if ! grep -Fq "$3" "$log"; then
        head -20 "$log" >&2
        exit 1
    fi
    echo "PASS rejected $label"
}
prove effects effects/src/lib.rt
for name in leaf middle outer client; do
    prove "$name" "$root/$name.rt"
done
reject lost_leaf '/let one = begin/i\    let _lost = leaf::enter(slot);' "can't be dropped"
reject lost_middle '/let one = begin/i\    let _lost = middle::start(slot, first);' "can't be dropped"
for stop in one two three; do
    reject "lost_$stop" "/$stop.cancel();/d" "can't be dropped"
done
reject twice '/three.resume(last)/i\    three.resume(last);' 'may have been moved'
reject after_cancel '/two.cancel();/a\        two.resume(last);' 'may have been moved'
for place in slot first second; do
    reject "borrow_$place" "/let two = one.advance(a);/a\\    *$place = 42;" 'assigned while it is borrowed'
done
reject reenter '/let two = one.advance(a);/a\    begin(slot, first, second).cancel();' 'mutably borrowed while it is already borrowed'
reject rollback 's/stop ≡ 1 → slot.new ≡ a/stop ≡ 1 → slot.new ≡ slot.old/' 'goal returns'
reject post_order 's/second.new ≡ first.old/second.new ≡ b/' 'goal returns'

# Only the final client depends on std. The protocol and both forwarding
# crates have already been checked with core alone.
common=(--threads 1 --library-crates core,os,access,global,alloc,heap,std)
for name in os access global alloc heap std; do
    base=bazel-bin/library/$name/$name
    interfaces+=(--interface "$base.rti" --codegen-interface "$base.rtc")
    contracts+=(--contracts "$base.contracts")
done
prove cleanup "$root/cleanup.rt"
reject silent_cancel '/pub fn notify/,/^{/s/effects {.*}/effects {}/' 'goal cancel-allowed' cleanup
reject wrong_fd 's/Notify { fd: 2 }/Notify { fd: 1 }/' 'goal cancel-allowed' cleanup

# Recheck the existing handle! users against the extended effects crate.
# Sliced proofs require a library entry point, so only rename main.
sed 's/^fn main()/pub fn exercise()/' tests/native_effects/capture/src/main.rt >"$out/lexical.rt"
grep -q '^pub fn exercise()' "$out/lexical.rt"
theorem lexical "$out/lexical.rt"
"$RATTLE" typing --sliced --crate-name lexical --output "$out/lexical.typing" \
    "${common[@]}" "${logic[@]}" "${contracts[@]}" "$out/lexical.theorem"
echo 'PASS lexical theorem and typing'
root=$out
reject lexical_twice '/let answer = k(reply);/a\        k(reply);' 'may have been moved' lexical
reject lexical_lost 's/let answer = k(reply);/let answer = reply;/' "can't be dropped" lexical
reject lexical_shared 's/FnMut(bool)/Fn(bool)/g' 'this closure changes what it captures' lexical
