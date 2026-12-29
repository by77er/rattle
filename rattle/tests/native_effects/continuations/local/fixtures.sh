#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Build the synchronous cross-crate and nested fixtures against core only.
set -euo pipefail
out=$1
case ${2:-default} in
    default) provider=input; client=handled ;;
    charged) provider=charged; client=counted ;;
    *) echo "usage: $0 output-directory [charged]" >&2; exit 2 ;;
esac
mkdir "$out"
root=tests/native_effects/resumable
cli=compiler/cli/scoped/suspend.py
compiler=${RATTLE:-build/effects}
mapfile -t logic <"${RATTLE_LOGIC_ARGS:-compiler/cli/requests/tests/logic.args}"
host=("${logic[@]:0:${#logic[@]}-2}" --logic RattleLinuxHost=logic/linux/host/src
      --checked-logic bazel-bin/bazel/checked_linux_logic)
host[1]=bazel-bin/bazel/linux_logic.hashes
core=bazel-bin/library/core/core
args=(--threads 1 --library-crates core --interface "$core.rti" --codegen-interface "$core.rtc")
contracts=(--contracts "$core.contracts")
proofs=("$core.theorem")
check() {
    local name=$1 base=$2
    "$compiler" theorem --crate-name "$name" "${args[@]}" "${logic[@]}" "${contracts[@]}" \
        --untracked --antt Lib.antt=effects/proofs/Lib.antt --output "$base.theorem" "$base.rt"
    "$compiler" typing --crate-name "$name" "${args[@]}" "${logic[@]}" "${contracts[@]}" \
        --output "$base.typing" "$base.theorem"
    proofs+=("$base.theorem")
}
app() {
    local base=$1
    check app "$base"
    "$compiler" verdict --crate-name app --threads 1 "${host[@]}" --output "$base" "${proofs[@]}"
    [[ ! -e "$base.axioms" ]]
    timeout 15 "$base"
    echo "PASS $base"
}
if [[ $provider == charged ]]; then
    root=tests/native_effects/continuations/source
else
    python3 -B "$cli" --backend local "$root/nested.rt" -o "$out/nested.rt"
    app "$out/nested"
fi
proofs=("$core.theorem")
input=$out/input
python3 -B "$cli" --backend local --crate input --summary "$input.json" "$root/$provider.rt" -o "$input.rt"
"$compiler" interface --crate-name input "${args[@]}" --output "$input.rti" --codegen-output "$input.rtc" "$input.rt"
"$compiler" contracts --crate-name input "${args[@]}" "${logic[@]}" "${contracts[@]}" --untracked \
    --output "$input.contracts" "$input.rt"
contracts+=(--contracts "$input.contracts")
check input "$input"
args+=(--interface "$input.rti" --codegen-interface "$input.rtc")
python3 -B "$cli" --backend local --dep input "$root/$provider.rt" "$input.json" \
    "$root/$client.rt" -o "$out/handled.rt"
app "$out/handled"
