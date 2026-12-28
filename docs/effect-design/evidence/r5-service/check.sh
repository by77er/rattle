#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Reuse the current/service exports from compare.sh.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
service=$(realpath "${1:?directory with matching rattle_service exports}")/rattle_service
for ext in rti rtc contracts theorem typing; do test -s "$service.$ext"; done
cd "${RATTLE_ROOT:-$here/../../../../rattle}"
out=$(mktemp -d "${TMPDIR:-/tmp}/r5-service.XXXXXXXX")
echo "Outputs in $out"
rattle=${RATTLE:-build/effects}
common=(--threads 1 --library-crates core,os,access,global,alloc,heap,std)
mapfile -t logic <compiler/cli/requests/tests/logic.args
interfaces=()
contracts=()
add_dep() {
    interfaces+=(--interface "$1.rti" --codegen-interface "$1.rtc")
    contracts+=(--contracts "$1.contracts")
}
for crate in core os access global alloc heap std; do
    add_dep "bazel-bin/library/$crate/$crate"
done
add_dep "$service"
theorem() {
    "$rattle" theorem --sliced --untracked --crate-name "$1" --output "$out/$2.theorem" \
        "${common[@]}" "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" \
        --antt Lib.antt=tests/native_effects/frames/proofs/Lib.antt "${@:4}" "$3"
}
typing() {
    "$rattle" typing --sliced --untracked --crate-name "$1" --output "$out/$1.typing" \
        "${common[@]}" "${logic[@]}" "${contracts[@]}" "$out/$1.theorem"
    echo "PASS $1 theorem and typing"
}
reject() {
    local crate=$1 label=$2 edit=$3 expected=$4 log="$out/$2.log" src="$out/$2.rt"
    sed "$edit" "$here/$crate.rt" >"$src"
    if cmp -s "$src" "$here/$crate.rt"; then
        echo "Mutation no longer applies for $label" >&2
        exit 1
    fi
    # A changed ledger needs its own contracts. Each client imports the original.
    if theorem "$crate" "$label" "$src" >"$log" 2>&1; then
        echo "Unexpected acceptance of $label" >&2
        exit 1
    fi
    if ! grep -Fq "$expected" "$log" || [[ $(grep -c '^error:' "$log") != 1 ]]; then
        cat "$log" >&2
        exit 1
    fi
    echo "PASS rejected $label"
}
"$rattle" interface --crate-name ledger --output "$out/ledger.rti" --codegen-output "$out/ledger.rtc" \
    "${common[@]}" "${interfaces[@]}" "$here/ledger.rt"
"$rattle" contracts --crate-name ledger --output "$out/ledger.contracts" "${common[@]}" \
    "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" --untracked "$here/ledger.rt"
theorem ledger ledger "$here/ledger.rt" --contracts "$out/ledger.contracts"
typing ledger
reject ledger reset 's/spent: spent + 1/spent: 0/' 'goal returns-clause-unnamed-2,'
reject ledger swapped 's/service.call((held.key, held.amount))/service.call((held.amount, held.key))/' 'goal call-future-requires,'
add_dep "$out/ledger"
theorem client client "$here/client.rt"
typing client
reject client twice '$a\pub fn twice<T>(p: ledger::Permit<T>) -> (Held<T>, Held<T>) { (abandon(p), abandon(p)) }' 'may have been moved'
reject client lost '$a\pub fn lost<S: Service<(u8, u8)>>(p: ledger::Permit<()>, s: \&S) { let _held = submit_and_cancel(p, (), s); }' "can't be dropped"
reject client fourth '/^    submit_and_cancel(debit(held), second/i\    let held = abandon(debit(held));' 'goal debit-3-requires,'
reject client unchecked 's/if gate.check(\&payload(\&held))/if true/' 'goal submit_and_cancel-requires,'
