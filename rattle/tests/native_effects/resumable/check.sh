#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run in rattle/ against core built by the development compiler.
set -euo pipefail
root=tests/native_effects/resumable
cli=compiler/cli/scoped
python3 -B "$cli/test_suspend.py"
compiler=${RATTLE:-build/effects}
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
mapfile -t logic <"${RATTLE_LOGIC_ARGS:-compiler/cli/requests/tests/logic.args}"
host=("${logic[@]:0:${#logic[@]}-2}" --logic RattleLinuxHost=logic/linux/host/src
      --checked-logic bazel-bin/bazel/checked_linux_logic)
host[1]=bazel-bin/bazel/linux_logic.hashes
common=(--threads 1 --library-crates core)
core=bazel-bin/library/core/core
base_proof=(--antt Lib.antt=effects/proofs/Lib.antt)

deps() {
    headers=()
    contracts=()
    theorems=()
    for base in "$core" "$@"; do
        headers+=(--interface "$base.rti" --codegen-interface "$base.rtc")
        contracts+=(--contracts "$base.contracts")
        theorems+=("$base.theorem")
    done
}

library() {
    local name=$1 src=$2 base=$out/$1
    shift 2
    local flags=(--crate-name "$name" "${common[@]}")
    "$compiler" interface "${flags[@]}" "${headers[@]}" --output "$base.rti" --codegen-output "$base.rtc" "$src"
    local proof=("${logic[@]}" "${headers[@]}" "${contracts[@]}" --untracked)
    "$compiler" contracts "${flags[@]}" "${proof[@]}" --output "$base.contracts" "$src"
    "$compiler" theorem --sliced "${flags[@]}" "${proof[@]}" --contracts "$base.contracts" \
        --output "$base.theorem" "$@" "$src"
    "$compiler" typing --sliced "${flags[@]}" "${logic[@]}" "${contracts[@]}" \
        --output "$base.typing" "$base.theorem"
    echo "PASS $name theorem and typing"
}

app() {
    local name=$1 src=$2
    "$compiler" theorem --crate-name "$name" "${common[@]}" "${logic[@]}" "${headers[@]}" \
        "${contracts[@]}" --untracked --output "$out/$name.theorem" "${base_proof[@]}" "$src"
    "$compiler" verdict --crate-name "$name" --threads 1 "${host[@]}" --output "$out/$name" \
        "${theorems[@]}" "$out/$name.theorem"
    [[ ! -e "$out/$name.axioms" ]]
    local status=0
    timeout "${4:-15}" "$out/$name" || status=$?
    [[ "$status" == "${3:-0}" ]] || { echo "Unexpected $name exit $status" >&2; exit 1; }
    if (( status == 124 )); then
        echo "PASS $name native verdict and observed timeout"
    else
        echo "PASS $name native verdict and execution"
    fi
}

reject() {
    local name=$1 src=$2 edit=$3 diagnostic=$4
    sed "$edit" "$src" >"$out/$name.rt"
    if cmp -s "$src" "$out/$name.rt" || "$compiler" mir --crate-name mutation "${common[@]}" \
        "${headers[@]}" --output "$out/$name.mir" "$out/$name.rt" >"$out/$name.log" 2>&1 ||
        ! grep -Fq "$diagnostic" "$out/$name.log"; then
        echo "Unexpected result for $name" >&2
        head "$out/$name.log" >&2
        exit 1
    fi
    echo "PASS rejected $name"
}

poll_checks() {
    local base_proof=(--antt Lib.antt="$root/task.antt")
    app task "$root/task.rt"
    reject send "$root/task.rt" '/^fn test/i fn send<T: Send>(_: \&T) {}
        /let result = drive/i\    send(\&task);' 'implement `Send`'
    reject pin "$root/task.rt" '/if WAKES.swap/i\        let moved = task;\n        task = moved;' "pinned value can't be moved"
    reject lifetime "$root/task.rt" '/let mut channel =/d
        s/= channel.split();/= { let mut channel = Channel::<u8, u8>::new(); channel.split() };/' 'dropped while it is borrowed'
    reject finish_twice "$root/task.rt" '/^fn main()/i fn twice(task: YieldOnce) { Future::finish(task); Future::finish(task); }' 'may have been moved'

    # Each goal is checked separately against the stated Future contract.
    sed 's/self.phase = 1;/self.phase = 2;/
         s/assert!(self.phase == 2)/assert!(self.phase == 1)/
         /^fn main()/i fn early() { Future::finish(YieldOnce { phase: 0 }); }' \
         "$root/task.rt" >"$out/invalid_pending.rt"
    sed 's/self.phase = 2;/self.phase = 1;/' "$root/task.rt" >"$out/invalid_ready.rt"
    local name
    for name in invalid_pending invalid_ready; do
        if cmp -s "$root/task.rt" "$out/$name.rt" ||
           "$compiler" theorem --crate-name task "${common[@]}" "${logic[@]}" "${headers[@]}" \
               "${contracts[@]}" --untracked --output "$out/$name.theorem" "${base_proof[@]}" \
               "$out/$name.rt" >"$out/$name.log" 2>&1; then
            echo "Unexpected result for $name" >&2
            exit 1
        fi
    done
    grep -Fq 'impl-Future-for-YieldOnce-poll-returns' "$out/invalid_pending.log"
    grep -Fq 'goal assert!abort-else-phase-eq1-allowed,' "$out/invalid_pending.log"
    grep -Fq 'goal finish-requires,' "$out/invalid_pending.log"
    grep -Fq 'known.args.self.new.phase ≡ 2' "$out/invalid_ready.log"
    echo "PASS rejected false Pending, Ready and finish guarantees and premature finish"
}

