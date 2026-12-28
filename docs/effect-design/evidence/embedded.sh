#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Extract the calls inside disposable HEAD snapshots and check independent clients.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
export RATTLE_ROOT=${RATTLE_ROOT:-$(realpath "$here/../../../rattle")}
out=$(mktemp -d)
echo "Logs: $out"
mkdir "$out/embedded"
git -C "${1:?service checkout}" archive HEAD service | tar -xC "$out/embedded"
git -C "${2:?async checkout}" archive HEAD core runtime | tar -xC "$out/embedded"
cd "$out/embedded"
# Only the comparison copies expose these helpers.
printf '\npub use logging::end;\n' >>service/src/lib.rt
grep -Fxq '        span.end(&before);' service/src/logging.rt
sed -i 's/^        span.end(\&before);$/        end(span, \&before);/' service/src/logging.rt
sed -n '/^pub fn end</,/^}/p' "$here/clients/service.rt" >>service/src/logging.rt
echo '#![targets("x86_64-linux")]' >"$out/service.rt"
echo 'use rattle_service::{Span, end};' >>"$out/service.rt"
sed -n '/^pub fn end_client</,/^}/p' "$here/clients/service.rt" >>"$out/service.rt"
grep -Fxq '        let result = call(&watched.socket);' runtime/src/source.rt
sed -i 's/^        let result = call(\&watched.socket);$/        let result = attempt(\&watched.socket, call);/' runtime/src/source.rt
sed -n '/^pub fn attempt</,/^}/p' "$here/clients/attempt.rt" >>runtime/src/source.rt
sed 's/use adapter::attempt;/use rattle_async::source::attempt;/' "$here/clients/runtime.rt" >"$out/runtime.rt"
if [[ ${3:-} = --explicit ]]; then
    sed -i '/^pub fn end</a\    effects { λ this-call span outcome. P-Span.end-allows this-call span outcome }' service/src/logging.rt
    sed -i '/^pub fn attempt</a\    effects { λ this-call socket work. F-FnMut.call_mut-allows this-call work socket }' runtime/src/source.rt
fi
for package in service runtime; do
    EFFECT_CLIENT="$out/$package.rt" bash "$here/check.sh" "$out" embedded "$package"
done
