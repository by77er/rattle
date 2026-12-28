#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Argument is the log directory printed by ../compare.sh.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
logs=$(realpath "${1:?pass the compare.sh logs directory}")
for package in core runtime; do
    grep -Fxq "current/$package passed theorem and typing" "$logs/current-$package.log" ||
        { echo "Missing successful $package verification" >&2; exit 1; }
done
# The runtime run exports its own matching core interface and contracts.
read -r exports <"$logs/current-runtime.log"
cd "${RATTLE_ROOT:-$here/../../../../rattle}"
rattle=${RATTLE:-build/effects}
out=$(mktemp -d)
echo "Async logs: $out"
mapfile -t logic <compiler/cli/requests/tests/logic.args
common=(--threads 1 --sliced --crate-name reservations --library-crates core,os,access,global,alloc,heap,std)
interfaces=()
contracts=()
for name in core os access global alloc heap std async_core rattle_async; do
    case $name in
        async_core|rattle_async) base="$exports/$name" ;;
        *) base="bazel-bin/library/$name/$name" ;;
    esac
    interfaces+=(--interface "$base.rti" --codegen-interface "$base.rtc")
    contracts+=(--contracts "$base.contracts")
done
theorem() {
    "$rattle" theorem "${common[@]}" --output "$out/$1.theorem" "${logic[@]}" \
        "${interfaces[@]}" "${contracts[@]}" --antt Lib.antt=tests/native_effects/frames/proofs/Lib.antt \
        --untracked "$2"
}
src="$here/client.rt"
theorem original "$src"
"$rattle" typing "${common[@]}" --output "$out/original.typing" "${logic[@]}" \
    "${contracts[@]}" "$out/original.theorem"
echo 'PASS async budget theorem and typing'

reject() {
    local name=$1 expected=$2 log="$out/$1.log" file="$out/$1.rt"
    if cmp -s "$src" "$file" || theorem "$name" "$file" >"$log" 2>&1; then
        echo "Missing mutation or unexpected success for $name" >&2
        exit 1
    fi
    if [[ $(grep -c '^error:' "$log") != 1 ]] || ! grep -Fq "$expected" "$log"; then
        echo "Unexpected failure for $name" >&2
        cat "$log" >&2
        exit 1
    fi
    echo "PASS $name rejected at $expected"
}

# Move publication across an await without changing the completed state.
sed '/^    yield_now().await;$/d; /^    \*left = next;$/a\    yield_now().await;
' "$src" >"$out/early.rt"
reject early 'goal await-yield_now-canceled,'
sed '/let first = reserve(&mut staged).await;/a\    *left = staged;' "$src" >"$out/partial.rt"
reject partial 'goal await-second-canceled,'

# Preserve both transitions but misreport which grant came first.
sed '/^pub async fn prepare_two/,/^}/s/(first, second)/(second, first)/' "$src" >"$out/swapped.rt"
reject swapped 'goal returns,'

# Both implementations verify in isolation and agree on completion.
sed 's/detached(prepare_two(left))/detached(publish_each(left))/' "$src" >"$out/incompatible.rt"
reject incompatible 'goal returns-clause-pending,'

sed '/let mut pending = detached/a\    let another = detached(prepare_two(left));' "$src" >"$out/overlap.rt"
reject overlap 'error: this is mutably borrowed while it is already borrowed'
