#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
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
