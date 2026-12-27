#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run from rattle/ with a matching core theorem and Linux logic cache.
set -euo pipefail
dir=compiler/cli/requests
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cat >"$tmp/main.rt" <<'RT'
trait Tap {
    fn observe(self) -> u8;
}

#[derive(Clone, Copy)]
struct Silent;

impl Tap for Silent {
    fn observe(self) -> u8 { 0 }
}

fn main() -> u8 { Silent.observe() }
RT
mapfile -t logic <"$dir/tests/logic.args"
base=bazel-bin/library/core/core
common=(--crate-name app --threads 2 --library-crates core --interface "$base.rti" --codegen-interface "$base.rtc")
bazel-bin/compiler/cli/requests/requests mir "${common[@]}" --output "$tmp/app.ir" "$tmp/main.rt"
build/effects theorem "${common[@]}" --untracked "${logic[@]}" --contracts "$base.contracts" \
    --output "$tmp/app.theorem" "$tmp/main.rt"
logic[1]=bazel-bin/bazel/linux_logic.hashes
logic=("${logic[@]:0:${#logic[@]}-2}" --logic RattleLinuxHost=logic/linux/host/src
       --checked-logic bazel-bin/bazel/checked_linux_logic)
for cap in 1 0; do
    echo "{\"tap\":{\"root\":\"app::main\",\"operation\":\"app::Tap::observe\",\"maximum\":$cap}}" >"$tmp/policy"
    python3 "$dir/certify.py" --verdict --all-threads "$tmp/app.ir" "$tmp/policy" >"$tmp/Lib.antt"
    if bash "$dir/verdict.sh" "$tmp/app$cap" "$tmp/Lib.antt" --crate-name app --threads 2 \
        "${logic[@]}" "$base.theorem" "$tmp/app.theorem" >"$tmp/log" 2>&1; then
        [[ $cap == 1 ]]
        "$tmp/app$cap"
        echo "PASS inferred all-thread verdict"
    elif [[ $cap == 0 && ! -e "$tmp/app$cap" ]] && grep -Fq 'false ≡ true' "$tmp/log"; then
        echo "PASS zero global budget rejected"
    else
        cat "$tmp/log"
        exit 1
    fi
done

# The verdict must reject invalid UTF-8 before publishing any output.
printf '\377' >"$tmp/Lib.antt"
if bash "$dir/verdict.sh" "$tmp/bad" "$tmp/Lib.antt" --crate-name app --threads 2 \
    "${logic[@]}" "$base.theorem" "$tmp/app.theorem" >"$tmp/log" 2>&1; then
    echo "Unexpected acceptance of invalid UTF-8"
    exit 1
fi
[[ ! -e "$tmp/bad" ]]
grep -Fq "$tmp/Lib.antt is damaged" "$tmp/log"
echo "PASS invalid proof encoding rejected"
