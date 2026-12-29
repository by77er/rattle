#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
cd "$(dirname "$0")/../../.."
d=tests/native_effects/disposal
out=$(mktemp -d)
trap 'rm -r -- "$out"' EXIT
compiler=${RATTLE:-build/effects}
python3 -B compiler/cli/scoped/check.py --suspend --core --native \
    -o "$out/verified" "disposal=$d/main.rt"
timeout 15 "$out/verified/checked/app"
echo 'PASS nested early, inner and late cancellation and completion'

mapfile -t logic <compiler/cli/requests/tests/logic.args
host=("${logic[@]:0:${#logic[@]}-2}" --logic RattleLinuxHost=logic/linux/host/src
      --checked-logic bazel-bin/bazel/checked_linux_logic)
host[1]=bazel-bin/bazel/linux_logic.hashes
args=()
theorems=()
for base in bazel-bin/library/core/core "$out/verified/resumable/resumable"; do
    args+=(--interface "$base.rti" --codegen-interface "$base.rtc" --contracts "$base.contracts")
    theorems+=("$base.theorem")
done

# Keep the split and handler fixed but substitute the neighboring port
# in the nested closure. Both ports have been saved in the same frame.
original="$out/verified/checked/Lib.antt"
grep -Eq '^pub channel_pair_6 : paired_ends .* 0 4\)' "$original"
sed '/^pub channel_pair_6 : paired_ends /s/ 0 4)/ 0 5)/' "$original" >"$out/wrong.antt"
if "$compiler" verdict --threads 1 --crate-name disposal --output "$out/wrong" \
    --antt "Lib.antt=$out/wrong.antt" "${host[@]}" "${theorems[@]}" \
    "$out/verified/disposal/disposal.theorem" >"$out/wrong.log" 2>&1 ||
    [[ -e "$out/wrong" ]] || ! grep -Fq 'Path Bool false true' "$out/wrong.log"; then
    tail -c 1200 "$out/wrong.log" >&2
    exit 1
fi
echo 'PASS rejected swapped outer port in nested disposal handler'

prove() {
    "$compiler" theorem --threads 1 --library-crates core --crate-name "$1" \
        "${logic[@]}" "${args[@]}" --untracked --output "$out/$2.theorem" \
        --antt "Lib.antt=$3" "$4"
}

prove scopes scopes "$d/scopes.antt" "$d/scopes.rt"
"$compiler" verdict --threads 1 --crate-name scopes --output "$out/scopes" \
    "${host[@]}" "${theorems[@]}" "$out/scopes.theorem"
[[ ! -e "$out/scopes.axioms" ]]
timeout 15 "$out/scopes"
echo 'PASS generic nested drop contracts and all four unpolled releases'

reject() {
    local name=$1
    shift
    if prove "$name" "bad_$name" effects/proofs/Lib.antt "$out/bad_$name.rt" \
            >"$out/bad_$name.log" 2>&1; then
        echo "Unexpected proof of altered $name contracts" >&2
        exit 1
    fi
    for goal in "$@"; do
        grep -Fq "$goal" "$out/bad_$name.log" || {
            echo "Missing diagnostic $goal" >&2
            head "$out/bad_$name.log" >&2
            exit 1
        }
        echo "PASS rejected $name $goal"
    done
}

# Check generic permission, termination and panic obligations independently
# of the concrete caller and its custom proof.
sed '/^fn unpolled/,$d
 s/effects { λ this-call task. T-Drop.drop-allows this-call task }/effects {}/
 /× C-Drop.drop-total_if/d
 /⊎ B-Drop.drop-allows/d' "$d/scopes.rt" >"$out/bad_scopes.rt"
reject scopes 'goal drop-task-allowed,' 'goal dispose-ends,' 'goal dispose-allowed,'
sed 's/\*self.trace \* 10 + self.digit/\*self.trace * 10/
s/phase.new ≡ 3 × trace.new ≡ 321/phase.new ≡ 3 × trace.new ≡ 123/
s/phase.new ≡ 4 × trace.new ≡ 321)/phase.new ≡ 4 × trace.new ≡ 32)/
s/phase.new ≡ 3 × trace.new ≡ 32)/phase.new ≡ 3 × trace.new ≡ 23)/
s/canceled { held.trace.new ≡ 3 }/canceled { held.trace.new ≡ 0 }/' "$out/verified/disposal/src/main.rt" >"$out/bad_disposal.rt"
reject disposal 'goal canceled,' 'goal await-value-canceled,' 'goal await-leaf-canceled,' \
    'goal await-reply-canceled,' 'goal await-request-2-canceled,' 'impl-Drop-for-Guard-drop-returns-goal'
