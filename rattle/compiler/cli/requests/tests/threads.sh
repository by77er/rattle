# SPDX-License-Identifier: Apache-2.0
# Sourced by certificates.sh with matching interfaces, logic and contracts.
mkdir -p "$tmp/split"/{src,proofs}
cat >"$tmp/split/src/main.rt" <<'RT'
pub fn observe() {}

pub fn worker(_ptr: *mut u8) {
    observe();
    observe();
}

pub fn parent(_ptr: *mut u8) {
    observe();
}
RT
cp tests/native_effects/retry/proofs/Lib.antt "$tmp/split/proofs/"
echo 'pub mod TreeBudget' >>"$tmp/split/proofs/Lib.antt"
echo '{"parent":{"root":"retry::parent","operation":"*","maximum":1}}' >"$tmp/split.json"
bazel-bin/compiler/cli/requests/requests mir "${common[@]}" "${interfaces[@]}" \
    --output "$tmp/split.ir" "$tmp/split/src/main.rt"
python3 "$dir/certify.py" --tree "$tmp/split.ir" "$tmp/split.json" >"$tmp/split/proofs/TreeBudget.antt"
cat >"$tmp/imports" <<'IMPORTS'
from RattleLanguage.Syntax use raw_pointer, bool, intrinsic, spawn as spawn_intrinsic, copy, constant, int, u64, unit as unit_ty
from RattleLanguage.Value use to_function, no_provenance
from RattleLanguage.Target use x86_64
from RattleLanguage.Types use scalar
IMPORTS
sed -i "/^use Rattle.retry.crate.src/r $tmp/imports" "$tmp/split/proofs/TreeBudget.antt"
for name in worker parent observe; do
    id=$(awk -F '\t' -v path="retry::$name" '$1 == "fn" && $3 == path {print $2}' "$tmp/split.ir")
    [[ $id =~ ^[1-9][0-9]*$ ]]
    printf -v "${name}_id" '%s' "$id"
done
sed -e "s/WORKER/$worker_id/g;s/PARENT/$parent_id/g;s/OBSERVE/$observe_id/g;s/CAP/3/g" \
    "$dir/tests/Split.antt.in" >>"$tmp/split/proofs/TreeBudget.antt"
check split ''
# The parent's local bound still holds. The combined budget is stale.
cp -r "$tmp/split" "$tmp/extra_worker"
sed -i '/^pub fn worker/a\    observe();' "$tmp/extra_worker/src/main.rt"
check extra_worker combined_check 'false ≡ true'
cp -r "$tmp/extra_worker" "$tmp/larger_split"
sed -i '/^pub combined_check/,$s/\b3\b/4/g' "$tmp/larger_split/proofs/TreeBudget.antt"
check larger_split ''
