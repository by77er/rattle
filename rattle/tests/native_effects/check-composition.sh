#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# From rattle/ with the development compiler, extractor, standard library
# and app fixture built together. Pass compare.sh's output to include service.
set -euo pipefail
export RATTLE=build/effects RATTLE_LOGIC_ARGS=compiler/cli/requests/tests/logic.args
root=tests/native_effects
dir=compiler/cli/requests
python3 -B "$dir/tests/test_tap.py"
python3 -B "$dir/tests/test_enforce.py"
bash "$dir/tests/enforce.sh"
bash "$root/generated_frames/variants.sh"
bash "$root/polymorphic/variants.sh" "$@"
bash "$root/history/variants.sh"
bash "$root/history/native.sh"
bazel-bin/tests/native_effects/lifecycle/lifecycle
