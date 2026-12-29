#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
case "${1:-}" in
    ""|--native) ;;
    *) echo "usage: bash check.sh [--native]" >&2; exit 2 ;;
esac
cd "$(dirname "$0")"
antt=${ANTT:-../../../build/antt}
python3 -B ../guide.py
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
(out / "src/Lib.antt").write_text("pub mod Bad\n" + Path("src/Trees.antt").read_text() + """
pub wrong_count : cost replay (λ _. 1) (λ _. 0) program ≡ 2
wrong_count = refl

pub wrong_response : Tree Demo Response ℕ
wrong_response = ask read (λ r. done (cond r 1 0))
""")
(out / "src/Bad.antt").write_text("from std.Path use refl\n" + Path("src/Routes.antt").read_text() + """
pub wrong_route : Routed (pass (push 0 1 (push 0 0 empty)) 0 0 ∷ [])
wrong_route = more refl end

-- Outer key 1 selects variable 0. Its sibling would incorrectly supply 1.
pub sibling : Routed [ pass (parallel [ (0, outer 1), (1, slot 1) ] (push 1 0 empty)) 0 1 ]
sibling = more refl end

pub missing_outer : Routed [ pass (parallel [ (0, outer 1), (1, slot 1) ] empty) 0 1 ]
missing_outer = more refl end
""")
PY
if "$antt" check -j 2 --no-cache "$tmp/src" >"$tmp/refusal" 2>&1; then
    echo "unexpected acceptance of wrong count or response type" >&2
    exit 1
fi
for goal in wrong_count wrong_response wrong_route sibling missing_outer; do
    grep -Fq "TypeMismatch: in \`$goal\`:" "$tmp/refusal" || {
        cat "$tmp/refusal" >&2
        exit 1
    }
    echo "PASS rejected $goal"
done

# Erasing a local handler still gives a well-typed target, but changes
# its behavior for an arbitrary caller environment.
cp -r src "$tmp/shadow"
sed -i 's/= lower body (install env)/= lower body env/' "$tmp/shadow/Lower.antt"
mkdir "$tmp/check-lowering"
cp "$tmp/antt-project.json" "$tmp/check-lowering/"
mv "$tmp/shadow" "$tmp/check-lowering/src"
if "$antt" check -j 2 --no-cache "$tmp/check-lowering/src" >"$tmp/lowering.log" 2>&1 ||
    ! grep -Fq 'TypeMismatch: in `correct`' "$tmp/lowering.log"; then
    head -c 1100 "$tmp/lowering.log" >&2
    exit 1
fi
echo "PASS rejected erasure of an installed dictionary"

# Preserve the expression and its state protocol, but underprice the
# long branch. The source-derived plan must reject the claim.
mkdir "$tmp/direct"
cp "$tmp/antt-project.json" "$tmp/direct/"
cp -r src "$tmp/direct/"
sed -i '/^pub combined :/,/^    structure omega/ {s/≤ 3)/≤ 2)/;s/result outline 3/result outline 2/;}' \
    "$tmp/direct/src/Direct.antt"
if "$antt" check -j 2 --no-cache "$tmp/direct/src" >"$tmp/direct.log" 2>&1 ||
    ! grep -Fq 'TacticRefused: in `combined`' "$tmp/direct.log"; then
    head -c 1200 "$tmp/direct.log" >&2
    exit 1
fi
echo "PASS rejected a two-request cap on the three-request branch"

# Change one premise or conclusion at a time. Leave the direct proof intact.
mkdir "$tmp/mixed"
cp "$tmp/antt-project.json" "$tmp/mixed/"
cp -r src "$tmp/mixed/"
reject_model() {
    local pattern=$1 error=$2 theorem=${3:-resume_checked} module=${4:-Mixed}
    sed "$pattern" "src/$module.antt" >"$tmp/mixed/src/$module.antt"
    if "$antt" check -j 2 --no-cache "$tmp/mixed/src" >"$tmp/mixed.log" 2>&1 ||
        ! grep -Fq "$error: in \`$theorem\`" "$tmp/mixed.log"; then
        tail -c 1600 "$tmp/mixed.log" >&2
        exit 1
    fi
    cp "src/$module.antt" "$tmp/mixed/src/"
}
reject_model 's/≤ reserve q$/≤ reserve q + 1/;s/x (reserve q)$/x (reserve q + 1)/' TacticRefused
reject_model 's/(running (k out.0)) out.1/(running (k out.0)) s/g' TypeMismatch
reject_model 's/s n b (parked q gs k) s n b$/s n b (parked q gs k) s n (b + 1)/' TypeMismatch simulate
reject_model 's/(n + (drop g s).1) (b + (drop g s).1)/n (b + (drop g s).1)/' TacticRefused simulate
reject_model 's/^  active (poll _ _ _ _ _ _) = ⊥$/  active (poll _ _ _ _ _ _) = Unit/' TypeMismatch decreases
reject_model 's/^  record_drop (dispose g _ _ _ _) rest = g ∷ rest$/  record_drop (dispose g _ _ _ _) rest = rest/' TypeMismatch prepend
reject_model 's/(drain gs s 0 0, λ t m c path./(drain [] s 0 0, λ t m c path./' TypeMismatch unpolled
reject_model 's/charge (relay _ ∷ tail) = charge tail/charge (relay _ ∷ tail) = suc (charge tail)/' TypeMismatch relayed Continuations
reject_model 's/inner ++ gs/gs ++ inner/' TypeMismatch interrupted_clause Continuations
reject_model 's/inner debit = relay credit refl/inner debit = serve 7/' TypeMismatch bypass_sibling Delimiters
reject_model 's/= wake w ∷ rest$/= rest/' TypeMismatch polls Observations
echo "PASS rejected double charges, reversed cleanup, wrong routing and hidden wakes"
echo "PASS rejected discarding unpolled constructor arguments"
echo "PASS rejected an omitted disposal event"
echo "PASS rejected counting a parked poll as progress"
echo "PASS rejected charging on a wait and omitting the cleanup charge"
echo "PASS rejected an underfunded handler and a stale state on resume"

