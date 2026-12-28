#!/bin/bash
set -euo pipefail
[[ $# = 3 && $2 =~ ^(current|explicit|infer|seven|embedded)$ && $3 =~ ^(service|core|runtime)$ ]] || exit 2
root=$(realpath "$1")
shift
cd "${RATTLE_ROOT:?provide the absolute path to the rattle subdirectory}"
dir=$root/$1/$2
case $2 in
  service) name=rattle_service ;;
  core) name=async_core ;;
  runtime) name=rattle_async ;;
esac
out=$(mktemp -d "${TMPDIR:-/tmp}/compare.XXXXXXXX")
echo "$out"
mkdir -p "$out"
mapfile -t logic <compiler/cli/requests/tests/logic.args
interfaces=()
contracts=()
for crate in core os access global alloc heap std; do
  file=bazel-bin/library/$crate/$crate
  interfaces+=(--interface "$file.rti" --codegen-interface "$file.rtc")
  contracts+=(--contracts "$file.contracts")
done
rattle=${RATTLE:-build/effects}
common=(--threads 2 --library-crates core,os,access,global,alloc,heap,std)
if [[ $2 = runtime ]]; then
    specs=()
    for f in "$root/$1/core"/specs/*.antt; do specs+=(--antt "${f##*/}=$f"); done
    base="$out/async_core"
    "$rattle" interface --crate-name async_core --output "$base.rti" --codegen-output "$base.rtc" "${common[@]}" "${interfaces[@]}" "$root/$1/core/src/lib.rt"
    "$rattle" contracts --crate-name async_core --output "$base.contracts" "${common[@]}" "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" "${specs[@]}" --untracked "$root/$1/core/src/lib.rt"
    interfaces+=(--interface "$base.rti" --codegen-interface "$base.rtc")
    contracts+=(--contracts "$base.contracts")
fi
args=()
if [[ -n ${EFFECT_CLIENT:-} ]]; then
    # Check the producer against the very contracts handed to its client.
    specs=()
    for f in "$dir"/specs/*.antt; do specs+=(--antt "${f##*/}=$f"); done
    base="$out/$name"
    "$rattle" interface --crate-name "$name" --output "$base.rti" --codegen-output "$base.rtc" "${common[@]}" "${interfaces[@]}" "$dir/src/lib.rt"
    "$rattle" contracts --crate-name "$name" --output "$base.contracts" "${common[@]}" "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" "${specs[@]}" --untracked "$dir/src/lib.rt"
    args+=(--contracts "$base.contracts")
else
    for f in "$dir"/specs/*.antt; do args+=(--spec "${f##*/}=$f"); done
fi
for f in "$dir"/proofs/*.antt; do args+=(--antt "${f##*/}=$f"); done
"$rattle" theorem --sliced --crate-name "$name" --output "$out/$name.theorem" "${common[@]}" "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" "${args[@]}" --untracked "$dir/src/lib.rt"
"$rattle" typing --sliced --crate-name "$name" --output "$out/$name.typing" "${common[@]}" "${logic[@]}" "${contracts[@]}" "$out/$name.theorem"
echo "$1/$2 passed theorem and typing"

# Optionally prove a second crate against freshly exported contracts.
if [[ -n ${EFFECT_CLIENT:-} ]]; then
    interfaces+=(--interface "$base.rti" --codegen-interface "$base.rtc")
    contracts+=(--contracts "$base.contracts")
    # Compile the generic callback adapter without visibility of the socket client.
    attempt=$(dirname "$EFFECT_CLIENT")/attempt.rt
    if [[ $2 = runtime && -f $attempt ]]; then
        base="$out/adapter"
        adapter=(--crate-name adapter --threads 1 --library-crates core)
        core=bazel-bin/library/core/core
        deps=(--interface "$core.rti" --codegen-interface "$core.rtc")
        "$rattle" interface "${adapter[@]}" --output "$base.rti" --codegen-output "$base.rtc" "${deps[@]}" "$attempt"
        "$rattle" contracts "${adapter[@]}" --output "$base.contracts" "${logic[@]}" "${deps[@]}" --contracts "$core.contracts" --untracked "$attempt"
        "$rattle" theorem --sliced "${adapter[@]}" --output "$base.theorem" "${logic[@]}" "${deps[@]}" --contracts "$core.contracts" --contracts "$base.contracts" --antt Lib.antt=tests/native_effects/frames/proofs/Lib.antt --untracked "$attempt"
        "$rattle" typing --sliced "${adapter[@]}" --output "$base.typing" "${logic[@]}" --contracts "$core.contracts" "$base.theorem"
        interfaces+=(--interface "$base.rti" --codegen-interface "$base.rtc")
        contracts+=(--contracts "$base.contracts")
    fi
    consumer_theorem() {
        "$rattle" theorem --sliced --crate-name consumer --output "$2" "${common[@]}" "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" --antt Lib.antt=tests/native_effects/frames/proofs/Lib.antt --untracked "$1"
    }
    consumer_theorem "$EFFECT_CLIENT" "$out/consumer.theorem"
    "$rattle" typing --sliced --crate-name consumer --output "$out/consumer.typing" "${common[@]}" "${logic[@]}" "${contracts[@]}" "$out/consumer.theorem"
    echo "$1/$2 external client passed theorem and typing"

    # Reuse exactly the successful client's dependencies, with a fresh proof cache.
    reject_client() {
        local label=$1 caller=$2 goal=$3 log="$out/$1.log" src="$out/$1.rt"
        if cmp -s "$EFFECT_CLIENT" "$src"; then
            echo "$label mutation no longer applies" >&2
            exit 1
        fi
        if consumer_theorem "$src" "$out/$label.theorem" >"$log" 2>&1; then
            echo "Unexpected acceptance of $label" >&2
            exit 1
        fi
        if ! grep -Fq "error: \`$caller\` has goals" "$log" ||
           ! grep -Eq "^[[:space:]]+goal $goal, line [0-9]+ : DoesNoMore " "$log" ||
           [[ $(grep -c '^error:' "$log") != 1 || $(grep -c '^[[:space:]]*goal ' "$log") != 1 ]]; then
            echo "Unexpected failure for $label" >&2
            cat "$log" >&2
            exit 1
        fi
        echo "$label rejected at $goal"
    }
    case "$1/$2" in
        current/service)
            sed '/P-Span.end-allows this-call first/s/ ∪$//; /Q-Span.end-allows this-call second/d' \
                "$EFFECT_CLIENT" >"$out/missing_second_span.rt"
            reject_client missing_second_span finish_two_client finish_two-allowed
            ;;
        current/runtime)
            # Change only the authorized socket. Keep pre/post and the actual call on socket.
            sed '/^pub fn next_attempt</s/socket: \&TcpStream, work:/socket: \&TcpStream, other: \&TcpStream, work:/;
                 /F-FnMut.call_mut-allows/s/socket work\.\(.*\)work socket/socket other work.\1work other/' \
                "$EFFECT_CLIENT" >"$out/wrong_socket.rt"
            reject_client wrong_socket next_attempt attempt-allowed
            ;;
    esac
fi
