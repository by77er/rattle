#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Use the matching producer logs printed by compare.sh.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
logs=$(realpath "${1:?pass the compare.sh log directory}")
export RATTLE_ROOT=${RATTLE_ROOT:-$(realpath "$here/../../../rattle")}
export RATTLE=${RATTLE:-build/effects}
export RATTLE_LOGIC_ARGS=${RATTLE_LOGIC_ARGS:-compiler/cli/requests/tests/logic.args}
cd "$RATTLE_ROOT"
grep -Fxq 'current/service passed theorem and typing' "$logs/current-service.log"
read -r service <"$logs/current-service.log"
out=$(mktemp -d)
echo "R4 logs in $out"
sha256sum "$RATTLE"
check() {
    local name=$1
    shift
    if "$@" >"$out/$name.log" 2>&1; then
        echo "PASS $name"
    else
        echo "FAIL $name" >&2
        tail -25 "$out/$name.log" >&2
        return 1
    fi
}
# Four independent groups. The service runs use the same public contracts.
check forwarding bash tests/native_effects/forwarding/variants.sh &
pids=($!)
check guards bash tests/native_effects/guards/variants.sh &
pids+=($!)
check async bash "$here/r4-async/check.sh" "$logs" &
pids+=($!)
check manual env PROTOCOL=0 bash "$here/r4-service/check.sh" --exports "$service" &
pids+=($!)
status=0
wait "${pids[1]}" || status=1
check protocol env PROTOCOL=1 bash "$here/r4-service/check.sh" --exports "$service" || status=1
for i in 0 2 3; do
    wait "${pids[i]}" || status=1
done
exit "$status"
