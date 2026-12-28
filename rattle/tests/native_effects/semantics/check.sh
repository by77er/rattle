#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
case "${1:-}" in
    ""|--native) ;;
    *) echo "usage: bash check.sh [--native]" >&2; exit 2 ;;
esac
cd "$(dirname "$0")"
antt=${ANTT:-../../../build/antt}
python3 -B -m unittest discover -v
"$antt" check -j 2 --no-cache src

# Make sure a checker error for the wrong reason cannot pass this test.
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mkdir "$tmp/src"
python3 -B - "$tmp" <<'PY'
import json
from pathlib import Path
import sys

out = Path(sys.argv[1])
project = json.loads(Path("antt-project.json").read_text())
project["mounts"] = {k: str(Path(v).resolve()) for k, v in project["mounts"].items()}
(out / "antt-project.json").write_text(json.dumps(project))
(out / "src/Lib.antt").write_text(Path("src/Trees.antt").read_text() + """
pub wrong_count : cost replay (λ _. 1) (λ _. 0) program ≡ 2
wrong_count = refl

pub wrong_response : Tree Demo Response ℕ
wrong_response = ask read (λ r. done (cond r 1 0))
""")
PY
if "$antt" check -j 2 --no-cache "$tmp/src" >"$tmp/refusal" 2>&1; then
    echo "unexpected acceptance of wrong count or response type" >&2
    exit 1
fi
for goal in wrong_count wrong_response; do
    grep -Fq "TypeMismatch: in \`$goal\`:" "$tmp/refusal" || {
        cat "$tmp/refusal" >&2
        exit 1
    }
    echo "PASS rejected $goal"
done

python3 -B account.py retries.json --emit "$tmp/Policy.antt" >"$tmp/report.json"
echo "PASS checked the retry plan, worker, cancellation and per-instance limits"

python3 -B source.py provider=../scoped/provider.rt app=../scoped/client.rt -o "$tmp/provider"
python3 -B - "$tmp/provider" <<'PY'
from pathlib import Path
import json
import sys
out = Path(sys.argv[1])
if json.loads((out/"policy.json").read_text()) != json.loads(Path("../scoped/observe.json").read_text()):
    sys.exit("inferred and native Tap limits differ")
PY
echo "PASS checked direct source skeleton and matched the native Tap policy"

if [[ ${1:-} == --native ]]; then
    check=(python3 -B ../../../compiler/cli/scoped/check.py --core)
    pair=(provider=../scoped/provider.rt app=../scoped/client.rt)
    "${check[@]}" "${pair[@]}" --policy "$tmp/provider/policy.json" -o "$tmp/native"
    "$tmp/native/checked/app"
    echo "PASS native verdict from inferred policy"
    # The result is unchanged. A silent second request still costs one.
    sed 's/read(42)/read(read(42))/' ../scoped/client.rt >"$tmp/extra.rt"
    if cmp -s "$tmp/extra.rt" ../scoped/client.rt; then
        echo "mutation no longer applies" >&2
        exit 1
    fi
    if "${check[@]}" provider=../scoped/provider.rt app="$tmp/extra.rt" \
        --policy "$tmp/provider/policy.json" -o "$tmp/extra" >"$tmp/log" 2>&1 ||
       [[ -e $tmp/extra ]] || ! grep -Fq 'cost ≤ 1' "$tmp/log"; then
        cat "$tmp/log" >&2
        echo "unexpected result for an extra request under the original cap" >&2
        exit 1
    fi
    echo "PASS rejected a second silent request under the original native bound"
fi
