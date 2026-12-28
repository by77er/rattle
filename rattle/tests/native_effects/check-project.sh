#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run after building the development compiler, logic, request extractor and inputs.
set -euo pipefail
if (( $# < 1 || $# > 2 )); then
    echo 'usage: bash tests/native_effects/check-project.sh NEW_LOG_DIR [LIBRARY_PARENT]' >&2
    exit 2
fi
mkdir -- "$1"
out=$(realpath "$1")
libraries=${2:+$(realpath -e "$2")}
cd "$(dirname "$0")/../.."
export RATTLE="$PWD/build/effects" ANTT="${ANTT:-$PWD/build/antt}"
export RATTLE_LOGIC_ARGS=$PWD/compiler/cli/requests/tests/logic.args
export PYTHONDONTWRITEBYTECODE=1
ANTT=$(realpath -e "$ANTT")
export CORRESPONDENCE_TOOL="${CORRESPONDENCE_TOOL:-$PWD/bazel-bin/tests/native_effects/correspondence/correspondence}"
revision=$(git rev-parse HEAD)
snapshot() {
    git status --porcelain --untracked-files=all
    git diff HEAD --binary | sha256sum
    sha256sum "$RATTLE" "$ANTT" bazel-bin/compiler/cli/requests/requests "$CORRESPONDENCE_TOOL"
}
echo "$revision" >"$out/revision"
snapshot >"$out/start"
run() {
    local name=$1
    shift
    printf '%q ' "$@" >>"$out/commands"
    printf '\n' >>"$out/commands"
    echo "Checking $name"
    "$@" >"$out/$name.log" 2>&1 || {
        tail -c 2400 "$out/$name.log" >&2
        echo "See $out/$name.log" >&2
        exit 1
    }
    echo "$name" >>"$out/passed"
}
dir=tests/native_effects
run tracker python3 -B "$dir/progress.py"
run semantics bash "$dir/semantics/check.sh" --native
run allowances python3 -B compiler/cli/scoped/test_allowances.py
run enforcement bash compiler/cli/requests/tests/enforce.sh
run inference bash "$dir/inference/check.sh"
run resolution python3 -B "$dir/scoped/mir.py"
run frames python3 -B "$dir/scoped/frame_mir.py"
run nesting bash "$dir/nesting/check.sh" --native
run scoped bash "$dir/scoped/check.sh" --native
run substitution bash "$dir/substitution/check.sh" --native
run resumable bash "$dir/resumable/check.sh"
run correspondence bash "$dir/correspondence/check.sh"
run refinement python3 -B "$dir/refinement/check.py" --native
run disposal bash "$dir/disposal/check.sh"
run answers bash "$dir/answers/check.sh" --native
run storage bash "$dir/resumable/storage.sh"
run multishot bash "$dir/multishot/check.sh" --native
run checkout bash "$dir/checkout/check.sh" --native
run protocol bash "$dir/protocol/check.sh"
run ledger bash "$dir/protocol/ledger.sh"
run threaded bash "$dir/resumable/threaded.sh" --extended
if [[ -n "$libraries" ]]; then
    run admissions python3 -B ../docs/effect-design/evidence/composable/measure.py \
        "$libraries" --output "$out/admissions.json" --timing
    run rewrites python3 -B ../docs/effect-design/evidence/composable/rewrites.py \
        "$libraries" --output "$out/rewrites.json"
    run economy python3 -B ../docs/effect-design/evidence/composable/economy.py \
        "$libraries" --reference "$out/rewrites.json" --output "$out/economy.json"
    run permissions python3 -B ../docs/effect-design/evidence/composable/permissions.py \
        "$libraries" --output "$out/permissions.json"
    run workload python3 -B "$dir/workload/check.py" "$libraries" --native
    run steady python3 -B ../docs/effect-design/evidence/composable/steady.py \
        "$libraries" --baseline "$out/admissions.json" --output "$out/steady.json"
fi
snapshot >"$out/end"
if [[ $(git rev-parse HEAD) != "$revision" ]] || ! cmp "$out/start" "$out/end"; then
    echo "Workspace changed during the checks. Individual results only in $out" >&2
    exit 1
fi
echo "$revision" >"$out/complete"
echo "Selected suites passed. See $out/passed and $out/start for scope and working tree state."
