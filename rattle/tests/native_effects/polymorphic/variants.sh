#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
root=tests/native_effects/polymorphic
out=$(mktemp -d)
trap 'rm -r -- "$out"' EXIT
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
theorem client "$root/client.rt"
"$RATTLE" typing --sliced --crate-name client --output "$out/client.typing" \
    "${common[@]}" "${logic[@]}" "${contracts[@]}" "$out/client.theorem"
echo "PASS independent row client theorem and typing"

reject reuse '/extend(take, pair/i\    let one = shared(\&id); run(one, x); run(one, x);' 'may have been moved'
reject leak '/extend(take, pair/i\    let lost = shared(\&id);' "can't be dropped"
reject hidden_tail 's/(F-FnOnce.call_once-allows this-call first arg) ∪/(F-FnOnce.call_once-allows this-call first arg)/; /(R-Invoke.invoke-allows this-call rest remaining)/d' 'goal run-allowed,'
reject alias '/extend(first, pair/i\    pair(exclusive(next), exclusive(next)).cancel();' 'is mutably borrowed while it is already borrowed'
reject wrong_value 's/(value, value))/(value, 1))/' 'goal run-requires,'
reject cannot_cancel 's/fn abandon<F: Drop, G, H>/fn abandon<F, G, H>/; /F-Drop/d' 'implement `Drop`'
reject false_answer 's/result.1 ≡ (x, x)/result.1 ≡ (x, 1)/' 'goal returns'
reject lost_tail 's/prefix(id, ticket, x)/let (answer, lost) = prefix(id, ticket, x); (answer, Ticket { serial: 0 })/' "can't be dropped"

# Optional independent benchmark against the pinned current/service exports.
if [[ $# -eq 1 ]]; then
    logs=$(realpath "$1")
    grep -Fxq 'current/service passed theorem and typing' "$logs/current-service.log"
    read -r directory <"$logs/current-service.log"
    service=$directory/rattle_service
    for ext in rti rtc contracts theorem typing; do test -s "$service.$ext"; done
    common=(--threads 1 --library-crates core,os,access,global,alloc,heap,std)
    interfaces=()
    contracts=()
    for base in bazel-bin/library/{core/core,os/os,access/access,global/global,alloc/alloc,heap/heap,std/std} "$service" "$out/effects"; do
        interfaces+=(--interface "$base.rti" --codegen-interface "$base.rtc")
        contracts+=(--contracts "$base.contracts")
    done
    theorem service "$root/service.rt"
    "$RATTLE" typing --sliced --crate-name service --output "$out/service.typing" \
        "${common[@]}" "${logic[@]}" "${contracts[@]}" "$out/service.theorem"
    echo "PASS service row theorem and typing"
    reject missing_span 's/Q-Span.end-allows this-call second outcome/P-Span.end-allows this-call first outcome/' 'goal run-observed-allowed,' service
fi
