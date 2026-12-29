#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# From rattle/ with the matching development compiler and core contracts.
set -euo pipefail
dir=tests/native_effects/scoped
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
check=(python3 -B compiler/cli/scoped/check.py --core)
python3 -B compiler/cli/scoped/test_lower.py
python3 -B -m unittest discover -s compiler/cli/scoped -p test_ports.py
python3 -B -m unittest discover -s compiler/cli/scoped -p test_suspendcheck.py
for test in clock instances higher annotations; do
    "${check[@]}" app="$dir/$test.rt" -o "$out/$test"
done
pair=(provider="$dir/provider.rt" app="$dir/client.rt")
"${check[@]}" "${pair[@]}" -o "$out/pair"

reject() {
    local name=$1 reason=$2
    shift 2
    if "${check[@]}" "$@" -o "$out/$name" >"$out/$name.log" 2>&1 ||
       [[ -e "$out/$name" ]] || ! grep -Fq "$reason" "$out/$name.log"; then
        cat "$out/$name.log" >&2
        echo "Unexpected outcome for $name" >&2
        exit 1
    fi
    echo "Rejected $name at $reason"
}
exported="$out/pair/provider/effects.json"
sed 's/"Tap": false/"Tap": 0/' "$exported" >"$out/edited.json"
reject edited 'stale or altered scoped export for provider' \
    --dep provider "$dir/provider.rt" "$out/edited.json" app="$dir/client.rt"
sed 's/handle { read(42) } with { provider::Tap => Silent }/read(42)/' "$dir/client.rt" >"$out/open.rt"
reject open 'provider.rt: provider:10:5: unhandled provider::Tap via main -> read -> provider::relay -> inspect -> Tap.observe' \
    --dep provider "$dir/provider.rt" "$exported" app="$out/open.rt"
reject duplicate 'expected unique crate=source' --dep provider "$dir/provider.rt" "$exported" "${pair[@]}"
sed '/fn view(.*{ /d' "$dir/generic.rt" >"$out/incomplete.rt"
reject incomplete 'this impl lacks `app::Lookup::view`' app="$out/incomplete.rt"
sed 's/echo(\*inspect())/echo(false)/' "$dir/generic.rt" >"$out/argument.rt"
reject argument 'expected `u8`, found `bool`' app="$out/argument.rt"
sed 's/-> \&u8 { \&self.value }/-> bool { true }/' "$dir/generic.rt" >"$out/result.rt"
reject result "this member's type isn't that of" app="$out/result.rt"
cp "$dir/generic.rt" "$out/escape.rt"
cat >>"$out/escape.rt" <<'RT'
fn escape() -> &'static u8 {
    let table = Table { value: 0 };
    handle { inspect() } with { Octet => &table }
}
RT
reject escape "a borrowed value doesn't live long enough" app="$out/escape.rt"
sed 's/never_panics/total/' "$dir/annotations.rt" >"$out/total.rt"
reject total 'goal identity-ends,' app="$out/total.rt"
sed 's/effects {}/effects { panics }/' "$dir/annotations.rt" >"$out/panic.rt"
reject panic 'goal identity-allowed,' app="$out/panic.rt"
sed '/^pub fn permitted/i #[unconfined]' "$dir/annotations.rt" >"$out/io.rt"
reject io 'which may do any IO' app="$out/io.rt"
sed 's/let source/let mut source/;s/\&mut destination }/\&mut source }/' "$dir/instances.rt" >"$out/alias.rt"
reject alias 'mutably borrowed while it is already borrowed' app="$out/alias.rt"
sed 's/{ value }/{ 0 }/' "$dir/client.rt" >"$out/bad.rt"
reject bad 'impl-provider-Tap-for-Silent-observe` has goals' provider="$dir/provider.rt" app="$out/bad.rt"

sed 's/) -> u8 {/) -> u8 requires { value ≡ 42 } {/' "$dir/alternate.rt" >"$out/strong.rt"
reject strong 'clauses from its trait' provider="$dir/provider.rt" alternate="$out/strong.rt" app="$dir/substitute.rt"

substitute=(provider="$dir/provider.rt" alternate="$dir/alternate.rt" app="$dir/substitute.rt")
callbacks=(pair="$dir/pair.rt" app="$dir/compare.rt")
example() {
    local name=$1
    shift
    if [[ ${1:-} == --native ]]; then
        "${check[@]}" "$@" -o "$out/$name"
        "$out/$name/checked/app"
    else
        "${check[@]}" "$@" -o "$out/$name"
    fi
}
native=()
if [[ ${1:-} == --native ]]; then native=(--native); fi
sed 's/Left => forward Right, Right => forward Left/Left => forward Right, Right => forward Right/' \
    "$dir/forward.rt" >"$out/same.rt"
