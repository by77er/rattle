#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Reuse the verified producer exports from the R3 comparison.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
logs=$(realpath "${1:?pass the compare.sh logs directory}")
export RATTLE_ROOT=${RATTLE_ROOT:-$(realpath "$here/../../../rattle")}
export RATTLE=${RATTLE:-build/effects}
export RATTLE_LOGIC_ARGS=${RATTLE_LOGIC_ARGS:-compiler/cli/requests/tests/logic.args}
cd "$RATTLE_ROOT"
grep -Fxq 'current/service passed theorem and typing' "$logs/current-service.log"
read -r service <"$logs/current-service.log"
out=$(mktemp -d)
echo "R5 logs in $out"
sha256sum "$RATTLE"
check() {
    local name=$1
    shift
    if "$@" >"$out/$name.log" 2>&1; then
        echo "PASS $name"
    else
        echo "FAIL $name" >&2
        tail -20 "$out/$name.log" >&2
        return 1
    fi
}
check settlement bash tests/native_effects/settlement/variants.sh &
ledger=$!
check credits bash tests/native_effects/credits/variants.sh &
mutex=$!
check async bash "$here/r5-async/check.sh" "$logs" &
runtime=$!
check service bash "$here/r5-service/check.sh" "$service" &
manual=$!
status=0
check graph python3 -B "$here/r5-storage/explore.py" || status=1
check storage python3 -B "$here/r5-storage/check.py" || status=1
wait "$manual" || status=1
check metered bash "$here/r5-service/metered.sh" "$service" || status=1
for pid in "$ledger" "$mutex" "$runtime"; do
    wait "$pid" || status=1
done
exit "$status"
