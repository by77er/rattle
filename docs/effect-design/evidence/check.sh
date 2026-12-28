#!/bin/bash
set -euo pipefail
[[ $# = 3 && $2 =~ ^(current|explicit|infer|seven)$ && $3 =~ ^(service|core|runtime)$ ]] || exit 2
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
    "$rattle" theorem --sliced --crate-name consumer --output "$out/consumer.theorem" "${common[@]}" "${logic[@]}" "${interfaces[@]}" "${contracts[@]}" --antt Lib.antt=tests/native_effects/frames/proofs/Lib.antt --untracked "$EFFECT_CLIENT"
    "$rattle" typing --sliced --crate-name consumer --output "$out/consumer.typing" "${common[@]}" "${logic[@]}" "${contracts[@]}" "$out/consumer.theorem"
    echo "$1/$2 external client passed theorem and typing"
fi
