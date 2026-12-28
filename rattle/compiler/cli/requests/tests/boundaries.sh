#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run from rattle/ after building the requests tool and native app.
set -euo pipefail
root=tests/native_effects
tmp=$(mktemp -d "$root/compare_XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
cp -r "$root/app" "$tmp/"
sed -i "s/let b = adapters::production(b'R');/let b = adapters::production(adapters::production(b'R'));/" "$tmp/app/src/main.rt"
grep -F 'production(adapters::production(' "$tmp/app/src/main.rt"
# A second mutation keeps app::main unchanged but increases the imported
# helper's cost. Build its normal proof before checking the stale budget.
mkdir "$tmp/changed"
cp -r "$root/app" "$root/adapters" "$tmp/changed/"
sed -i "s|//$root/adapters|//$tmp/changed/adapters|" "$tmp/changed/app/BUILD.bazel"
sed -i 's/inspect(\&Silent, byte)/inspect(\&Silent, inspect(\&Silent, byte))/' "$tmp/changed/adapters/src/lib.rt"
"${BAZEL:-bazel}" build --jobs=4 --//bazel:rattle=//:native_effects \
    "//$root/app:app" "//$tmp/app:app" "//$tmp/changed/app:app"
contracts=()
args=(--library-crates core,os,access,global,alloc,heap,std)
add_interface() {
    contracts+=(--contracts "$1.contracts")
    args+=(--interface "$1.rti" --codegen-interface "$1.rtc")
}
for n in core os access global alloc heap std; do
    add_interface "bazel-bin/library/$n/$n"
done
extract() {
    bazel-bin/compiler/cli/requests/requests mir --crate-name "$1" --output "$tmp/$2.ir" "${args[@]}" "$3"
}
for n in requests adapters; do
    extract "$n" "$n" "$root/$n/src/lib.rt"
    add_interface "bazel-bin/$root/$n/$n"
done
extract app original "$root/app/src/main.rt"
extract app extra "$tmp/app/src/main.rt"
dir=compiler/cli/requests
mapfile -t logic <"$dir/tests/logic.args"
# The same two-call budget on the global meter. Both calls pass through
# an imported generic helper and use the same zero-sized receiver.
extract app global "$dir/tests/shared.rt"
build/effects theorem --crate-name app --threads 2 --untracked "${logic[@]}" "${args[@]}" \
    "${contracts[@]}" --output "$tmp/global.theorem" "$dir/tests/shared.rt"

# Use the verdict's Linux logic in place of the library-only cache.
logic[1]=bazel-bin/bazel/linux_logic.hashes
logic=("${logic[@]:0:${#logic[@]}-2}" --logic RattleLinuxHost=logic/linux/host/src
       --checked-logic bazel-bin/bazel/checked_linux_logic)
theorems=()
for name in core os access global alloc heap std; do
    theorems+=("bazel-bin/library/$name/$name.theorem")
done
theorems+=("bazel-bin/$root/requests/requests.theorem")
adapters="bazel-bin/$root/adapters/adapters.theorem"

generate() {
    python3 "$dir/certify.py" --verdict "${@:4}" "$tmp/$1.ir" "$2" \
        --dependency "$tmp/adapters.ir" --dependency "$tmp/requests.ir" >"$tmp/$3.antt"
}
verdict() {
    local out="$tmp/$1" proof="$tmp/$2.antt" app="$3" reject=${4:-}
    # Each check gets a fresh AnTT cache beside its output.
    if bash "$dir/verdict.sh" "$out" "$proof" --threads 2 --crate-name app "${logic[@]}" \
         "${theorems[@]}" "$adapters" "$app" >"$out.log" 2>&1; then
        if [[ -n $reject ]]; then echo "Unexpected acceptance of $1"; exit 1; fi
        echo "PASS $1 verdict"
    elif [[ -n $reject && ! -e $out ]] && grep -Fq "$reject" "$out.log"; then
        echo "PASS $1 rejected at $reject"
    else
        cat "$out.log"
        exit 1
    fi
}
original=bazel-bin/$root/app/app.theorem
extra=bazel-bin/$tmp/app/app.theorem
generate original "$dir/tests/app.json" two
sed 's/"maximum": 2/"maximum": 3/' "$dir/tests/app.json" >"$tmp/three.json"
generate extra "$tmp/three.json" three
generate global "$dir/tests/app.json" shared --all-threads
verdict global_app shared "$tmp/global.theorem"
"$tmp/global_app"
sed 's/"maximum": 2/"maximum": 1/' "$dir/tests/app.json" >"$tmp/one.json"
generate global "$tmp/one.json" one --all-threads
verdict global_too_many one "$tmp/global.theorem" '1 ≤ 0'

# Check the pinned policy instead of letting the author choose the claim.
python3 -B "$dir/tests/test_tap.py"
python3 -B "$dir/tap.py" "$tmp/checked" --candidate "$tmp/two.antt"
grep -Fxq 'note: request proof checked without additional axioms' "$tmp/checked/audit.log"
[[ ! -e $tmp/checked/app.axioms ]]
echo 'PASS reviewed Tap verdict'
reject_policy() {
    local label=$1 reason=$2
    shift 2
    if python3 -B "$dir/tap.py" "$tmp/$label" "$@" >"$tmp/$label.log" 2>&1 ||
        [[ -e $tmp/$label ]] || ! grep -Fq "$reason" "$tmp/$label.log"; then
        cat "$tmp/$label.log"
        echo "Unexpected policy result for $label"
        exit 1
    fi
    echo "PASS rejected $label"
}
reject_policy raised 'candidate differs' --candidate "$tmp/three.antt"
reject_policy stale_program '.cost ≤ 2' --app "$extra" --candidate "$tmp/two.antt"

# The low-level interface can opt in to an axiom. Check its provenance and
# the ordinary conditional sidecar. The fixed policy has no such option.
cat >"$tmp/classical.antt" <<'EOF'
from Prim.Axiom use Lem, lem
pub classical : Lem {0}
classical = lem
EOF
verdict unauthorized classical "$original" 'Prim.Axiom.lem'
bash "$dir/verdict.sh" "$tmp/conditional" "$tmp/classical.antt" --threads 2 --crate-name app \
    --axiom Prim.Axiom.lem "${logic[@]}" "${theorems[@]}" "$adapters" "$original" >"$tmp/conditional.log" 2>&1 ||
    { cat "$tmp/conditional.log"; exit 1; }
grep -Fq 'request and program both allow axiom' "$tmp/conditional.log"
grep -Fq 'Prim.Axiom.lem' "$tmp/conditional.axioms"
echo 'PASS opt-in axiom reported'

verdict original_app two "$original"
cmp "$tmp/checked/app" "$tmp/original_app"
verdict too_many two "$extra" '.cost ≤ 2'
verdict extra_app three "$extra"
# Bypass the candidate comparison deliberately. The checker-owned prefix
# obligation itself must reject the valid but weaker proof on the original app.
cat "$tmp/three.antt" "$dir/Tap.antt.in" >"$tmp/weak.antt"
verdict weak_proof weak "$original" '`2` (expected) and the other has `3` (found)'
grep -Fq 'MachineBound tap_meter observe_bodies' "$tmp/weak_proof.log"
# Change the trait slot without changing any implementation IDs.
sed '/^    slot = slot_price /s/ 0;/ 1;/' "$tmp/two.antt" >"$tmp/wrong.antt"
verdict wrong_slot wrong "$original" '.slot '

# A cheaper root cannot stand in for the executable's real entry.
entry=$(awk -F '\t' '$1 == "fn" && $3 == "app::main" {print $2}' "$tmp/original.ir")
helper=$(awk -F '\t' '$1 == "fn" && $3 == "adapters::production" {print $2}' "$tmp/adapters.ir")
[[ $entry =~ ^[0-9]+$ && $helper =~ ^[0-9]+$ ]]
sed "s/$entry/$helper/g" "$tmp/two.antt" >"$tmp/wrong_entry.antt"
verdict wrong_entry wrong_entry "$original" 'executable_program executable_entry 2'

adapters="bazel-bin/$tmp/changed/adapters/adapters.theorem"
reject_policy stale_helper '.cost ≤ 1' --adapters "$adapters" --app "bazel-bin/$tmp/changed/app/app.theorem"
verdict changed_helper two "bazel-bin/$tmp/changed/app/app.theorem" '.cost ≤ 1'

for binary in "$tmp/original_app" "$tmp/extra_app"; do
    "$binary" 2>"$tmp/stderr"
    printf R | cmp - "$tmp/stderr"
    objdump -d --disassemble=app::main "$binary"
done
if cmp -s "$tmp/original_app" "$tmp/extra_app"; then
    echo 'Identical executables'
else
    echo 'Executables differ'
fi
