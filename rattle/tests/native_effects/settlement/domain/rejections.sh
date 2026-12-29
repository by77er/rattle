#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
cd "$(dirname "$0")/../../../.."
dir=tests/native_effects/settlement/domain
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT

check() {
    python3 -B compiler/cli/scoped/check.py --core -o "$out/$1" "app=$out/$1.rt"
}

cat "$dir"/{base,refunds,witness}.rt >"$out/witness.rt"
check witness
echo 'PASS proved release, two attempts and refusal of the second refund'

reject() {
    local name=$1
    shift
    if check "$name" >"$out/$name.log" 2>&1; then
        echo "unexpected acceptance of $name" >&2
        exit 1
    fi
    for goal in "$@"; do
        if ! grep -Fq "$goal" "$out/$name.log"; then
            echo "missing diagnostic $goal" >&2
            head -c 1800 "$out/$name.log" >&2
            exit 1
        fi
    done
}

cat "$dir"/{base,refunds,invalid}.rt >"$out/invalid.rt"
reject invalid 'goal approve-token-requires,' 'goal begin-_req-4-requires,' \
    'goal reserve-_again-requires,' '⟦result ≡ 46⟧ where result = refunds.result'
echo 'PASS rejected approval after refusal, fourth attempt, duplicate settlement and excess refund'

sed 's/self.book.held = 0;/self.book.held = self.amount;/' "$out/witness.rt" >"$out/unreleased.rt"
reject unreleased 'error: `impl-Drop-for-Reservation-drop` has goals' '⟦dropped self⟧'
echo 'PASS rejected a destructor retaining the hold'

cat "$dir"/{base,refunds,reuse}.rt >"$out/reuse.rt"
reject reuse 'begin(&mut hold, token)' 'commit(hold)' 'refunds(book, 0, 0)'
[[ $(grep -Fc 'error: this value may have been moved' "$out/reuse.log") == 3 ]]
echo 'PASS rejected second use of an approval, reservation and refund journal'
