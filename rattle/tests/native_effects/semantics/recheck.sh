#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Recheck the model and, on request, the example verdicts with both kernels.
set -euo pipefail
cd "$(dirname "$0")/../../.."
if (( $# < 1 || $# > 2 )) || [[ ${2:-} != "" && $2 != --native && $2 != --checkout && $2 != --all ]]; then
    echo "usage: bash tests/native_effects/semantics/recheck.sh NEW_OUTPUT [--native|--checkout|--all]" >&2
    exit 2
fi
clean_sources() {
    if [[ -n $(git status --porcelain --untracked-files=all) ]]; then
        echo 'rechecking a recorded revision requires a clean tree' >&2
        exit 1
    fi
}
clean_sources
mkdir -- "$1"
out=$(realpath "$1")
antt=$(realpath -e "${ANTT:-build/antt}")
checker=$(realpath -e "${ANTT_CORE:-build/cargo/release/antt-core}")
git rev-parse HEAD >"$out/revision"
sha256sum "$antt" "$checker" >"$out/tools"
dir=tests/native_effects
# The setup action names its toolchain directory RATTLE. Use the executable
# whose hash this script records, as in check-project.sh.
export RATTLE="$PWD/build/effects"
ANTT_CACHE_DIR="$out/model" "$antt" check -j 2 "$dir/semantics/src" >"$out/elaboration.log" 2>&1 ||
    { tail -c 1200 "$out/elaboration.log" >&2; exit 1; }

check() {
    local name=$1 count=$2 log="$out/$1.listing"
    shift 2
    "$checker" --kernel both --hashes "$@" >"$log" 2>&1 ||
        { tail -c 1200 "$log" >&2; exit 1; }
    grep -Fxq 'kernel: new' "$log"
    grep -Fxq 'kernel: proved' "$log"
    grep -Fxq passed "$log"
    [[ $(grep -c '^-- it rests on .*; axioms: none$' "$log") == "$count" ]]
    ! grep -Eq 'not checked: [1-9]' "$log" || return 1
    grep -E '^kernel:|^checked:|^-- content hash of the statement of |^-- it rests on |^passed$' "$log" |
        tee "$out/$name.summary"
}

check abstract 73 --allow-native-ext nat --show effects.Lower.correct \
    --show effects.Suspension.exact --show effects.Suspension.verified \
    --show effects.Suspension.cancel_all \
    --show effects.Direct.checked --show effects.Mixed.resume_checked \
    --show effects.Mixed.verified --show effects.Mixed.no_spin \
    --show effects.Mixed.cancel_trace --show effects.Mixed.unpolled \
    --show effects.Continuations.fresh \
    --show effects.Continuations.delimiter \
    --show effects.Continuations.transformed \
    --show effects.Continuations.shadowed \
    --show effects.Continuations.interrupted_clause \
    --show effects.Continuations.reversed_guards \
    --show effects.Continuations.silent \
    --show effects.Continuations.silent_cost \
    --show effects.Continuations.relayed \
    --show effects.Continuations.refusal \
    --show effects.Delimiters.shadow \
    --show effects.Delimiters.fallback \
    --show effects.Delimiters.outside \
    --show effects.Delimiters.reinstated \
    --show effects.Delimiters.single_publication \
    --show effects.Delimiters.resume_lookup \
    --show effects.Delimiters.bypass_sibling \
    --show effects.Delimiters.distinct_instances \
    --show effects.Delimiters.resumed_shadow \
    --show effects.Delimiters.served \
    --show effects.Observations.cleanup_log \
    --show effects.Observations.polls \
    --show effects.Observations.silent \
    --show effects.Observations.order \
    --show effects.Observations.project \
    --show effects.Observations.direct_releases \
    --show effects.Visits.balance \
    --show effects.Visits.ledger \
    --show effects.LocalTransfer.no_recharge \
    --show effects.LocalTransfer.once \
    --show effects.LocalTransfer.bounded \
    --show effects.LocalTransfer.exact \
    --show effects.LocalTransfer.silent \
    --show effects.LocalTransfer.forwarded_reply \
    --show effects.LocalTransfer.forwarded_refusal \
    --show effects.LocalTransfer.insufficient \
    --show effects.Visits.fresh \
    --show effects.Visits.issued \
    --show effects.Visits.newer \
    --show effects.Visits.current \
    --show effects.Visits.terminal \
    --show effects.Visits.required \
    --show effects.Visits.repeated \
    --show effects.Visits.stale \
    --show effects.Visits.repoll \
    --show effects.Permit.terminal \
    --show effects.Permit.once \
    --show effects.Permit.accepts \
    --show effects.Permit.must_resume \
    --show effects.Permit.twice \
    --show effects.Permit.stale \
    --show effects.Permit.moved \
    --show effects.FramePlan.initial \
    --show effects.FramePlan.example \
    --show effects.FrameCheck.sound \
    --show effects.FrameCheck.accepted \
    --show effects.FrameCheck.missing_site \
    --show effects.FrameCheck.unknown_local \
    --show effects.FrameCheck.aliased_home \
    --show effects.FrameCheck.overwritten_reply \
    --show effects.FrameCheck.bad_reply \
    --show effects.FrameCheck.reused_label \
    --show effects.FrameCheck.changed_instance "$out/model"

if [[ ${2:-} == --native || ${2:-} == --all ]]; then
    ANTT="$antt" ANTT_CORE="$checker" python3 -B "$dir/continuations/erasure/check.py" --kernels \
        >"$out/erasure.log" 2>&1 || { tail -c 1400 "$out/erasure.log" >&2; exit 1; }
    sed -n '/^kernel: new$/,/^passed$/p' "$out/erasure.log" | tee "$out/erasure.summary"
    # The same input and proof module paths as correspondence/check.sh.
    mkdir -p "$out/input"/{src,proofs}
    cp "$dir/resumable/nested.rt" "$out/input/src/"
    cp "$dir/correspondence/proofs/"*.antt "$dir/semantics/src/Trees.antt" "$out/input/proofs/"
    sed 's/from effects\.Trees/from Rattle.app.crate.proofs.Trees/' \
        "$dir/semantics/src/Suspension.antt" >"$out/input/proofs/Suspension.antt"
    b=$out/bundle
    python3 -B compiler/cli/scoped/check.py --core --suspend --native -o "$b" "app=$out/input/src/nested.rt"
    timeout 15 "$b/checked/app"
    sha256sum build/effects bazel-bin/compiler/cli/requests/requests "$b/checked/app" >>"$out/tools"
    recheck_verdict() {
        local name=$1 crate=$2 folder=$3
        shift 3
        # The verdict rechecks typing under the final limits. Its modules
        # replace the separate typing steps, which have the same names.
        check "$name" "$((1 + $# / 2))" -j "${JOBS:-2}" --process-memory "${PROCESS_MEMORY:-9GiB}" \
            --step-limit 400000000000 --memory-limit 256GiB --arena-nodes 4000000000 \
            --allow-native-ext nat,char,string --allow-axioms Prim.Axiom.lem,Prim.Axiom.ac \
            --show Program.theorem "$@" \
            bazel-bin/bazel/checked_linux_logic bazel-bin/library/core/core.{contracts,theorem}.cache \
            "$folder"/resumable/resumable.{contracts,theorem}.cache \
            "$folder/$crate/$crate.theorem.cache" "$folder/checked/app.cache"
    }
    recheck_verdict application app "$b" \
        --show Rattle-app-crate-proofs.Bridge.match_tree \
        --show Rattle-app-crate-proofs.Bridge.bounded \
        --show TreeBudget.sites_8531378633731166868 \
        --show TreeBudget.port_operand_2 \
        --show TreeBudget.channel_pair_4 \
        --show TreeBudget.typed_8531378633731166868 \
        --show TreeBudget.resumes_8531378633731166868 \
        --show TreeBudget.binding_8531378633731166868 \
        --show TreeBudget.entry_8531378633731166868 \
        --show TreeBudget.cancel_storage_8531378633731166868

    mkdir "$out/reservation"
    python3 -B - "$out/reservation" <<'PYTHON'
from pathlib import Path
import sys
sys.path.insert(0, 'tests/native_effects/refinement')
from check import assemble
assemble(Path(sys.argv[1]))
PYTHON
    c=$out/transaction
    python3 -B compiler/cli/scoped/check.py --core --suspend --native -o "$c" \
        "refinement=$out/reservation/src/main.rt"
    timeout 15 "$c/checked/app"
    sha256sum "$c/checked/app" >>"$out/tools"
    recheck_verdict reservation refinement "$c" \
        --show Rattle-refinement-crate-proofs.Endpoint.refine \
        --show Rattle-refinement-crate-proofs.admission-returns \
        --show Rattle-refinement-crate-proofs.transaction-returns \
        --show TreeBudget.port_operand_0 \
        --show TreeBudget.channel_pair_1 \
        --show TreeBudget.charge_operand_0 \
        --show Rattle-refinement-crate-proofs.mandatory-returns \
        --show TreeBudget.typed_6179645482965663227 \
        --show TreeBudget.resumes_6179645482965663227 \
        --show TreeBudget.binding_6179645482965663227 \
        --show TreeBudget.entry_6179645482965663227 \
        --show TreeBudget.cancel_storage_6179645482965663227
fi
if [[ ${2:-} == --checkout || ${2:-} == --all ]]; then
    # Recompile the exact checked input to retain the application and
    # verdict caches, which the policy command normally discards.
    src=$dir/checkout/src/main.rt
    driver=(python3 -B compiler/cli/scoped/check.py --core --infer-allowances)
    "${driver[@]}" --policy "$dir/checkout/deterministic.json" -o "$out/policy" "checkout=$src"
    "${driver[@]}" -o "$out/direct" "checkout=$src"
    cmp "$out/policy/checkout/src/main.rt" "$out/direct/checkout/src/main.rt"
    mapfile -t logic <compiler/cli/requests/tests/logic.args
    host=("${logic[@]:0:${#logic[@]}-2}" --logic RattleLinuxHost=logic/linux/host/src
          --checked-logic bazel-bin/bazel/checked_linux_logic)
    host[1]=bazel-bin/bazel/linux_logic.hashes
    build/effects verdict --threads 2 --crate-name checkout --output "$out/checkout" \
        --antt "Lib.antt=$out/policy/checked/Lib.antt" "${host[@]}" \
        bazel-bin/library/core/core.theorem "$out/direct/checkout/checkout.theorem" \
        2>"$out/checkout.log" || { tail -c 1200 "$out/checkout.log" >&2; exit 1; }
    grep -Fxq 'note: request proof checked without additional axioms' "$out/checkout.log"
    [[ ! -e "$out/checkout.axioms" ]]
    cmp "$out/checkout" "$out/policy/checked/app"
    timeout 15 "$out/checkout"
    sha256sum build/effects bazel-bin/compiler/cli/requests/requests "$out/checkout" \
        "$out/policy/checked/Lib.antt" >>"$out/tools"
    check checkout 5 -j "${JOBS:-2}" --process-memory "${PROCESS_MEMORY:-9GiB}" \
        --step-limit 400000000000 --memory-limit 256GiB --arena-nodes 4000000000 \
        --allow-native-ext nat,char,string --allow-axioms Prim.Axiom.lem,Prim.Axiom.ac \
        --show Program.theorem --show TreeBudget.linux0 --show TreeBudget.linux1 \
        --show TreeBudget.linux2 --show TreeBudget.linux3 \
        bazel-bin/bazel/checked_linux_logic bazel-bin/library/core/core.{contracts,theorem}.cache \
        "$out/direct/checkout/checkout.theorem.cache" "$out/checkout.cache"
fi
clean_sources
sha256sum --check --quiet "$out/tools"
git rev-parse HEAD | cmp - "$out/revision"
cp "$out/revision" "$out/passed"
