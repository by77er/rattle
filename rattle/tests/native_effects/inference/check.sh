#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
cd "$(dirname "$0")/../../.."
dir=tests/native_effects/inference
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
check=(python3 -B compiler/cli/scoped/check.py --core --infer-allowances)
provider="$dir/provider.rt"
client="$dir/client.rt"
"${check[@]}" --native provider="$provider" app="$client" -o "$out/base"
"$out/base/checked/app"
python3 -B - "$out/base" <<'PY'
import json
import sys
from pathlib import Path
root = Path(sys.argv[1])
p, c = [json.loads((root/k/'inference.json').read_text()) for k in ('provider','app')]
rule = p['dispatch']['clause']
assert 'record-allows this-call rattle_scope_arg0 value' in rule and 'reset' not in rule
assert all(f'-Fn.call-allows this-call {x} value' in rule for x in ('first', 'second'))
assert c['routed']['kind'] == 'explicit'
assert c['main']['kind'] == 'unknown'
PY

reject() {
    local name=$1 p=$2 c=$3 goal=${4:-dispatch-allowed}
    if "${check[@]}" provider="$p" app="$c" -o "$out/$name" >"$out/$name.log" 2>&1 ||
        [[ -e "$out/$name" ]] || ! grep -Fq 'checking provider::dispatch' "$out/$name.log" ||
        ! grep -Fq "goal $goal," "$out/$name.log"; then
        head -c 1300 "$out/$name.log" >&2
        exit 1
    fi
    echo "PASS rejected $name"
}

sed 's/ ∪ (G-Fn.call-allows this-call second value)//' "$client" >"$out/left.rt"
reject missing_second "$provider" "$out/left.rt"
sed 's/(F-Fn.call-allows this-call first value) ∪ //' "$client" >"$out/right.rt"
reject missing_first "$provider" "$out/right.rt"
sed 's/second value) }/second 0) }/' "$client" >"$out/wrong.rt"
reject different_argument "$provider" "$out/wrong.rt"
sed '/perform Audit.record/a\    perform Audit.reset();' "$provider" >"$out/reset.rt"
reject extra_method "$out/reset.rt" "$client"
sed 's/effects {}/effects { panics }/' "$provider" >"$out/drop.rt"
reject hidden_destructor "$out/drop.rt" "$client" drop-_guard-allowed
"${check[@]}" app="$dir/forward.rt" -o "$out/forward"
sed 's/External => Silent/External => Fallible/' "$dir/forward.rt" >"$out/leak.rt"
if "${check[@]}" app="$out/leak.rt" -o "$out/leak" >"$out/leak.log" 2>&1 ||
    [[ -e "$out/leak" ]] || ! grep -Fq 'goal redirect-allowed,' "$out/leak.log"; then
    head -c 1300 "$out/leak.log" >&2
    exit 1
fi
echo 'PASS rejected lost outer permission'
