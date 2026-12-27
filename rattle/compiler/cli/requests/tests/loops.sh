# SPDX-License-Identifier: Apache-2.0
# Sourced by certificates.sh with the same target and theorem arguments.
mkdir -p "$tmp/charged"/{src,proofs}
cat >"$tmp/charged/src/main.rt" <<'RT'
pub trait Poll {
    fn poll(&self);
}

pub struct Fixed { pub flag: bool }
impl Poll for Fixed {
    fn poll(&self) {}
}

pub fn spin<P: Poll>(p: &P, wait: bool, fire: bool) {
    while wait {
        if fire {
            p.poll();
            break;
        }
    }
}
RT
cp tests/native_effects/retry/proofs/Lib.antt "$tmp/charged/proofs/"
echo 'pub mod TreeBudget' >>"$tmp/charged/proofs/Lib.antt"
echo '{"spin":{"root":"retry::spin","operation":"retry::Poll::poll","maximum":1}}' >"$tmp/charged.json"
bazel-bin/compiler/cli/requests/requests mir "${common[@]}" "${interfaces[@]}" \
    --output "$tmp/charged.ir" "$tmp/charged/src/main.rt"
python3 "$dir/certify.py" --tree --local-link "$tmp/charged.ir" "$tmp/charged.json" >"$tmp/charged/proofs/TreeBudget.antt"
check charged ''
# The budget is unchanged. Removing the break now lets the charged path
# return to the loop head without the full reserve for another iteration.
cp -r "$tmp/charged" "$tmp/repeated"
sed -i '/break;/d' "$tmp/repeated/src/main.rt"
check repeated spin_tree "2 ≤ 1"

mkdir -p "$tmp/sparse"/{src,proofs}
cat >"$tmp/sparse/src/main.rt" <<'RT'
pub trait Poll {
    fn poll(&self);
}

pub fn scan<P: Poll>(p: &P, limit: u64, enabled: bool) {
    let _unrelated = 42u64;
    let mut n = 0u64;
    while n < limit {
        if enabled {
            p.poll();
        }
        n += 1;
    }
}
RT
cp tests/native_effects/retry/proofs/Lib.antt "$tmp/sparse/proofs/"
echo '{"scan":{"root":"retry::scan","operation":"retry::Poll::poll","maximum":"limit"}}' >"$tmp/sparse.json"
attach sparse "$tmp/sparse.json"
check sparse ''
cp -r "$tmp/sparse" "$tmp/stalled"
sed -i 's/n += 1;/n += 0;/' "$tmp/stalled/src/main.rt"
check stalled scan_budget

mkdir -p "$tmp/down"/{src,proofs}
cat >"$tmp/down/src/main.rt" <<'RT'
pub trait Poll {
    fn poll(&self);
}

pub fn drain<P: Poll>(p: &P, limit: u64) {
    let mut left = limit;
    while left > 0 {
        p.poll();
        left -= 1;
    }
}
RT
cp tests/native_effects/retry/proofs/Lib.antt "$tmp/down/proofs/"
echo '{"drain":{"root":"retry::drain","operation":"retry::Poll::poll","maximum":"limit"}}' >"$tmp/down.json"
attach down "$tmp/down.json"
check down ''
cp -r "$tmp/down" "$tmp/double"
sed -i '/p.poll();/a\        p.poll();' "$tmp/double/src/main.rt"
check double drain_budget
