#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Check a generated Lib.antt with a standalone verdict. Run from rattle/.
set -euo pipefail
if (( $# < 3 )); then
    echo 'Usage: bash verdict.sh OUTPUT CERTIFICATE [ordinary verdict arguments without --output]' >&2
    exit 2
fi
output=$1
certificate=$2
shift 2
for arg in "$@"; do
    case "$arg" in
        --output|--antt|--image|--mir)
            echo "Unsupported option for a standalone request verdict: $arg" >&2
            exit 2 ;;
    esac
done
if [[ -e $output || -L $output || -e $output.axioms || -L $output.axioms ]]; then
    echo "Choose an unused output path: $output" >&2
    exit 2
fi
# Keep the compiler's trusted cache private and fresh. A compiler predating
# the verdict extension may accept --antt but skip the companion check.
tmp=$(mktemp -d "$(dirname -- "$output")/.request-verdict.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
if ! build/effects verdict --output "$tmp/app" --antt "Lib.antt=$certificate" "$@" 2>"$tmp/log"; then
    cat "$tmp/log" >&2
    exit 1
fi
cat "$tmp/log" >&2
for module in RequestInput TreeBudget; do
    if [[ ! -s "$tmp/app.cache/$module.oantt" ]]; then
        echo "No $module check recorded. Rebuild the experimental compiler." >&2
        exit 1
    fi
done
if [[ -e "$tmp/app.axioms" ]]; then
    mv -- "$tmp/app.axioms" "$output.axioms"
fi
mv -- "$tmp/app" "$output"
