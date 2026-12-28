#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Pass a rattle-service checkout, or --exports DIR from the current/service comparison.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cd "${RATTLE_ROOT:-$here/../../../../rattle}"
out=$(mktemp -d "${TMPDIR:-/tmp}/r4-service.XXXXXXXX")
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
theorem() {
    "$rattle" theorem --sliced --untracked --crate-name "$1" --output "$2.theorem" \
        "${common[@]}" "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" "${@:4}" "$3"
}
typing() {
    "$rattle" typing --sliced --untracked --crate-name "$1" --output "$2.typing" \
        "${common[@]}" "${logic[@]}" "${contracts[@]}" "$2.theorem"
    echo "PASS $1 theorem and typing ($2)"
}
default_proof=Lib.antt=tests/native_effects/frames/proofs/Lib.antt
library() {
    local name=$1 src=$2 base="$out/$1" file
    local specs=() proofs=()
    if [[ $name = rattle_service ]]; then
        for file in "$out"/service/specs/*.antt; do specs+=(--antt "${file##*/}=$file"); done
        for file in "$out"/service/proofs/*.antt; do proofs+=(--antt "${file##*/}=$file"); done
    else
        proofs+=(--antt "$default_proof")
    fi
    "$rattle" interface --crate-name "$name" --output "$base.rti" --codegen-output "$base.rtc" \
        "${common[@]}" "${interfaces[@]}" "$src"
    "$rattle" contracts --crate-name "$name" --output "$base.contracts" "${common[@]}" \
        "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" "${specs[@]}" --untracked "$src"
    theorem "$name" "$base" "$src" --contracts "$base.contracts" "${proofs[@]}"
    typing "$name" "$base"
    add_dep "$base"
}
if [[ ${1:-} = --exports ]]; then
    base=${2:?directory with the current service build}/rattle_service
    for ext in rti rtc contracts theorem typing; do test -s "$base.$ext"; done
    add_dep "$base"
else
    service=${1:?absolute path to the rattle-service checkout}
    git -C "$service" rev-parse HEAD
    git -C "$service" archive HEAD service | tar -xC "$out"
    # Match the R3 current/service fixture. Only Holding is used here.
    printf '\npub use holding::Holding;\npub use then::Then;\n' >>"$out/service/src/lib.rt"
    library rattle_service "$out/service/src/lib.rt"
fi
library suspension "$here/suspension.rt"
fixtures=$here
if [[ ${PROTOCOL:-0} = 1 ]]; then
    library effects effects/src/lib.rt
    library forwarding "$here/protocol.rt"
    fixtures=$out
    for name in client async; do
        sed '/^use forwarding::forward;/a use effects::forward::{Cancel, Resume};' "$here/$name.rt" >"$out/$name.rt"
    done
else
    library forwarding "$here/forwarding.rt"
fi

# Each client is checked independently against the same two frame interfaces.
for name in client async; do
    proof=$default_proof
    if [[ $name = async ]]; then proof="Lib.antt=$here/Lib.antt"; fi
    theorem client "$out/$name" "$fixtures/$name.rt" --antt "$proof"
    typing client "$out/$name"
done

reject() {
    local label=$1 edit=$2 expected=$3 fixture=${4:-client} proof=$default_proof
    local src="$out/$1.rt" log="$out/$1.log"
    if [[ $fixture = async ]]; then proof="Lib.antt=$here/Lib.antt"; fi
    sed "$edit" "$fixtures/$fixture.rt" >"$src"
    if cmp -s "$src" "$fixtures/$fixture.rt"; then
        echo "Mutation no longer applies for $label" >&2
        exit 1
    fi
    if theorem client "$out/$label" "$src" --antt "$proof" >"$log" 2>&1; then
        echo "Unexpected acceptance of $label" >&2
        exit 1
    fi
    if ! grep -Fq "$expected" "$log" || [[ $(grep -c '^error:' "$log") != 1 ]]; then
        cat "$log" >&2
        exit 1
    fi
    echo "PASS rejected $label"
}
reject lost '/pending.cancel();/d' "can't be dropped"
reject twice '/pending.cancel();/a\    pending.cancel();' 'may have been moved'
reject child_loan '/pending.cancel();/i\    *state = 0;' 'assigned while it is borrowed'
reject caller_loan '/pending.cancel();/i\    *status = 0;' 'assigned while it is borrowed'
reject silent '/^pub fn stop</a\    effects {}' 'goal cancel-allowed,'
reject rollback 's/state.new ≡ progress/state.new ≡ state.old/' 'goal returns-clause-unnamed-2,'
reject across_await '/let active = pending.resume/i\    Pause { seen: false }.await;' "can't be dropped" async