python3 -B account.py branch.json >"$tmp/branch.json"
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
exports = json.loads((out/"summaries.json").read_text())
assert set(exports) == {'provider::inspect', 'provider::relay', 'app::read', 'app::main'}
for row in exports.values():
    claim = row['provider::Tap::observe']
    assert (claim['cost'], claim['exits']) == (1, 1)
PY
if python3 -B - "$tmp/provider/Policy.antt" >"$tmp/changed" 2>&1 <<'PY'
from account import verify
from pathlib import Path
import sys
text = Path(sys.argv[1]).read_text()
before = 'body0 (1, 1) refl'
assert text.count(before) == 1
verify(text.replace(before, 'body0 (0, 1) refl'))
PY
then
    echo "unexpected acceptance of a cheaper exported summary" >&2
    exit 1
fi
grep -Fq 'in `summary0_0`' "$tmp/changed" || { head -c 1100 "$tmp/changed" >&2; exit 1; }
echo "PASS rejected a cheaper provider summary"
echo "PASS checked direct source skeleton and matched the native Tap policy"

python3 -B - <<'PY'
from pathlib import Path
from route import Audit, certificate, verify
from source import Program

edges = []
for path in ("../scoped/clock.rt", "../scoped/instances.rt", "../scoped/forward.rt", "../scoped/loop.rt", "../checkout/src/main.rt"):
    source = Path(path).read_text()
    candidate = Program(source, "app", [])
    auditor = Audit()
    auditor.check("app", source, candidate.emit(), candidate.summary())
    edges.extend(auditor.edges)
verify(certificate(edges))
print(f"PASS checked {len(edges)} handler arguments in clock, instances, forward, loop and checkout")
PY

if [[ ${1:-} == --native ]]; then
    check=(python3 -B ../../../compiler/cli/scoped/check.py --core)
    pair=(provider=../scoped/provider.rt app=../scoped/client.rt)
    python3 -B ../../../compiler/cli/scoped/lower.py ../scoped/provider.rt --crate provider \
        -o "$tmp/provider.rt" --summary "$tmp/provider.json"
    "${check[@]}" --dep provider ../scoped/provider.rt "$tmp/provider.json" app=../scoped/client.rt --policy "$tmp/provider/policy.json" -o "$tmp/native"
    python3 -B route.py "$tmp/native" "${pair[@]}" --emit "$tmp/Routes.antt"
    (cd ../../.. && python3 -B tests/native_effects/semantics/check_link.py "$tmp/native")
    "$tmp/native/checked/app"
    sed 's/"initial"/"all"/' "$tmp/provider/policy.json" >"$tmp/global.json"
    "${check[@]}" "${pair[@]}" --policy "$tmp/global.json" -o "$tmp/global"
    grep -Fq 'pub survey0' "$tmp/global/checked/Lib.antt"
    "$tmp/global/checked/app"
    cmp "$tmp/global/checked/app" "$tmp/native/checked/app"
    echo "PASS matched global and initial verdicts across both crates"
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
    # Identical final operation names in separate modules have distinct
    # native selectors. Tuple extraction in main is covered by TreeBudget.
    modules=(provider=../scoped/modules.rt app=../scoped/modules_client.rt)
    python3 -B source.py "${modules[@]}" -o "$tmp/modules"
    "${check[@]}" "${modules[@]}" --policy "$tmp/modules/policy.json" -o "$tmp/pair"
    "$tmp/pair/checked/app"
    sed 's/{ (first(), second()) }/{ let _extra = first(); (first(), second()) }/' \
        ../scoped/modules.rt >"$tmp/extra-first.rt"
    if "${check[@]}" provider="$tmp/extra-first.rt" app=../scoped/modules_client.rt \
        --policy "$tmp/modules/policy.json" -o "$tmp/extra-first" >"$tmp/extra-first.log" 2>&1 ||
       [[ -e $tmp/extra-first ]] || ! grep -F 'rule0_rates' "$tmp/extra-first.log" | grep -F 'cost ≤ 1'; then
        tail -c 1600 "$tmp/extra-first.log" >&2
        echo "unexpected result for a second read from module a" >&2
        exit 1
    fi
    echo "PASS checked module identities and rejected a second read from a"
    python3 -B native_cases.py
    python3 -B matrix.py --compiled
fi
