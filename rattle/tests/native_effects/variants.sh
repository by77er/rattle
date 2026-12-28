#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Run from the Rattle root. All arguments go to bazel build, e.g.
#   tests/native_effects/variants.sh --//bazel:rattle=//:native_effects
# Select a compiler built with native effects. To reuse an existing std build
# directly, set RATTLE to that compiler and RATTLE_LOGIC_ARGS to a file of
# --logic-hashes, --logic and --checked-logic arguments, one word per line.
# Direct mode checks the local theorem, without a program verdict.
set -euo pipefail
root=tests/native_effects
test -f "$root/frames/src/lib.rt"
tmp=$(mktemp -d "$root/variants_XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/src" "$tmp/proofs"
cp "$root/frames/proofs/Lib.antt" "$tmp/proofs/"
cat >"$tmp/BUILD.bazel" <<'BUILD'
load("//bazel:rules.bzl", "rattle_library")
rattle_library(name = "variants", deps = ["//library/std"])
BUILD
flags=("$@")
if [[ -n ${RATTLE:-} ]]; then
    mapfile -t logic <"${RATTLE_LOGIC_ARGS:?supply the logic arguments for the local std build}"
    deps=()
    for name in core os access global alloc heap std; do
        base=bazel-bin/library/$name/$name
        deps+=(--interface "$base.rti" --codegen-interface "$base.rtc" --contracts "$base.contracts")
    done
fi
build_variant() {
    if [[ -n ${RATTLE:-} ]]; then
        "$RATTLE" theorem --sliced --untracked --threads 2 --crate-name variants \
            --library-crates core,os,access,global,alloc,heap,std --output "$tmp/out.theorem" \
            "${logic[@]}" "${deps[@]}" --antt "Lib.antt=$tmp/proofs/Lib.antt" "$tmp/src/lib.rt"
    else
        "${BAZEL:-bazel}" build "${flags[@]}" "//$tmp:variants"
    fi
}
source_file=$tmp/src/lib.rt
check() {
    local label=$1 expected=$2
    if build_variant >"$tmp/log" 2>&1; then
        if [[ -n $expected ]]; then
            echo "unexpected success for $label" >&2
            exit 1
        fi
    elif [[ -z $expected ]] || ! grep -Eq "$expected" "$tmp/log"; then
        echo "unexpected error for $label" >&2
        cat "$tmp/log" >&2
        exit 1
    fi
    echo "PASS $label"
}
mutate() {
    sed "$3" "$baseline" >"$source_file"
    if cmp -s "$baseline" "$source_file"; then
        echo "mutation no longer applies for $1" >&2
        exit 1
    fi
    check "$1" "$2"
}

# A narrow caller must survive both whole-value construction and the
# arithmetic helper, even though neither spells out an effects clause.
baseline=$root/reservations/src/lib.rt
cp "$baseline" "$source_file"
check 'debit and cancel a linear reservation' ''
mutate 'a cancelled ticket cannot be reused' 'may have been moved' \
    '/let (original, spent) = ticket.cancel();/a\    let _again = ticket.cancel();'
mutate 'silence cannot justify returning the wrong balance' 'remaining.*has goals|goal returns' \
    's/left as u8/0/'
mutate 'the balance still needs a range proof' 'overflow_sub-left' \
    's/requires { spent ≤ 3 }/requires { spent ≤ 4 }/'

# Returning just one field drops the other. Keep this helper admissible
# under its original broad default and reject an empty caller.
cat >"$tmp/partial" <<'RT'
#[derive(Drop)]
pub struct Pair<T> {
    pub value: u8,
    pub other: T,
}

pub struct ResultValue {
    pub value: u8,
}

pub fn split<T: Drop>(pair: Pair<T>) -> ResultValue
    ensures { result.value ≡ pair.value }
{
    ResultValue { value: pair.value }
}
RT
baseline=$tmp/partial
cp "$baseline" "$source_file"
check 'a partial move keeps the implicit drop allowance' ''
cat >>"$source_file" <<'RT'
pub fn narrow<T: Drop>(pair: Pair<T>) -> ResultValue
    effects {}
{
    split(pair)
}
RT
check 'a caller cannot hide disposal of an unselected field' 'goal split-allowed'

# A function can have a constructor's spelling. The candidate must still
# be checked against the resolved callee's actual permission.
cat >"$source_file" <<'RT'
pub struct Stored<T> { item: T }

pub fn Some<T>(value: T) -> T
    effects { call_on "write" 2 }
    ensures { result ≡ value }
{
    value
}

pub fn wrap<T>(item: T) -> Stored<T>
    ensures { result.item ≡ item }
{
    Stored { item: Some(item) }
}

pub fn wrapped<T>(item: T) -> Stored<T>
    effects {}
{
    wrap(item)
}
RT
check 'a shadowed constructor cannot hide a write allowance' 'goal Some-allowed|goal wrap-allowed'

baseline=$root/frames/src/lib.rt
cp "$baseline" "$source_file"
check 'linear frame' ''
mutate 'lost frame' "can't be dropped" '/k.cancel();/d'
mutate 'double resume' 'may have been moved' \
    's/let returned = k.resume(reply);/let returned = k.resume(reply); k.resume(reply);/'
mutate 'cancel broke its postcondition' 'impl-Pending-a-cancel.*has goals' \
    's/let Pending { slot: _ } = self;/let Pending { slot } = self; *slot = 1;/'

baseline=$tmp/baseline
cat >"$baseline" <<'RT'
// Existing uses of the contextual keyword and the long form still work.
pub fn effects(x: u8) -> u8
    spec { λ run. limited_to (λ _ _. no_effects) this-clauses run }
{
    x
}

pub fn quiet(x: u8) -> u8
    requires { 0 < x }
    effects {}
    ensures { result ≡ x }
{
    x
}

#[unconfined]
pub fn send(fd: u32, byte: u8) -> u8
    effects { λ _ fd byte. call_on "write" fd }
    ensures { result ≡ byte }
{
    let payload = [byte];
    match std::io::write(fd, &payload) {
        Ok(_) => (),
        Err(_) => (),
    };
    byte
}
RT
cp "$baseline" "$source_file"
check 'long form, empty effects, explicit lambda and IO' ''
mutate 'wrong descriptor' 'goal write-allowed|IsCallOn' 's/io::write(fd,/io::write(1,/'
mutate 'empty effects cannot write' 'goal write-allowed|IsCallOn' 's/effects { λ .* }/effects {}/'
mutate 'duplicate limit' 'two clauses have the same name' 's/effects {}/effects {} effects {}/'
mutate 'conflicting long form' 'two clauses have the same name' \
    's/effects {}/effects {} spec { λ run. limited_to (λ _ _. any_effects) this-clauses run }/'
mutate 'conflicting mark' 'says twice' 's/pub fn quiet/#[total] pub fn quiet/'
mutate 'misordered binders' 'in order|binder' 's/λ _ fd byte/λ _ byte fd/'
mutate 'preserved postcondition' 'goal returns|quiet.*has goals' 's/result ≡ x/result ≡ 0/'
mutate 'preserved precondition' 'goal quiet-requires|effects.*has goals' '0,/^    x$/s//    quiet(0)/'

cat >"$baseline" <<'RT'

pub fn echo(x: u8) -> u8
    ensures { result ≡ x }
{
    x
}

// An explicit limit bridges a call outside the inference fragment.
pub fn forward(x: u8) -> u8
    effects {}
    ensures { result ≡ x }
{
    echo(x)
}

#[total]
pub fn checked_increment(x: u8) -> u8
    requires { x < 255 }
{
    x + 1
}
RT
cp "$baseline" "$source_file"
check 'inferred callee, total function and explicit caller' ''
mutate 'unsupported body retains default' '' '/effects {}/d'
mutate 'implicit postcondition preserved' 'goal returns|echo.*has goals' '0,/result ≡ x/s//result ≡ 0/'

# A separate crate checks the protocol law and the caller's permissions.
if [[ -n ${RATTLE:-} ]]; then
    base=bazel-bin/tests/native_effects/requests/requests
    deps+=(--interface "$base.rti" --codegen-interface "$base.rtc" --contracts "$base.contracts")
else
    sed -i 's|"//library/std"|"//library/std", "//tests/native_effects/requests"|' "$tmp/BUILD.bazel"
fi
baseline=$root/adapters/src/lib.rt
cp "$baseline" "$source_file"
check 'explicit handler implementations' ''
mutate 'trace exceeds production budget' 'goal inspect-allowed' 's/inspect(\&Silent/inspect(\&Trace/'
mutate 'silent breaks return law' 'impl-Tap-for-Silent-observe.*has goals' '0,/^        byte$/s//        0/'

baseline=$root/rows/src/lib.rt
cp "$baseline" "$source_file"
check 'Boolean premise excludes an unsupported branch' ''
mutate 'weakened premise loses the inferred empty limit' 'goal disabled-allowed' '/requires { enabled ≡ false }/d'
mutate 'incorrect call violates the premise' 'goal disabled-requires' 's/disabled(clock, false)/disabled(clock, true)/'
mutate 'a shadowed flag cannot hide a clock read' 'goal twice-allowed' '/if enabled { twice(clock)/i\    let enabled = true;'

baseline=$root/exclusions/src/lib.rt
cp "$baseline" "$source_file"
check 'panic exclusion with conditional termination and permitted IO' ''
mutate 'a panic-free callback can still diverge' 'goal f-ends' 's/total_if { .* }/total_if { ⊤ }/'
mutate 'a terminating callback can still panic' 'goal f-allowed' '/pub fn run_once/,$ { /requires safe/d; }'
mutate 'a write needs more than an empty allowance' 'goal write-allowed' '/pub fn send/,/^{/s/all_but panics/no_effects/'

cat >"$tmp/arithmetic" <<'RT'
pub fn successor(x: u8) -> u8
    requires { x < 255 }
{
    x + 1
}

pub fn one() -> u8
    effects {}
{
    successor(0)
}
RT
baseline=$tmp/arithmetic
cp "$baseline" "$source_file"
check 'a bound proves addition fits the empty limit' ''
mutate 'weakening the bound leaves an overflow obligation' 'goal overflow_add-result' 's/x < 255/x ≤ 255/'

cat >"$tmp/drop" <<'RT'
pub fn release<T: Drop>(value: T)
    ensures { T-Drop.dropped value }
{
    let _it = value;
}
RT
baseline=$tmp/drop
cp "$baseline" "$source_file"
check 'an owned local keeps the destructor allowance' ''
mutate 'an arbitrary destructor cannot promise silence' 'goal drop-_it-allowed' '/ensures { T-Drop.dropped value }/a\    effects {}'

cat >"$tmp/witnesses" <<'RT'
#![total]
pub fn notify<F: Fn(u8)>(f: &F, enabled: bool)
    requires { enabled ≡ true → F-Fn.pre f.now 7 }
    effects { λ this-call f enabled. only_if (Lift (enabled ≡ true)) (at_some _ (F-Fn.call-allows this-call f)) }
{
    if enabled { f(7); }
}

pub fn quiet<F: Fn(u8)>(f: &F)
    effects {}
{
    notify(f, false)
}

pub trait Meter {
    fn read(&self) -> u64;
    fn reset(&self) -> u64;
}

pub fn choose<M: Meter>(a: &M, b: &M, first: bool) -> u64
    effects { λ this-call a b first. at_some _ (M-Meter.read-allows this-call) }
{
    if first { a.read() } else { b.read() }
}

pub fn positive<M: Meter>(a: &M, n: u64) -> u64
    effects { λ this-call a n. only_if (Lift (0 < n)) (at_some _ (M-Meter.read-allows this-call)) }
{
    if n > 0 { a.read() } else { 0 }
}
RT
baseline=$tmp/witnesses
cp "$baseline" "$source_file"
check 'supply the receiver or final callback argument at the call site' ''
mutate 'a read still needs a positive budget' 'goal read-allowed' 's/if n > 0/if n >= 0/'
mutate 'a read allowance does not cover reset' 'goal reset-allowed' 's/else { b.read()/else { b.reset()/'
mutate 'an enabled callback cannot promise silence' 'goal notify-allowed' '/^pub fn quiet/a\    requires { F-Fn.pre f.now 7 }
s/notify(f, false)/notify(f, true)/'
mutate 'the existential argument cannot change the fixed callback' 'goal g-allowed' '
/^pub fn quiet/,$d
s/f: &F, enabled/f: \&F, g: \&F, enabled/
s/this-call f enabled/this-call f g enabled/
s/F-Fn.pre f.now/F-Fn.pre g.now/
s/f(7)/g(7)/'
