#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Argument is the log directory printed by ../compare.sh.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
logs=$(realpath "${1:?pass the compare.sh logs directory}")
for package in core runtime; do
    grep -Fxq "current/$package passed theorem and typing" "$logs/current-$package.log" ||
        { echo "Missing successful $package verification" >&2; exit 1; }
done
# The runtime run exports its own matching core interface and contracts.
read -r exports <"$logs/current-runtime.log"
cd "${RATTLE_ROOT:-$here/../../../../rattle}"
rattle=${RATTLE:-build/effects}
out=$(mktemp -d)
echo "Refund logs: $out"
mapfile -t logic <compiler/cli/requests/tests/logic.args
common=(--threads 1 --sliced --crate-name refund --library-crates core,os,access,global,alloc,heap,std)
interfaces=()
contracts=()
for name in core os access global alloc heap std async_core rattle_async; do
    case $name in
        async_core|rattle_async) base="$exports/$name" ;;
        *) base="bazel-bin/library/$name/$name" ;;
    esac
    interfaces+=(--interface "$base.rti" --codegen-interface "$base.rtc")
    contracts+=(--contracts "$base.contracts")
done
theorem() {
    "$rattle" theorem "${common[@]}" --output "$out/$1.theorem" "${logic[@]}" \
        "${interfaces[@]}" "${contracts[@]}" --antt Lib.antt=tests/native_effects/frames/proofs/Lib.antt \
        --untracked "$2"
}
src="$here/client.rt"
theorem original "$src"
"$rattle" typing "${common[@]}" --output "$out/original.typing" "${logic[@]}" \
    "${contracts[@]}" "$out/original.theorem"
echo 'PASS refund budget theorem and typing'

reject() {
    local name=$1 expected=$2 log="$out/$1.log" file="$out/$1.rt"
    if cmp -s "$src" "$file" || theorem "$name" "$file" >"$log" 2>&1; then
        echo "Missing mutation or unexpected success for $name" >&2
        exit 1
    fi
    if [[ $(grep -c '^error:' "$log") != 1 ]] || ! grep -Fq "$expected" "$log"; then
        echo "Unexpected failure for $name" >&2
        cat "$log" >&2
        exit 1
    fi
    echo "PASS $name rejected at ${expected%,}"
}

# Retain the ordinary return behavior. Only cancellation observes these edits.
sed '/^    yield_now().await;$/c\    let old = entry.reconcile;\n    entry.reconcile = false;\n    yield_now().await;\n    entry.reconcile = old;' "$src" >"$out/release.rt"
reject release 'goal await-yield_now-canceled,'
sed '/^    yield_now().await;$/c\    let old = entry.credits;\n    entry.credits = 3;\n    yield_now().await;\n    entry.credits = old;' "$src" >"$out/restore.rt"
reject restore 'goal await-yield_now-canceled,'

# Replenishing the scheduler must not refill the refund's allowance.
sed '/^    \*turn = next;/a\    if !granted { entry.credits = 3; }' "$src" >"$out/refill.rt"
reject refill 'goal returns-then-credits-eq0-clause-skipped,'
sed '/^    let second = attempt/i\    entry.credits = 3;' "$src" >"$out/reset.rt"
reject reset 'goal prove,'

sed 's/entry.queued = Some((key, amount))/entry.queued = Some((key, key))/' "$src" >"$out/payload.rt"
reject payload 'goal returns-clause-payload,'
sed '/^    dispatch(ticket, entry);/p' "$src" >"$out/twice.rt"
reject twice 'error: this value may have been moved'
