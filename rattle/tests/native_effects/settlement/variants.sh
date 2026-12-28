#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
root=tests/native_effects/settlement
out=$(mktemp -d)
echo "Settlement logs in $out"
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
    if [[ $name != effects ]]; then return 0; fi
    interfaces+=(--interface "$base.rti" --codegen-interface "$base.rtc")
    contracts+=(--contracts "$base.contracts")
}
# Mutants use the original crate name and exported contracts. Each
# theorem has its own output and cache so a stale success cannot mask it.
reject() {
    local name=$1 label=$2 src=$out/$2.rt log=$out/$2.log
    sed "$3" "$root/$name.rt" >"$src"
    if cmp -s "$src" "$root/$name.rt"; then
        echo "Unchanged $label" >&2
        exit 1
    fi
    if "$RATTLE" theorem --sliced --crate-name "$name" --output "$out/$label.theorem" --untracked \
        "${common[@]}" "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" \
        --contracts "$out/$name.contracts" --antt Lib.antt=effects/proofs/Lib.antt "$src" >"$log" 2>&1; then
        echo "Unexpected acceptance of $label" >&2
        exit 1
    fi
    if ! grep -Fq "$4" "$log"; then
        head -18 "$log" >&2
        exit 1
    fi
    echo "PASS rejected $label"
}
prove effects effects/src/lib.rt
prove handoff "$root/handoff.rt"
prove settlement "$root/settlement.rt"
reject settlement lookup 's/Absent => (),/Absent => self.held = 0,/' "goal returns-clause-unnamed-8,"
reject settlement unfenced 's/if self.fenced {/if self.stopped {/' "goal returns-clause-unnamed-7,"
reject settlement late 's/ \&\& !self.fenced//' "goal invariant_of-self-2,"
reject settlement no_approval 's/!self.approved || //' "goal invariant_of-self,"
reject settlement overbook 's/self.original - self.right.held/self.original/' "goal invariant_of-self,"
reject settlement altered 's/ \&\& amount == self.amount//' "goal returns-clause-unnamed-13,"
reject settlement double 's/self.sent += 1;/self.sent += 2;/' "goal returns-clause-unnamed-3,"
reject handoff reused '/retry.resume(());/a\    retry.resume(());' "may have been moved"
reject handoff discarded '/original.cancel();/d' "can't be dropped"
reject handoff lost_quota 's/quota.finish()/0/' "can't be dropped"
interfaces+=(--interface "$out/settlement.rti" --codegen-interface "$out/settlement.rtc")
contracts+=(--contracts "$out/settlement.contracts")
prove client "$root/client.rt"
reject client premature 's/refused().close()/pending().close()/' "goal close-requires,"
reject client stale '/pub fn delayed/,/^}/s/order.step(false, Fence);/order.step(false, Absent); assert!(order.reserve(true));/' "goal assert!abort-else-reserve-allowed,"

# Workers need std and effects, independent of the order model.
common=(--threads 1 --library-crates core,os,access,global,alloc,heap,std)
interfaces=()
contracts=()
for name in core os access global alloc heap std; do
    base=bazel-bin/library/$name/$name
    interfaces+=(--interface "$base.rti" --codegen-interface "$base.rtc")
    contracts+=(--contracts "$base.contracts")
done
interfaces+=(--interface "$out/effects.rti" --codegen-interface "$out/effects.rtc")
contracts+=(--contracts "$out/effects.contracts")
prove workers "$root/workers.rt"
reject workers mixed 's/let b = quota.issue(y)/let b = quota.issue(x)/' "goal returns,"
reject workers reused_worker 's/{ (\*b.resume/{ a.resume(()); (*b.resume/' "may have been moved"