deps
library resumable effects/resumable/src/lib.rt --antt Lib.antt=effects/resumable/proofs/Lib.antt \
    --antt Invariants.antt=effects/resumable/proofs/Invariants.antt
deps "$out/resumable"
if [[ ${1:-} == --forward-proof ]]; then
    shift
    python3 -B "$cli/suspend.py" --backend local "$root/forward.rt" -o "$out/app.rt"
    app app "$out/app.rt"
    python3 -B "$root/../continuations/source/forward/run.py" \
        --work "$out/proof" --library "$out/resumable.theorem" \
        --app "$out/app.theorem" --emitted "$out/app.rt" --binary "$out/app" "$@"
    exit 0
fi
if [[ ${1:-} == --local-only ]]; then
    python3 -B "$cli/test_local_transfer.py"
    for case in nested instances forward ../continuations/mandatory/review ../continuations/local/million; do
        name=${case##*/}
        python3 -B "$cli/suspend.py" --backend local "$root/$case.rt" -o "$out/$name.rt"
        app "$name" "$out/$name.rt"
    done
    reject swap "$out/instances.rt" \
        's/rattle_scope_arg1(RattleScopeOp5_debit_amount/rattle_scope_arg0(RattleScopeOp5_debit_amount/' \
        'expected `RattleScopeOp6_credit_amount`, found `RattleScopeOp5_debit_amount`'
    reject payload "$out/review.rt" 's/rattle_scope_payload = (false)/rattle_scope_payload = (42u8)/' \
        'expected `bool`, found `u8`'
    for name in extra missing; do
        if [[ $name == extra ]]; then
            sed '0,/\*calls += 1;/s//\*calls += 2;/' "$out/review.rt" >"$out/$name.rt"
        else
            sed 's/\*recorded += 1;/\*recorded += 0;/' "$out/review.rt" >"$out/$name.rt"
        fi
        if "$compiler" theorem --crate-name mutation "${common[@]}" "${logic[@]}" "${headers[@]}" \
            "${contracts[@]}" --untracked --output "$out/$name.theorem" "${base_proof[@]}" \
            "$out/$name.rt" >"$out/$name.log" 2>&1; then
            echo "Accepted invalid state or charge in $name" >&2
            exit 1
        fi
        grep -Fq 'error: `decide` has goals' "$out/$name.log"
        echo "PASS rejected $name"
    done
    (ulimit -s 256 && timeout 15 "$out/million")
    echo "PASS million transfers on a 256 KiB stack"
    python3 -B "$cli/suspend.py" --backend local --crate input "$root/input.rt" \
        --summary "$out/input.json" -o "$out/input.rt"
    library input "$out/input.rt" "${base_proof[@]}"
    deps "$out/resumable" "$out/input"
    python3 -B "$cli/suspend.py" --backend local --dep input "$root/input.rt" "$out/input.json" \
        "$root/handled.rt" -o "$out/handled.rt"
    app handled "$out/handled.rt"
    exit 0
fi
poll_checks
if [[ ${1:-} == --poll-only ]]; then exit 0; fi
library producer "$root/producer.rt" "${base_proof[@]}"
reject partial "$root/producer.rt" 's/sink.accept(tokens.1/sink.accept(tokens.0/' 'may have been moved'
reject linear "$root/producer.rt" '/^pub async fn read/i struct Ticket(u8);
    /let first =/i\    let ticket = Ticket(*slot);
    /let first =/a\    let Ticket(_before) = ticket;' "can't be dropped"
sed 's/slot.new ≡ slot.old/slot.new ≡ 1/' "$root/producer.rt" >"$out/false.rt"
if "$compiler" theorem --sliced --crate-name mutation "${common[@]}" "${logic[@]}" \
    "${headers[@]}" "${contracts[@]}" --untracked --output "$out/false.theorem" \
    "${base_proof[@]}" "$out/false.rt" >"$out/false.log" 2>&1; then
    echo "Accepted an invalid cancellation postcondition" >&2
    exit 1
fi
for site in first accepted second; do
    grep -Fq "goal await-$site-canceled," "$out/false.log"
done
echo "PASS rejected false cancellation postcondition at every await"

deps "$out/resumable" "$out/producer"
app client "$root/main.rt"
reject receiver "$root/main.rt" '/let future = handler.handle/i\    sink.0 = 9;' 'assigned while it is borrowed'
reject double "$root/main.rt" '/let result = run(complete/i\    let _again = run(complete, polls);' 'may have been moved'
reject overwrite "$root/main.rt" '/let result = run(complete/i\    slot = 9;' 'assigned while it is borrowed'
reject overlap "$root/main.rt" '/let filtered = decide/i\    let twin = parse(\&mut bytes, \&mut gate, \&mut slot);\n    drop(twin);' 'mutably borrowed while it is already borrowed'
reject reply "$root/main.rt" 's/{ Some(41) }/{ Some(true) }/' 'expected `u8`, found `bool`'

deps "$out/resumable"
lower() { python3 -B "$cli/suspend.py" --crate "$1" "$root/$1.rt" -o "$out/$1.rt" "${@:2}"; }
lower input --summary "$out/input.json"
lower handled --dep input "$root/input.rt" "$out/input.json"
sed 's/result ≤ 256/result ≤ 255/' "$root/input.rt" >"$out/changed.rt"
if lower handled --dep input "$out/changed.rt" "$out/input.json" -o "$out/stale-input.rt" >"$out/stale-input.log" 2>&1 ||
   [[ -e "$out/stale-input.rt" ]] || ! grep -Fq 'stale or altered scoped export' "$out/stale-input.log"; then
    echo "unexpected result for a changed producer contract" >&2
    exit 1
fi
library input "$out/input.rt" "${base_proof[@]}"
deps "$out/resumable" "$out/input"
app handled "$out/handled.rt"
deps "$out/resumable"
for name in nested generator instances forward search hygiene; do
    lower "$name"
    app "$name" "$out/$name.rt"
done

lower capture
app capture "$out/capture.rt"
reject twice "$out/capture.rt" 's/k.resume(input)/{ let sent = k.resume(input); let _other = k.resume(input); sent }/' 'may have been moved'
reject lost "$out/capture.rt" '/^fn main()/i fn discard(k: resumable::once::Continuation<bool>) {}' "can't be dropped"
reject forged "$out/capture.rt" 's/k.resume(input)/resumable::once::Answer { value: input }/' 'has no visible field `value`'
reject lost_receipt "$out/capture.rt" 's/k.resume(input)/{ let _ = k.resume(input); loop {} }/' "can't be dropped"
reject shared_write "$out/capture.rt" 's/sequential let/shared let/' 'changes what it captures'
reject wrong_type "$out/capture.rt" 's/k.resume(input)/k.resume(1u8)/' 'expected `bool`, found `u8`'

lower answers
app answers "$out/answers.rt"
reject result_type "$out/answers.rt" 's/let total: u16/let total: bool/' 'expected `bool`, found `u16`'
reject answer_type "$out/answers.rt" 's/let rattle_scope_answer: Result<u16, u8>/let rattle_scope_answer: Result<bool, u8>/' 'expected `bool`, found `u16`'
reject incompatible "$out/answers.rt" 's/(outcome, log)/(outcome, true)/' 'expected `(Result<u16, u8>, bool)`, found `(Result<u16, u8>, u8)`'
reject ambiguous "$out/answers.rt" 's/let rattle_scope_answer: Option<u8>/let rattle_scope_answer/' 'needs a type annotation'

# Keep the reference observations outside the pass under test.
lower transfer
python3 -B "$root/transfer.py" >>"$out/transfer.rt"
app transfer "$out/transfer.rt"
python3 -B "$root/transfer.py" --mutants "$out/transfer.rt"

lower cleanup
app cleanup "$out/cleanup.rt"
reject dangling "$out/cleanup.rt" '/let trace = Cell/i\    let local = 0u8;
    s/select(\&trace, a/select(\&trace, \&local/' "doesn't live long enough"
reject mismatch "$out/cleanup.rt" 's/Err(trace.get())/Err(true)/' 'expected `Result<&u8, u8>`, found `Result<&u8, bool>`'

app reservation "$root/reservation.rt"
reject double_cancel "$root/reservation.rt" '/^        cancel(pending);/a\        cancel(pending);' 'may have been moved'
reject consumed "$root/reservation.rt" '/^        cancel(pending);/a\        let _illegal = run(pending);' 'may have been moved'
# The failing destructor, its caller's cancellation condition and the generic
# cancellation driver are independently checked against declared contracts.
sed 's/effects { λ this-call pending. F-Drop.drop-allows this-call pending }/effects {}/
     s/total_if { F-Drop.drop-total_if this-call pending }/total_if { ⊤ }/
     s/\*self.slot = 0/\*self.slot = 1/
     s/canceled { slot.new ≡ 0 }/canceled { slot.new ≡ amount }/' "$root/reservation.rt" >"$out/unpaid.rt"
if "$compiler" theorem --crate-name reservation "${common[@]}" "${logic[@]}" "${headers[@]}" \
    "${contracts[@]}" --untracked --output "$out/unpaid.theorem" "${base_proof[@]}" \
    "$out/unpaid.rt" >"$out/unpaid.log" 2>&1; then
    echo "Accepted invalid cancellation and destructor contracts" >&2
    exit 1
fi
for goal in await-approved-canceled returns drop-pending-ends drop-pending-allowed; do
    grep -Fq "goal $goal," "$out/unpaid.log"
done
echo "PASS rejected incorrect cleanup, false cancellation, unconditional termination and missing permission"

app refund "$root/refund.rt"
sed 's/total_if { ready ≡ true }/total_if { ⊤ }/
     /effects { λ _ balance/c\    effects {}' "$root/refund.rt" >"$out/free.rt"
if "$compiler" theorem --crate-name free "${common[@]}" "${logic[@]}" "${headers[@]}" \
    "${contracts[@]}" --untracked --output "$out/free.theorem" "${base_proof[@]}" \
    "$out/free.rt" >"$out/free.log" 2>&1; then
    echo "Accepted unconditional refund progress and an erased panic permission" >&2
    exit 1
fi
grep -Fq 'goal drop-_pending-ends,' "$out/free.log"
grep -Fq 'goal drop-_pending-allowed,' "$out/free.log"
echo "PASS rejected unconditional cleanup and missing panic permission"

# The same balance theorem holds without the acknowledgement. The
# cancellation path now waits in the destructor before returning.
sed 's/signal.store(true/signal.store(false/' "$root/refund.rt" >"$out/waiting.rt"
! cmp -s "$root/refund.rt" "$out/waiting.rt" || exit 1
app waiting "$out/waiting.rt" 124 1

src=$root/branches.rt
app branches "$src"
reject alias "$src" 's/pending.sequential(\&mut resume)/pending.shared(\&resume)/' "changes what it captures"
reject consume "$src" '/^fn parse/i struct Ticket(u8);
    /let mut resume =/i\    let ticket = Ticket(1);
    /let mut resume =/c\    let mut resume = move |reply: u8| -> u8 { let Ticket(_id) = ticket; leaf(slot, reply) };' 'only `FnOnce`'
reject reenter "$src" '/pending.sequential/i\    let mut twin = |reply: u8| -> u8 { leaf(slot, reply) };\n    let _first = twin(40);' 'mutably borrowed while it is already borrowed'
reject again "$src" '/pending.sequential/i\    let _early = pending.sequential(\&mut resume);' 'may have been moved'
reject receipt "$src" 's/Receipt { amount: b }/_/; s/(a, b)/(a, a)/' "can't be dropped"
sed 's/slot.old ≡ 40/slot.old ≡ 41/' "$src" >"$out/stale.rt"
if "$compiler" theorem --crate-name stale "${common[@]}" "${logic[@]}" "${headers[@]}" \
    "${contracts[@]}" --untracked --output "$out/stale.theorem" "${base_proof[@]}" \
    "$out/stale.rt" >"$out/stale.log" 2>&1; then
    echo "Accepted a stale precondition on the second branch" >&2
    exit 1
fi
grep -Fq 'goal sequential-requires,' "$out/stale.log"
echo "PASS rejected stale second-call precondition"

# Exercise upstream coroutine tests with the same compiler and core.
async_regressions() {
    local suite=tests/programs
    local -a base_proof
    local name file
    deps
    for name in blocks cancel later/delays later/app; do
        base_proof=()
        for file in "$suite/$name"/proofs/*.antt; do
            base_proof+=(--antt "${file##*/}=$file")
        done
        if [[ -d $suite/$name/specs ]]; then
            for file in "$suite/$name"/specs/*.antt; do
                base_proof+=(--spec "${file##*/}=$file")
            done
        fi
        case $name in
            blocks) app blocks "$suite/$name/src/main.rt" 42 ;;
            cancel) app cancel "$suite/$name/src/main.rt" ;;
            later/delays)
                library delays "$suite/$name/src/lib.rt" "${base_proof[@]}"
                deps "$out/delays"
                ;;
            later/app) app app "$suite/$name/src/main.rt" 42 ;;
        esac
    done
}

async_regressions
