#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Build the synchronous cross-crate and nested fixtures against core only.
set -euo pipefail
out=${1:?"usage: fixtures.sh output-directory [charged [byte]]"}
expected_exit=0
if (( $# > 3 )) || [[ $# == 3 && $2 != charged ]]; then
    echo "usage: $0 output-directory [charged [byte]]" >&2
    exit 2
fi
case ${2:-default} in
    default) provider=input; client=handled ;;
    charged)
        provider=charged
        client=counted
        reply=${3-41}
        if [[ ! $reply =~ ^(0|[1-9][0-9]{0,2})$ ]] || (( reply > 255 )); then
            echo 'expected a canonical u8 reply' >&2
            exit 2
        fi
        if (( reply != 41 )); then expected_exit=1; fi
        ;;
    *) echo "usage: $0 output-directory [charged [byte]]" >&2; exit 2 ;;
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
    local status=0
    timeout 15 "$base" || status=$?
    if (( status != expected_exit )); then
        echo "unexpected exit $status, expected $expected_exit" >&2
        exit 1
    fi
    echo "PASS $base"
}
if [[ $provider == charged ]]; then
    root=tests/native_effects/continuations/source
    sed "s/=> Some(41),/=> Some($reply),/" "$root/$client.rt" > "$out/client.rt"
    client_path=$out/client.rt
else
    python3 -B "$cli" --backend local "$root/nested.rt" -o "$out/nested.rt"
    app "$out/nested"
    client_path=$root/$client.rt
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
    "$client_path" -o "$out/handled.rt"
app "$out/handled"
