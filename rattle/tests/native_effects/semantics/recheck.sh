#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Recheck the model and, on request, the nested coroutine verdict with both kernels.
set -euo pipefail
cd "$(dirname "$0")/../../.."
if (( $# < 1 || $# > 2 )) || [[ ${2:-} != "" && $2 != --native ]]; then
    echo "usage: bash tests/native_effects/semantics/recheck.sh NEW_OUTPUT [--native]" >&2
    exit 2
fi
mkdir -- "$1"
out=$(realpath "$1")
antt=$(realpath -e "${ANTT:-build/antt}")
checker=$(realpath -e "${ANTT_CORE:-build/cargo/release/antt-core}")
git rev-parse HEAD >"$out/revision"
sha256sum "$antt" "$checker" >"$out/tools"
dir=tests/native_effects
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

check abstract 4 --allow-native-ext nat --show effects.Lower.correct \
    --show effects.Suspension.exact --show effects.Suspension.verified \
    --show effects.Suspension.cancel_all "$out/model"

if [[ ${2:-} == --native ]]; then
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
        --show TreeBudget.sites_8531378633731166868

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
        --show Rattle-refinement-crate-proofs.refine \
        --show Rattle-refinement-crate-proofs.transaction-returns
fi
git rev-parse HEAD | cmp - "$out/revision"
cp "$out/revision" "$out/passed"
