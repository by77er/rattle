#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
cd "$(dirname "$0")/../../.."
here=tests/native_effects/correspondence
tool=$(realpath -e "${CORRESPONDENCE_TOOL:-bazel-bin/$here/correspondence}")
temp=$(mktemp -d)
trap 'rm -r -- "$temp"' EXIT
python3 -B compiler/cli/scoped/check.py --core --suspend --native -o "$temp/app" \
    app=tests/native_effects/resumable/nested.rt
timeout 15 "$temp/app/checked/app"
python3 -B "$here/compare.py" "$tool" "$temp/app"
