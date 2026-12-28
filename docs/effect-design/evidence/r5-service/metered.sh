#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# bash metered.sh SERVICE_EXPORTS [EFFECTS_EXPORTS]
# Use the current/service exports from compare.sh. Build effects if omitted.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
service=$(realpath "${1:?directory with matching rattle_service exports}")/rattle_service
if [[ -n ${2:-} ]]; then protocol=$(realpath "$2")/effects; fi
cd "${RATTLE_ROOT:-$here/../../../../rattle}"
out=$(mktemp -d "${TMPDIR:-/tmp}/r5-metered.XXXXXXXX")
echo "Outputs in $out"
rattle=${RATTLE:-build/effects}
mapfile -t logic <compiler/cli/requests/tests/logic.args
interfaces=()
contracts=()
add_dep() {
    interfaces+=(--interface "$1.rti" --codegen-interface "$1.rtc")
    contracts+=(--contracts "$1.contracts")
}
add_checked() {
    local ext
    for ext in rti rtc contracts theorem typing; do test -s "$1.$ext"; done
    add_dep "$1"
}
add_dep bazel-bin/library/core/core
if [[ -z ${protocol:-} ]]; then
    protocol=$out/effects
    src=effects/src/lib.rt
    args=(--threads 1 --crate-name effects --library-crates core)
    "$rattle" interface "${args[@]}" --output "$protocol.rti" --codegen-output "$protocol.rtc" "${interfaces[@]}" "$src"
    "$rattle" contracts "${args[@]}" --output "$protocol.contracts" --untracked "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" "$src"
    "$rattle" theorem "${args[@]}" --sliced --output "$protocol.theorem" --untracked "${logic[@]}" "${interfaces[@]}" \
        "${contracts[@]}" --contracts "$protocol.contracts" --antt Lib.antt=effects/proofs/Lib.antt "$src"
    "$rattle" typing "${args[@]}" --sliced --output "$protocol.typing" "${logic[@]}" "${contracts[@]}" "$protocol.theorem"
fi
for crate in os access global alloc heap std; do add_dep "bazel-bin/library/$crate/$crate"; done
add_checked "$service"
add_checked "$protocol"
common=(--threads 1 --crate-name metered --library-crates core,os,access,global,alloc,heap,std)
theorem() {
    "$rattle" theorem --sliced --untracked --output "$out/$1.theorem" "${common[@]}" "${logic[@]}" \
        "${interfaces[@]}" "${contracts[@]}" --antt Lib.antt=tests/native_effects/frames/proofs/Lib.antt "$2"
}
theorem metered "$here/metered.rt"
"$rattle" typing --sliced --untracked --output "$out/metered.typing" "${common[@]}" \
    "${logic[@]}" "${contracts[@]}" "$out/metered.theorem"
echo "PASS metered theorem and typing"
reject() {
    local label=$1 edit=$2 expected=$3 src="$out/$1.rt" log="$out/$1.log"
    sed "$edit" "$here/metered.rt" >"$src"
    if cmp -s "$here/metered.rt" "$src"; then
        echo "Mutation no longer applies for $label" >&2
        exit 1
    fi
    if theorem "$label" "$src" >"$log" 2>&1; then
        echo "Unexpected acceptance of $label" >&2
        exit 1
    fi
    if ! grep -Fq "$expected" "$log" || [[ $(grep -c '^error:' "$log") != 1 ]]; then
        cat "$log" >&2
        exit 1
    fi
    echo "PASS rejected $label"
}
reject reused '/permit.cancel();/a\    permit.cancel();' 'may have been moved'
reject unpaid 's/None => false,/None => { let _unpaid = service.call(held.request); false },/' 'goal call-_unpaid-requires,'
reject false_success 's/None => false,/None => true,/' 'goal returns-clause-unnamed-5,'
