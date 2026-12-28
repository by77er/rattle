#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
root=tests/native_effects/generated_frames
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
prove producer "$root/producer.rt"
prove client "$root/client.rt"
reject abandoned 's/finish(pending, x, stop)/0/' "can't be dropped"
reject twice '/finish(pending, x, stop)/i\    finish(pending, x, stop);' 'may have been moved'
reject alias '/finish(pending, x, stop)/i\    *slot = 42;' 'may have been moved'
reject lost_permit 's/cancel { permit.cancel(); 0 }/cancel { 0 }/' "can't be dropped"
reject spent_permit '/finish(pending, 7, stop);/i\    permit.cancel();' 'may have been moved'
reject rollback 's/first.new ≡ 1 × result/first.new ≡ first.old × result/' 'goal returns'
reject early_return 's/first.new ≡ slot.old/first.new ≡ x/' 'goal returns'
reject bad_cleanup 's/None => { \*ptr = 1; 0 }/None => { *ptr = 2; 0 }/' 'goal returns'
reject revoke 's/None => mark/None => if mark == 0 { 1 } else { 0 }/' 'goal returns' producer
reject conditional '/^    let leaf = effects::frames::suspend/a\        requires { event ≢ None }' 'as `Unconditional`'
reject copyable '/^    single.resume(x)/i\    single.cancel();' 'may have been moved'
