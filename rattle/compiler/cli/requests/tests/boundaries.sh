#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run from rattle/ after building the requests tool and native app.
set -euo pipefail
root=tests/native_effects
tmp=$(mktemp -d "$root/compare_XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
cp -r "$root/app" "$tmp/"
sed -i "s/let b = adapters::production(b'R');/let b = adapters::production(adapters::production(b'R'));/" "$tmp/app/src/main.rt"
grep -F 'production(adapters::production(' "$tmp/app/src/main.rt"
"${BAZEL:-bazel}" build --//bazel:rattle=//:native_effects "//$tmp/app:app"
args=(--library-crates core,os,access,global,alloc,heap,std)
add_interface() {
    args+=(--interface "$1.rti" --codegen-interface "$1.rtc")
}
for n in core os access global alloc heap std; do
    add_interface "bazel-bin/library/$n/$n"
done
extract() {
    bazel-bin/compiler/cli/requests/requests mir --crate-name "$1" --output "$tmp/$2.ir" "${args[@]}" "$3"
}
for n in requests adapters; do
    extract "$n" "$n" "$root/$n/src/lib.rt"
    add_interface "bazel-bin/$root/$n/$n"
done
extract app original "$root/app/src/main.rt"
extract app extra "$tmp/app/src/main.rt"
PYTHONPATH=compiler/cli/requests python3 -B - "$tmp" <<'PY'
import sys
from pathlib import Path
from certify import discover, generate_tree

def read(name):
    return [line.split("\t") for line in (Path(sys.argv[1]) / (name + ".ir")).read_text().splitlines()]

operation = "requests::Tap::observe"
for version in ("original", "extra"):
    app = read(version)
    rule = {"test": dict(root="app::main", operation=operation, maximum=3)}
    try:
        generate_tree(app, rule)
    except ValueError as error:
        print(version, "local generation:", error)
    # Diagnostic only. Identical imported metadata occurs in multiple projections.
    rows = app + read("adapters") + read("requests")
    metadata = dict.fromkeys(tuple(r) for r in rows if r[0] in ("op", "impl"))
    joined = [list(r) for r in metadata] + [r for r in rows if r[0] not in ("op", "impl")]
    root = next(int(r[1]) for r in app if r[0] == "fn" and r[2] == "app::main")
    _, _, names, _, bounds, _ = discover(joined, operation, [root])
    print(version, "unchecked bounds:", {names[k]: v for k, v in bounds.items()})
    for line in generate_tree(joined, rule).splitlines():
        if line.startswith("test_bodies = "):
            print(line)
PY
for binary in "bazel-bin/$root/app/app" "bazel-bin/$tmp/app/app"; do
    "$binary" 2>"$tmp/stderr"
    od -tx1 "$tmp/stderr"
    objdump -d --disassemble=app::main "$binary"
done
if cmp -s "bazel-bin/$root/app/app" "bazel-bin/$tmp/app/app"; then
    echo 'Identical executables'
else
    echo 'Executables differ'
fi
