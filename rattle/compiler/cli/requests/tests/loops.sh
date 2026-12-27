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
check repeated spin_tree "3 ≤ 2"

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

# The first iteration may spend a call and carry a cleared flag across
# the back edge. The next may spend one more call before exiting.
mkdir -p "$tmp/two_state"
cp -r "$tmp/charged"/{src,proofs} "$tmp/two_state/"
sed -i 's/, fire: bool/, mut fire: bool/; /break;/i\            fire = false;\n        } else {\n            p.poll();' "$tmp/two_state/src/main.rt"
sed 's/"maximum":1/"maximum":2/' "$tmp/charged.json" >"$tmp/two_state.json"
bazel-bin/compiler/cli/requests/requests mir "${common[@]}" "${interfaces[@]}" \
    --output "$tmp/two_state.ir" "$tmp/two_state/src/main.rt"
python3 "$dir/certify.py" --tree --local-link "$tmp/two_state.ir" "$tmp/two_state.json" >"$tmp/two_state/proofs/TreeBudget.antt"
check two_state ''
cp -r "$tmp/two_state" "$tmp/reset"
sed -i 's/fire = false;/fire = true;/' "$tmp/reset/src/main.rt"
check reset spin_tree
cp -r "$tmp/two_state" "$tmp/one_credit"
cp "$tmp/charged/proofs/TreeBudget.antt" "$tmp/one_credit/proofs/"
check one_credit spin_tree ".cost ≤ 1"
# The opposite polarity has the same bound. Transfer on a true literal
# must be precise too, or the false branch could repeat forever.
cp -r "$tmp/two_state" "$tmp/armed"
sed -i 's/break;/fire = true;/;s/fire = false;/break;/' "$tmp/armed/src/main.rt"
check armed ''

# Each branch has its own counter and its own invariant. A literal
# bound can be inferred from the guard just like an argument. The
# fixed loop needs a rate of two to establish both lower and upper bounds.
mkdir -p "$tmp/mixed"/{src,proofs}
cat >"$tmp/mixed/src/main.rt" <<'RT'
pub trait Poll {
    fn poll(&self);
}

pub fn mixed<P: Poll>(p: &P, limit: u64, forward: bool) {
    if forward {
        let mut n = 0u64;
        while n < limit {
            p.poll();
            n += 1;
        }
    } else {
        let mut left = limit;
        while left > 0 {
            p.poll();
            left -= 1;
        }
    }
}

pub fn fixed<P: Poll>(p: &P) {
    let mut n = 0u64;
    while n < 4 {
        p.poll();
        p.poll();
        n += 1;
    }
}
RT
cp tests/native_effects/retry/proofs/Lib.antt "$tmp/mixed/proofs/"
cat >"$tmp/mixed.json" <<'RULES'
{
  "mixed": {"root":"retry::mixed","operation":"retry::Poll::poll","maximum":"limit"},
  "fixed": {"root":"retry::fixed","operation":"retry::Poll::poll","minimum":8,"maximum":8}
}
RULES
attach mixed "$tmp/mixed.json"
check mixed ''
cp -r "$tmp/mixed" "$tmp/mixed_bad"
sed -i '/left -= 1;/i\            p.poll();' "$tmp/mixed_bad/src/main.rt"
check mixed_bad mixed_budget
cp -r "$tmp/mixed" "$tmp/short"
sed -i '/while n < 4 {/ {n;d;}' "$tmp/short/src/main.rt"
check short fixed_budget
