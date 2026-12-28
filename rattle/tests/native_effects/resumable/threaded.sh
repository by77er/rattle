#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run from rattle/ with the matching Linux standard library and checked logic.
set -euo pipefail
case ${1:-} in
    ''|--extended) ;;
    *) echo "usage: bash $0 [--extended]" >&2; exit 2 ;;
esac
root=tests/native_effects/resumable
compiler=${RATTLE:-build/effects}
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mapfile -t logic <"${RATTLE_LOGIC_ARGS:-compiler/cli/requests/tests/logic.args}"
host=("${logic[@]:0:${#logic[@]}-2}" --logic RattleLinuxHost=logic/linux/host/src
      --checked-logic bazel-bin/bazel/checked_linux_logic)
host[1]=bazel-bin/bazel/linux_logic.hashes

include() {
    headers+=(--interface "$1.rti" --codegen-interface "$1.rtc")
    contracts+=(--contracts "$1.contracts")
    theorems+=("$1.theorem")
}

dependencies() {
    headers=()
    contracts=()
    theorems=()
    local names=core name
    if [[ $1 == std ]]; then names=core,os,access,global,alloc,heap,std; fi
    common=(--threads 1 --library-crates "$names")
    for name in ${names//,/ }; do include "bazel-bin/library/$name/$name"; done
    shift
    for name in "$@"; do include "$tmp/$name"; done
}

# All proof products are local to this invocation. Keep each executable's
# dependency graph separate, particularly for the core-only producers.
modules() {
    local dir=$1 spec_flag=$2 file
    specs=()
    proofs=()
    if [[ -d "$dir/specs" ]]; then
        for file in "$dir"/specs/*.antt; do specs+=("$spec_flag" "${file##*/}=$file"); done
    fi
    if [[ "$dir" == tests/programs/levels/code ]]; then
        # The fork infers permissions for both callbacks. Extend the two
        # proof records locally to prove the additional inclusion goals.
        sed '/^once _ = record {/a\  step-allowed = λ _ _ _ allowed. (allowed, tt);
             /^changing _ = record {/a\  step-allowed = λ _ _ _ allowed. (allowed, tt);' \
            "$dir/proofs/Lib.antt" >"$tmp/levels.antt"
        proofs=(--antt Lib.antt="$tmp/levels.antt")
    elif [[ -d "$dir/proofs" ]]; then
        for file in "$dir"/proofs/*.antt; do proofs+=(--antt "${file##*/}=$file"); done
    else
        proofs=(--antt Lib.antt=effects/proofs/Lib.antt)
    fi
}

library() {
    local name=$1 dir=$2 base=$tmp/$1 src=$2/src/lib.rt
    modules "$dir" --antt
    local args=(--crate-name "$name" "${common[@]}" "${headers[@]}")
    "$compiler" interface "${args[@]}" --output "$base.rti" --codegen-output "$base.rtc" "$src"
    local proof=("${logic[@]}" "${contracts[@]}" --untracked)
    "$compiler" contracts "${args[@]}" "${proof[@]}" --output "$base.contracts" "${specs[@]}" "$src"
    "$compiler" theorem "${args[@]}" "${proof[@]}" --contracts "$base.contracts" \
        --output "$base.theorem" "${proofs[@]}" "$src"
    "$compiler" typing --crate-name "$name" "${common[@]}" "${logic[@]}" "${contracts[@]}" \
        --output "$base.typing" "$base.theorem"
    echo "PASS $name theorem and typing"
}

app() {
    local name=$1 dir=$2 expected=$3 src=${4:-$2/src/main.rt}
    modules "$dir" --spec
    "$compiler" theorem --crate-name "$name" "${common[@]}" "${logic[@]}" "${headers[@]}" \
        "${contracts[@]}" --untracked --output "$tmp/$name.theorem" "${specs[@]}" "${proofs[@]}" "$src"
    "$compiler" verdict --crate-name "$name" --threads 1 "${host[@]}" --output "$tmp/$name" \
        "${theorems[@]}" "$tmp/$name.theorem"
    [[ -x "$tmp/$name" && ! -e "$tmp/$name.axioms" ]]
    local status i
    for i in {1..10}; do
        status=0
        timeout 15 "$tmp/$name" >"$tmp/$name.stdout" || status=$?
        if [[ -f "$dir/expected.txt" ]]; then cmp "$dir/expected.txt" "$tmp/$name.stdout"; fi
        if (( status != expected )); then
            echo "unexpected exit $status from $name run $i" >&2
            exit 1
        fi
    done
    echo "PASS $name unconditional verdict and 10 runs (exit $expected)"
}

reject() {
    local name=$1 edit=$2 diagnostic=$3
    sed "$edit" "$root/threaded.rt" >"$tmp/$name.rt"
    if cmp -s "$root/threaded.rt" "$tmp/$name.rt" || \
       "$compiler" mir --crate-name "$name" "${common[@]}" "${headers[@]}" \
           --output "$tmp/$name.mir" "$tmp/$name.rt" >"$tmp/$name.log" 2>&1 ||
       ! grep -Fq "$diagnostic" "$tmp/$name.log"; then
        echo "unexpected result for $name" >&2
        head "$tmp/$name.log" >&2
        exit 1
    fi
    echo "PASS rejected $name"
}

dependencies std
app migrating tests/programs/migrating 42
dependencies core
library resumable effects/resumable
dependencies std resumable
app threaded "$root" 0 "$root/threaded.rt"
reject send '/let mut context/i\    thread::join(move || drop(task), || ());' 'implement `Send`'
reject pin '/let first =/a\    let moved = task;\n    task = moved;' "pinned value can't be moved"
reject overwrite '/let first =/a\    *state = 10;' "assigned while it is borrowed"

if [[ ${1:-} == --extended ]]; then
    dependencies core
    library a tests/programs/separate/a
    dependencies core a
    library b tests/programs/separate/b
    dependencies std a b
    app c tests/programs/separate/c 42

    dependencies std
    library low tests/programs/destructors/layers/low
    dependencies std low
    library mid tests/programs/destructors/layers/mid
    dependencies std low mid
    app app tests/programs/destructors/layers/app 0

    dependencies core
    library hidden tests/programs/levels/hidden
    dependencies core hidden
    app linked tests/programs/levels/linked 3
    dependencies std
    library code tests/programs/levels/code
    library clauses tests/programs/by_hand/clauses

    dependencies std
    library pipes tests/programs/impl_trait/pipes
    dependencies std pipes
    app plumber tests/programs/impl_trait/plumber 0
    dependencies std
    app async_blocks tests/dialect/async_blocks 0 tests/dialect/async_blocks/src/main.rs
fi
