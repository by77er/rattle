#!/bin/bash
# Check both study variants and independent clients using one built compiler.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
export RATTLE_ROOT=${RATTLE_ROOT:-$(realpath "$here/../../../rattle")}
out=$(mktemp -d)
echo "Logs: $out"
python3 "$here/prepare.py" "${1:?service checkout}" "${2:?async checkout}" "$out/trees"
# Also measure the real HEADs without applying the study's proof refactors.
mkdir "$out/trees/current"
for repo in "$1" "$2"; do
    git -C "$repo" rev-parse HEAD
done
git -C "$1" archive HEAD service | tar -xC "$out/trees/current"
git -C "$2" archive HEAD core runtime | tar -xC "$out/trees/current"
jobs=${JOBS:-2}
[[ $jobs =~ ^[1-9][0-9]*$ ]] || { echo "JOBS must be positive" >&2; exit 2; }
status=0
active=0
check_package() {
    local variant=$1 package=$2 log="$out/$1-$2.log"
    if EFFECT_CLIENT="$here/clients/$package.rt" bash "$here/check.sh" "$out/trees" "$variant" "$package" >"$log" 2>&1; then
        tail -2 "$log"
    else
        echo "FAIL $variant/$package ($log)"
        head -12 "$log"
        return 1
    fi
}
for variant in current explicit infer; do
    # Only the benchmark copy exposes these otherwise private types.
    printf '\npub use holding::Holding;\npub use then::Then;\n' >>"$out/trees/$variant/service/src/lib.rt"
    for package in service core runtime; do
        check_package "$variant" "$package" &
        active=$((active + 1))
        if ((active >= jobs)); then
            wait -n || status=1
            active=$((active - 1))
        fi
    done
done
while ((active)); do
    wait -n || status=1
    active=$((active - 1))
done
exit "$status"
