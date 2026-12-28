# SPDX-License-Identifier: Apache-2.0
"""Exhaustive small-state settlement study, integer amounts, one approved order.
All transitions are atomic. Different workers may run between any two transitions.
No timers, fairness or progress assumptions. Python >=3.10.
"""

from collections import deque, namedtuple
from dataclasses import dataclass, replace

if not __debug__:
    raise SystemExit("Run with Python assertions enabled")


@dataclass(frozen=True)
class Item:
    phase: str = "idle"  # held, cancelled (still held), released, paid
    permit: bool = False  # volatile, consumed on send or lost on restart
    sent: int = 0
    pending: int = 0
    remote: int = 0  # -1 terminal fence, 0 absent, >0 commits
    receipt: bool = False  # an old snapshot of absence
    checked: bool = False  # stale availability for race experiment


State = namedtuple("State", "approved spent items")
LIMIT = 3
PAID = 3


def reserved(s, amount):
    return sum(
        v for v, x in zip(amount, s.items) if x.phase in ("held", "cancelled", "paid")
    )


def failure(s, amount):
    if not s.approved and any(x.sent for x in s.items):
        return "sent before approval"
    if sum(x.sent for x in s.items) > LIMIT:
        return "order dispatch bound"
    if any(x.remote > 1 for x in s.items):
        return "duplicate remote commit"
    if sum(v * max(0, x.remote) for x, v in zip(s.items, amount)) > PAID:
        return "over-refund"
    if reserved(s, amount) > PAID:
        return "over-reserved"
    if any(x.phase == "released" and x.remote > 0 for x in s.items):
        return "released committed refund"
    if any(x.phase == "paid" and x.remote != 1 for x in s.items):
        return "false payment confirmation"
    return None


def transitions(s, amount, bug):
    if not s.approved:
        yield "approve", s._replace(approved=True)
    # An agent crash destroys all unspent volatile permits but never network messages.
    if any(x.permit for x in s.items) or (bug == "reset" and s.spent):
        yield (
            "restart",
            s._replace(
                spent=0 if bug == "reset" else s.spent,
                items=tuple(replace(x, permit=False) for x in s.items),
            ),
        )
    for i, x in enumerate(s.items):

        def step(action, delta=0, **changes):
            items = list(s.items)
            items[i] = replace(x, **changes)
            return f"{i}:{action}", s._replace(
                items=tuple(items), spent=s.spent + delta
            )

        if x.phase == "idle" and (s.approved or bug == "no-approval"):
            room = reserved(s, amount) + amount[i] <= PAID
            if bug == "split":
                if room and not x.checked:
                    yield step("check", checked=True)
                room = x.checked
            if room:
                yield step("hold", phase="held")
        if x.phase == "held":
            if not x.permit and s.spent < LIMIT:
                yield step("debit", 1, permit=True)
            if x.permit and x.sent <= LIMIT:
                yield step("send", permit=False, pending=x.pending + 1, sent=x.sent + 1)
            yield step(
                "cancel",
                phase="released" if bug == "release" else "cancelled",
                permit=False,
            )
        if x.pending:
            yield step("lost", pending=x.pending - 1)
            remote = x.remote
            if remote >= 0:
                remote = remote + 1 if bug == "fresh-key" else 1
            yield step("deliver", pending=x.pending - 1, remote=remote)
        if x.phase in ("held", "cancelled") and x.remote > 0:
            yield step("confirm", phase="paid", permit=False)
        if x.phase == "cancelled" and x.remote == 0:
            # Linearizable provider action. Every delayed request will see the fence.
            if bug != "wait":
                yield step("fence", remote=-1)
            if bug == "lookup" and not x.receipt:
                yield step("read-absent", receipt=True)
        if x.phase == "cancelled" and (x.remote == -1 or x.receipt):
            yield step("free", phase="released")


def explore(amount, bug="none", target=None):
    start = State(False, 0, (Item(), Item()))
    prev = {start: None}
    todo = deque([start])
    edges = 0
    stalled = 0
    while todo:
        s = todo.popleft()
        bad = failure(s, amount)
        if (target is None and bad) or (target is not None and target(s)):
            path = []
            while prev[s]:
                s, label = prev[s]
                path.append(label)
            return len(prev), edges, bad or "target", list(reversed(path))
        if bug in ("none", "wait"):
            assert sum(x.sent + int(x.permit) for x in s.items) <= s.spent <= LIMIT
            assert all(x.phase != "released" or x.remote == -1 for x in s.items)
            assert all(0 <= x.pending <= x.sent for x in s.items)
            assert all(
                x.remote <= 0 or x.phase in ("held", "cancelled", "paid")
                for x in s.items
            )
            assert (
                sum(v * max(0, x.remote) for v, x in zip(amount, s.items))
                <= reserved(s, amount)
                <= PAID
            )
            assert s.approved or s.spent == 0
            # No further debit is possible despite an unresolved operation.
            if s.spent == LIMIT and any(
                x.phase == "held" and not x.permit and x.pending == 0 and x.remote == 0
                for x in s.items
            ):
                stalled += 1
        for action, t in transitions(s, amount, bug):
            edges += 1
            if bug in ("none", "wait"):
                assert t.spent >= s.spent
                assert all(
                    a.remote == 0 or a.remote == b.remote
                    for a, b in zip(s.items, t.items)
                )
                assert all(
                    a.remote == -1
                    for a, b in zip(s.items, t.items)
                    if a.phase != "released" and b.phase == "released"
                )
            if t not in prev:
                prev[t] = (s, action)
                todo.append(t)
    return len(prev), edges, None, stalled


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run with assertions enabled")
    for a in [(2, 2), (1, 2), (1, 1)]:
        n, e, bad, blocked = explore(a)
        assert bad is None and blocked > 0
        print(
            a,
            n,
            "states",
            e,
            "transitions",
            blocked,
            "states with an unfunded unresolved item",
        )
    n, e, bad, _ = explore((2, 2), "wait")
    assert not bad

    def stranded(s):
        return any(
            x.phase == "cancelled" and x.remote == 0 and x.pending == 0 and x.sent > 0
            for x in s.items
        ) and not list(transitions(s, (2, 2), "wait"))

    _, _, _, witness = explore((2, 2), "wait", stranded)
    assert isinstance(witness, list)
    print(
        "wait without fence",
        n,
        "states",
        e,
        "transitions, safe with stranded reservation ->",
        " ".join(witness),
    )
    for bug in ["no-approval", "split", "release", "lookup", "fresh-key", "reset"]:
        n, e, bad, path = explore((2, 2), bug)
        assert bad
        print(bug, bad, "->", " ".join(path))
    for bug in ["release", "lookup", "split"]:
        _, _, _, path = explore(
            (2, 2), bug, lambda s: sum(max(0, x.remote) * 2 for x in s.items) > PAID
        )
        assert isinstance(path, list)
        print(bug, "over-refund ->", " ".join(path))