reject same 'mutably borrowed while it is already borrowed' app="$out/same.rt"
example loop "${native[@]}" app="$dir/loop.rt"
example modules "${native[@]}" provider="$dir/modules.rt" app="$dir/modules_client.rt"
python3 -B - "$out/modules" <<'PYMOD'
import json
import sys
from pathlib import Path
root = Path(sys.argv[1])
provider, client = [json.loads((root/c/'resolved.json').read_text())['operations']
                    for c in ('provider','app')]
names = [f'provider::{name}::Source::read' for name in ('a','b')]
if provider != client or len({provider[n]['trait'] for n in names}) != 2:
    sys.exit('same-named module operations lost their MIR identity')
PYMOD
example forward "${native[@]}" app="$dir/forward.rt"
if [[ ${1:-} == --native ]]; then
    python3 -B "$dir/reject_route.py" "$out/forward"
fi
example tails "${native[@]}" middleware="$dir/middleware.rt" app="$dir/tails.rt"
example exclusive "${native[@]}" middleware="$dir/middleware.rt" app="$dir/exclusive.rt"
example consumed "${native[@]}" app="$dir/consumed.rt"
sed 's/^    authorize()$/    authorize(); authorize()/' "$dir/consumed.rt" >"$out/reuse.rt"
reject reuse 'may have been moved' app="$out/reuse.rt"
if [[ ${1:-} == --native ]]; then
    python3 -B "$dir/reject_once.py" "$out/consumed"
fi
sed 's/\&mut right)/\&mut left)/' "$dir/exclusive.rt" >"$out/shared-mutation.rt"
reject shared-mutation 'mutably borrowed while it is already borrowed' \
    middleware="$dir/middleware.rt" app="$out/shared-mutation.rt"
example shadow "${native[@]}" app="$dir/shadow.rt"
example recurse "${native[@]}" recur="$dir/recur.rt" app="$dir/recur_client.rt"
example substitute "${native[@]}" "${substitute[@]}"
example callbacks "${native[@]}" "${callbacks[@]}"
example aliases "${native[@]}" pair="$dir/pair.rt" app="$dir/aliases.rt"
if [[ ${1:-} == --native ]]; then
    python3 -B "$dir/reject_capture.py" "$out/aliases"
fi
example generic "${native[@]}" app="$dir/generic.rt"
example install "${native[@]}" app="$dir/install.rt"
example ports "${native[@]}" --suspend app=tests/native_effects/resumable/instances.rt
if [[ ${1:-} == --native ]]; then
    python3 -B "$dir/reject_port.py" "$out/ports"
    example gates --native --suspend app=tests/native_effects/resumable/gates.rt
    example invoice_callback --native app=tests/native_effects/readme/callback.rt
    example invoice_scoped --native --suspend app=tests/native_effects/readme/scoped.rt
    example invoice_review --native --suspend app=tests/native_effects/readme/review.rt
    example relay --native --suspend app=tests/native_effects/resumable/forward.rt
    grep -q "^pub channel_input_" "$out/relay/checked/Lib.antt"
fi
example mixed "${native[@]}" --suspend app="$dir/mixed.rt"
example mixed_ordinary "${native[@]}" --suspend app="$dir/mixed_ordinary.rt"
if [[ ${1:-} == --native ]]; then
    [[ $(grep -c '^pub linked_receiver_' "$out/mixed_ordinary/checked/Lib.antt") == 5 ]]
    [[ $(grep -c '^pub installed_receiver_' "$out/mixed_ordinary/checked/Lib.antt") == 3 ]]
fi
if [[ ${1:-} == --native ]]; then
    "${check[@]}" "${pair[@]}" --policy "$dir/observe.json" -o "$out/native"
    "$out/native/checked/app"
    sed 's/observe": 1/observe": 0/' "$dir/observe.json" >"$out/zero.json"
    reject zero 'cost ≤ 0' "${pair[@]}" --policy "$out/zero.json"

    # The logging handler uses std. Keep --core for all earlier examples.
    check=(python3 -B compiler/cli/scoped/check.py --infer-allowances)
    "${check[@]}" --native app="$dir/log.rt" -o "$out/log"
    "$out/log/checked/app" >"$out/stdout" 2>"$out/stderr"
    [[ ! -s "$out/stdout" ]]
    printf '*' | cmp - "$out/stderr"
    sed 's/Log => Silent/Log => Stderr/' "$dir/log.rt" >"$out/leak.rt"
    reject leak 'goal event-allowed,' app="$out/leak.rt"
    sed 's/handle { event() } with { Log => Silent }/handle { handle { event() } with { Log => Stderr } } with { Log => Silent }/' \
        "$dir/log.rt" >"$out/nested.rt"
    reject nested 'goal event-allowed,' app="$out/nested.rt"
fi
