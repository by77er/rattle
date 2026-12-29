#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run in rattle/ against core built by the development compiler.
set -euo pipefail
root=tests/native_effects/protocol
compiler=${RATTLE:-build/effects}
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
mapfile -t logic <"${RATTLE_LOGIC_ARGS:-compiler/cli/requests/tests/logic.args}"
host=("${logic[@]:0:${#logic[@]}-2}" --logic RattleLinuxHost=logic/linux/host/src
      --checked-logic bazel-bin/bazel/checked_linux_logic)
host[1]=bazel-bin/bazel/linux_logic.hashes
common=(--threads 1 --library-crates core)
core=bazel-bin/library/core/core
base_proof=(--antt Lib.antt=effects/proofs/Lib.antt)

deps() {
    headers=()
    contracts=()
    theorems=()
    for base in "$core" "$@"; do
        headers+=(--interface "$base.rti" --codegen-interface "$base.rtc")
        contracts+=(--contracts "$base.contracts")
        theorems+=("$base.theorem")
    done
}

library() {
    local name=$1 src=$2 base=$out/$1
    shift 2
    local flags=(--crate-name "$name" "${common[@]}")
    "$compiler" interface "${flags[@]}" "${headers[@]}" --output "$base.rti" --codegen-output "$base.rtc" "$src"
    local proof=("${logic[@]}" "${headers[@]}" "${contracts[@]}" --untracked)
    "$compiler" contracts "${flags[@]}" "${proof[@]}" --output "$base.contracts" "$src"
    "$compiler" theorem --sliced "${flags[@]}" "${proof[@]}" --contracts "$base.contracts" \
        --output "$base.theorem" "$@" "$src"
    "$compiler" typing --sliced "${flags[@]}" "${logic[@]}" "${contracts[@]}" \
        --output "$base.typing" "$base.theorem"
    echo "PASS $name theorem and typing"
}

prove() {
    "$compiler" theorem --crate-name protocol "${common[@]}" "${logic[@]}" "${headers[@]}" \
        "${contracts[@]}" --untracked --output "$out/$1.theorem" "${base_proof[@]}" "$2"
}

deps
library resumable effects/resumable/src/lib.rt --antt Lib.antt=effects/resumable/proofs/Lib.antt \
    --antt Invariants.antt=effects/resumable/proofs/Invariants.antt
deps "$out/resumable"
src=$root/checkout.rt
prove protocol "$src"
"$compiler" typing --crate-name protocol "${common[@]}" "${logic[@]}" "${contracts[@]}" \
    --output "$out/protocol.typing" "$out/protocol.theorem"
"$compiler" verdict --crate-name protocol --threads 1 "${host[@]}" --output "$out/protocol" \
    "${theorems[@]}" "$out/protocol.theorem"
[[ ! -e "$out/protocol.axioms" ]]
timeout 15 "$out/protocol"
echo "PASS protocol theorem, typing, native verdict and nine execution paths"

reject() {
    local name=$1 edit=$2 diagnostic=$3
    sed "$edit" "$src" >"$out/$name.rt"
    if cmp -s "$src" "$out/$name.rt" || prove "$name" "$out/$name.rt" >"$out/$name.log" 2>&1 ||
        ! grep -Fq "$diagnostic" "$out/$name.log"; then
        echo "Unexpected result for $name" >&2
        head "$out/$name.log" >&2
        exit 1
    fi
    echo "PASS rejected $name"
}

reject flipped_reply 's/k.resume(allowed)/k.resume(!allowed)/' 'authorization-returns'
reject duplicate_reply 's/k.resume(allowed)/{ let sent = k.resume(allowed); let _again = k.resume(allowed); sent }/' 'may have been moved'
reject twice '/let token = approve/a\    let _duplicate = persistence(token);' 'may have been moved'
reject alias '/let action = checkout/a\    book.held = 0;' 'assigned while it is borrowed'
reject no_release 's/self.book.held = 0;/self.book.held = self.amount;/' 'impl-Drop-for-Reservation-drop-returns-goal'
reject decline 's/if !approved {/if approved {/' 'goal approve-token-requires'
reject stale 's/pending.approved = true;/pending.approved = false;/' 'goal persist-requires'
reject missing_hold 's/book.held = amount;/book.held = 0;/' 'goal persist-requires'
reject early_payment '/let saved = port.request(request)/i\    pending.saved = true;' 'goal await-saved-canceled'
reject wrong_amount 's/storing: true, amount }/storing: true, amount: 1 }/' 'persistence-returns-goal'
reject forgot_void '/let saved = port.request/,/pending.saved = saved/s/pending.awaiting = false;/pending.awaiting = !saved;/' 'persist-returns-goal'
