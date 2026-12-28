"""Run from any directory. The child mode operates only on the parent's temp fixture."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import partial
import multiprocessing
import os
from tempfile import TemporaryDirectory
from threading import Barrier

from durable import Request, Stores, transaction

if not __debug__:
    raise SystemExit("Run with Python assertions enabled")

A = Request("a", "north", "42", 1, "USD", 2)
B = replace(A, key="b", amount=1)
C = replace(A, key="c")


def race(*jobs):
    barrier = Barrier(len(jobs))

    def run(job):
        barrier.wait(timeout=15)
        return job()

    with ThreadPoolExecutor(len(jobs)) as pool:
        return list(pool.map(run, jobs))


def fixture(root):
    s = Stores(root)
    s.initialize()
    assert not s.reserve(A)
    s.approve(A)
    return s


def reject(job):
    try:
        job()
    except ValueError:
        return
    raise AssertionError("conflicting identity accepted")


def identity_and_budget(s):
    assert s.reserve(A) and s.reserve(B)
    assert not s.reserve(A)
    assert s.debit(replace(A, key="missing")) is None
    for edit in (dict(tenant="south"), dict(order="43"), dict(currency="EUR"), dict(epoch=2)):
        assert not s.reserve(replace(A, key="new", **edit))
    for bad in (True, -1, 0, 1.5):
        reject(lambda: s.reserve(replace(A, key="new", amount=bad)))
    t = s.debit(A)
    assert s.dispatch(t, B) is None
    for edit in (dict(tenant="south"), dict(order="43"), dict(currency="EUR"),
                 dict(epoch=2), dict(amount=1)):
        altered = replace(A, **edit)
        reject(lambda: s.reserve(altered))
        reject(lambda: s.dispatch(t, altered))
        reject(lambda: s.cancel(altered))
    assert s.audit(A) == ["live"]
    # Race copies of the same handle, then try it again with a fresh store object.
    packets = race(*[partial(s.dispatch, t, A)] * 6)
    assert packets.count(A) == 1
    assert Stores(s.local.parent).dispatch(t, A) is None
    assert s.decision(next(p for p in packets if p), "paid") == "paid"
    for edit in (dict(tenant="south"), dict(order="43"), dict(currency="EUR"),
                 dict(epoch=2), dict(amount=1)):
        altered = replace(A, **edit)
        reject(lambda: s.decision(altered, "paid"))
        reject(lambda: s.decision(altered, "refused"))
    # Six workers compete for the last two credits on one order through two keys.
    tickets = race(*[partial(s.debit, req) for req in [A, B] * 3])
    assert sum(x is not None for x in tickets) == 2
    assert s.audit(A) == ["sent", "live", "live"]
    assert s.reconcile(A) == "paid"
    s.cancel(B)
    assert s.reconcile(B) == "refused"
    reject(lambda: s.decision(replace(B, amount=2), "paid"))
    assert s.audit(A) == ["sent", "void", "void"]
    assert s.reserve(replace(B, key="d"))
    assert s.debit(replace(B, key="d")) is None
    for edit in (dict(tenant="south"), dict(order="43")):
        independent = replace(A, key="new-" + next(iter(edit)), **edit)
        s.approve(independent)
        assert s.reserve(independent) and s.debit(independent)
        assert s.audit(independent) == ["live"]


def ordering(s, mode):
    assert sum(race(partial(s.reserve, A), partial(s.reserve, C))) == 1
    with transaction(s.local) as db:
        key, = db.execute("SELECT k FROM refunds").fetchone()
    req, other = (A, C) if key == A.key else (C, A)
    packet = s.dispatch(s.debit(req), req)
    pending = s.debit(req)
    s.cancel(req)
    assert s.dispatch(pending, req) is None
    assert s.debit(req) is None and not s.reserve(other)
    if mode == "commit first":
        s.decision(packet, "paid")  # drop the reply
    elif mode == "fence first":
        s.decision(req, "refused")  # drop the reply
    a, b = race(partial(s.decision, packet, "paid"), partial(s.reconcile, req))
    assert a == b == s.reconcile(req)
    if mode != "race":
        assert a == ("paid" if mode == "commit first" else "refused")
    assert s.decision(packet, "paid") == a  # delayed duplicate
    assert s.reserve(other) == (a == "refused")
    if a == "refused":
        assert s.dispatch(s.debit(other), other) == other
        assert s.debit(other) is None
    s.audit(req)


def cancel_dispatch(s):
    assert s.reserve(A)
    ticket = s.debit(A)
    packet, _ = race(partial(s.dispatch, ticket, A), partial(s.cancel, A))
    assert s.dispatch(ticket, A) is None
    assert s.audit(A) == (["sent"] if packet else ["void"])
    assert s.reconcile(A) == "refused"
    if packet:
        assert s.decision(packet, "paid") == "refused"
    s.audit(A)


def crash_worker(root, step):
    s = Stores(root)
    t = s.debit(A)
    assert t is not None
    if step != "debit":
        assert s.dispatch(t, A) == A
    if step == "provider":
        assert s.decision(A, "paid") == "paid"
    os._exit(47)  # after the chosen operation committed, before caller receipt


def crash_scenario(root):
    s = fixture(root)
    assert s.reserve(A)
    ctx = multiprocessing.get_context("spawn")
    for i, step in enumerate(("debit", "dispatch", "provider")):
        child = ctx.Process(target=crash_worker, args=(root, step))
        child.start()
        child.join(30)
        if child.is_alive():
            child.terminate()
            child.join()
            raise TimeoutError(step)
        assert child.exitcode == 47
        s = Stores(root)
        assert s.audit(A) == ["live" if i == 0 else "void"] + ["sent"] * i
        s.restart()
        assert s.audit(A) == ["void"] + ["sent"] * i
        assert s.dispatch(i + 1, A) is None  # stale handle from before restart
        assert not s.reserve(C)
        if step != "provider":
            assert s.reconcile(A) is None
    assert s.reconcile(A) == "paid"  # recover lost positive reply
    assert s.decision(A, "paid") == "paid"  # earlier packet arrives later
    assert s.reserve(B) and s.debit(B) is None
    assert s.audit(A) == ["void", "sent", "sent"]


def absence(s, unsafe):
    assert s.reserve(A)
    packet = s.dispatch(s.debit(A), A)
    s.cancel(A)
    assert s.decision(A) is None  # true at this instant
    if unsafe:
        # Deliberate mutant. Only here does a lookup replace the provider fence.
        with transaction(s.local) as db:
            db.execute("UPDATE refunds SET phase='refused' WHERE k=?", (A.key,))
        assert s.decision(packet, "paid") == "paid"
    else:
        assert not s.reserve(C)
        assert s.reconcile(A) == "refused"
        assert s.decision(packet, "paid") == "refused"
    assert s.reserve(C)
    assert s.decision(s.dispatch(s.debit(C), C), "paid") == "paid"
    if not unsafe:
        assert s.audit(A) == ["sent", "sent"]
        return
    try:
        s.audit(A)
    except AssertionError as error:
        assert str(error) == "paid=4, held=2"
        return
    raise AssertionError("stale absence counterexample disappeared")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run with assertions enabled")
    for mode in ("commit first", "fence first", "race"):
        for _ in range(5):
            with TemporaryDirectory() as root:
                ordering(fixture(root), mode)
        print("PASS", mode, "x5")
    for scenario in (identity_and_budget, cancel_dispatch):
        for _ in range(5):
            with TemporaryDirectory() as root:
                scenario(fixture(root))
        print("PASS", scenario.__name__, "x5")
    for _ in range(3):
        with TemporaryDirectory() as root:
            crash_scenario(root)
    print("PASS three child exits per order x3")
    for unsafe in (False, True):
        with TemporaryDirectory() as root:
            absence(fixture(root), unsafe)
    print("PASS fenced control paid 2 of 3, stale absence mutant paid 4 of 3")
