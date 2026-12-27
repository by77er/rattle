# SPDX-License-Identifier: Apache-2.0
# Sourced by certificates.sh with matching interfaces, logic and contracts.
# Compile a minimal system fixture against core. Only system crates can
# declare spawn. Check the parent and worker contracts as before. The raw
# launcher requires a by-hand separation-logic proof for a safety verdict.
# Its quoted body is checked here for the machine budget only.
(
base=bazel-bin/library/core/core
common=(--crate-name std --threads 2 --library-crates core,std)
interfaces=(--interface "$base.rti" --codegen-interface "$base.rtc")
contracts=(--contracts "$base.contracts")
mode=(--sliced --only parent --only worker --only observe)
mkdir -p "$tmp/split"/{src,proofs}
cp "$dir/tests/launch.rt" "$tmp/split/src/main.rt"
cp tests/native_effects/retry/proofs/Lib.antt "$tmp/split/proofs/"
echo 'pub mod TreeBudget' >>"$tmp/split/proofs/Lib.antt"
echo '{"parent":{"root":"std::parent","operation":"*","maximum":1}}' >"$tmp/split.json"
bazel-bin/compiler/cli/requests/requests mir "${common[@]}" "${interfaces[@]}" \
    --output "$tmp/split.ir" "$tmp/split/src/main.rt"
python3 "$dir/certify.py" --tree "$tmp/split.ir" "$tmp/split.json" >"$tmp/split/proofs/TreeBudget.antt"
cat >"$tmp/imports" <<'IMPORTS'
from RattleGuarantees.Typed use CrateHeaders, CrateIsTyped
from std.List use map
from RattleLanguage.Syntax use unit as unit_ty
from RattleLanguage.Value use to_function, no_provenance
from RattleLanguage.Target use x86_64
from RattleLanguage.Types use scalar
IMPORTS
sed -i "/^use Rattle.std.crate.src/r $tmp/imports" "$tmp/split/proofs/TreeBudget.antt"
for name in launch worker parent observe; do
    id=$(awk -F '\t' -v path="std::$name" '$1 == "fn" && $3 == path {print $2}' "$tmp/split.ir")
    [[ $id =~ ^[1-9][0-9]*$ ]]
    printf -v "${name}_id" '%s' "$id"
done
sed -e "s/LAUNCH/$launch_id/g;s/WORKER/$worker_id/g;s/PARENT/$parent_id/g;s/OBSERVE/$observe_id/g;s/CAP/3/g" \
    "$dir/tests/Split.antt.in" >>"$tmp/split/proofs/TreeBudget.antt"
check split ''
# The parent's local bound still holds. The combined budget is stale.
cp -r "$tmp/split" "$tmp/extra_worker"
sed -i '/^pub fn worker/a\    observe();' "$tmp/extra_worker/src/main.rt"
check extra_worker combined_check '3 ≡ true'
cp -r "$tmp/extra_worker" "$tmp/larger_split"
sed -i '/^pub combined_check/,$s/\b3\b/4/g' "$tmp/larger_split/proofs/TreeBudget.antt"
check larger_split ''

# No edit to the worker or parent. Spawning two workers invalidates the
# same certificate solely because the compiler's launch body changed.
cp -r "$tmp/split" "$tmp/extra_spawn"
sed -i '/let _spawned =/a\    let _second = unsafe { spawn(entry, arg, 0) };' "$tmp/extra_spawn/src/main.rt"
check extra_spawn combined_check '3 ≡ true'
cp -r "$tmp/extra_spawn" "$tmp/two_workers"
sed -i '/^pub combined_check/,$s/\b3\b/5/g' "$tmp/two_workers/proofs/TreeBudget.antt"
check two_workers ''
)
