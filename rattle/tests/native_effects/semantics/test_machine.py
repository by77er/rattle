# SPDX-License-Identifier: Apache-2.0
import unittest
from itertools import product

from machine import (
    Call, Cancel, Done, Handle, Machine, Operation, OutOfFuel, Rejected, Request,
    Resource, Resume, Suspended, bind, direct, key,
)

READ = Operation("input.read", int)
CHOOSE = Operation("branch.choose", bool, "sequential")
STOP = Operation("fail.stop", int, "optional")
LOG = Operation("log.note", type(None))
BELOW = Operation("random.below", int, pre=lambda n: n > 0, post=lambda n, r: 0 <= r < n)


def twice(_, k):
    return bind(Resume(k, False), lambda a: bind(Resume(k, True), lambda b: Done(a + b)))


def demo():
    # Same closed computation as program in Lib.antt.
    return bind(Request(CHOOSE), lambda b: bind(Request(READ), lambda n: Done(n + int(b))))


class Semantics(unittest.TestCase):
    def test_cross_call_direct(self):
        def read():
            return Request(READ)

        def parse():
            return Call(read, lambda n: Done(n + 1))

        def client():
            return Call(parse, lambda n: Done(n * 2))

        m = Machine(Handle(Call(client), {key(READ): direct(lambda _: 41)}))
        self.assertEqual(m.run(), Done(84))
        self.assertEqual(m.counts, {key(READ): 1})

    def test_recursion_is_trampolined(self):
        def recurse(n):
            return Request(READ) if not n else Call(lambda: recurse(n - 1), lambda x: Done(x + 1))

        m = Machine(Handle(recurse(2000), {key(READ): direct(lambda _: 0)}))
        self.assertEqual(m.run(5000), Done(2000))

    def test_deep_handler_and_residual_operation(self):
        # The inner handler intercepts both reads even after resuming through
        # an unrelated log operation handled in the enclosing scope.
        log = []
        body = bind(Request(READ), lambda a:
                    bind(Request(LOG, a), lambda _: bind(Request(READ), lambda b: Done(a + b))))
        inner = Handle(body, {key(READ): direct(lambda _: 3)})
        outer = Handle(inner, {key(READ): direct(lambda _: 10), key(LOG): direct(log.append)})
        self.assertEqual(Machine(outer).run(), Done(6))
        self.assertEqual(log, [3])

    def test_instances_forwarding_and_answer_transformation(self):
        a, b = key(READ, "a"), key(READ, "b")

        def forward(_, k):
            return bind(Request(READ, instance="a"), lambda n: Resume(k, n + 1))

        body = bind(Request(READ, instance="a"), lambda x:
                    bind(Request(READ, instance="b"), lambda y: Done(x + y)))
        inner = Handle(body, {a: forward}, lambda x: Done(("ok", x)))
        m = Machine(Handle(inner, {a: direct(lambda _: 10), b: direct(lambda _: 100)}))
        self.assertEqual(m.run(), Done(("ok", 111)))
        self.assertEqual(m.counts, {a: 2, b: 1})

    def test_shadow_and_restore(self):
        # scoped/clock.rt
        def expired():
            return bind(Request(READ), lambda n: Done(n > 10))

        hidden = Handle(Call(expired), {key(READ): direct(lambda _: 5)})
        body = Call(expired, lambda a:
                    bind(hidden, lambda b: Call(expired, lambda c: Done((a, b, c)))))
        m = Machine(Handle(body, {key(READ): direct(lambda _: 20)}))
        self.assertEqual(m.run(), Done((True, False, True)))
        self.assertEqual(m.counts[key(READ)], 3)

    def test_nested_suspensions(self):
        # resumable/producer.rt. The first byte selects the next read.
        gate = Operation("gate", bool, "optional")
        for stop in (True, False):
            slot = [7]

            def store(a, b):
                slot[0] = b
                return Done(a + b)

            def parse():
                return bind(Request(READ, slot[0]), lambda a:
                            bind(Request(gate, a != 0), lambda accepted:
                                 bind(Request(READ, a), lambda b: store(a if accepted else 0, b))))

            def decide(value, k):
                return Cancel(k, None) if stop else Resume(k, value)

            m = Machine(Handle(Call(parse), {key(gate): decide}), expose={key(READ)})
            ticket = m.run()
            self.assertEqual(ticket.request.arg, 7)
            m.supply(ticket, 40)
            if not stop:
                ticket = m.run()
                self.assertEqual(ticket.request.arg, 40)
                self.assertEqual(slot[0], 7)
                m.supply(ticket, 2)
            self.assertEqual(m.run(), Done(None if stop else 42))
            self.assertEqual(slot[0], 7 if stop else 2)
            self.assertEqual(m.counts[key(READ)], 1 if stop else 2)

    def test_schedules(self):
        for reply, expected in ((False, 41), (True, 42)):
            m = Machine(Handle(demo(), {
                key(CHOOSE): direct(lambda _: reply), key(READ): direct(lambda _: 41),
            }))
            self.assertEqual(m.run(), Done(expected))
            self.assertEqual(sum(m.counts.values()), 2)
        clauses = {key(CHOOSE): twice, key(READ): direct(lambda _: 41)}
        m = Machine(Handle(demo(), clauses))
        self.assertEqual(m.run(), Done(83))
        self.assertEqual(m.counts, {key(CHOOSE): 1, key(READ): 2})
        m = Machine(Handle(demo(), clauses), limits={key(READ): 1})
        with self.assertRaisesRegex(Rejected, "over budget"):
            m.run()
        m = Machine(Handle(demo(), {key(CHOOSE): lambda _, k: Cancel(k, "stopped")}))
        self.assertEqual(m.run(), Done("stopped"))
        self.assertEqual(m.counts, {key(CHOOSE): 1})

    def test_sequential_mutations(self):
        slot = [False]

        def replace(new):
            old, slot[0] = slot[0], new
            return Done(old)

        def flip(_, k):
            return bind(Resume(k, True), lambda a:
                        bind(Resume(k, False), lambda b: Done((a, b))))

        m = Machine(Handle(bind(Request(CHOOSE), replace), {key(CHOOSE): flip}))
        self.assertEqual(m.run(), Done((False, True)))
        self.assertEqual(slot, [False])

    def test_unwind(self):
        # A cancellation handler cannot fabricate a normal successful return.
        for cancel in (False, True):
            def guard(n, body):
                return Resource(body, lambda: Request(LOG, n), lambda: Request(LOG, -n))

            def decide(_, k):
                return Cancel(k, ("error", 0)) if cancel else Resume(k, 1)

            body = guard(1, Call(lambda: guard(2, Request(STOP))))
            h = Handle(body, {key(STOP): decide}, lambda n: Done(("ok", n)))
            log = []
            m = Machine(Handle(h, {key(LOG): direct(log.append)}))
            self.assertEqual(m.run(), Done(("error", 0) if cancel else ("ok", 1)))
            self.assertEqual(log, [-2, -1] if cancel else [2, 1])
            self.assertEqual(m.counts[key(LOG)], 2)

    def test_suspended_cleanup(self):
        # Outer cleanup must wait for inner cleanup to finish.
        def guard(n, body):
            return Resource(body, lambda: Done(None), lambda: Request(LOG, n))

        body = guard(1, guard(2, Request(STOP)))
        m = Machine(Handle(body, {key(STOP): lambda _, k: Cancel(k, 0)}), expose={key(LOG)})
        first = m.run()
        self.assertEqual(first.request.arg, 2)
        self.assertEqual(m.counts[key(LOG)], 1)
        self.assertIs(m.run(), first)
        m.supply(first, None)
        second = m.run()
        self.assertEqual(second.request.arg, 1)
        m.supply(second, None)
        self.assertEqual(m.run(), Done(0))

    def test_linear_violation(self):
        body = Resource(Request(CHOOSE), lambda: Done(None), lambda: Done(None))
        with self.assertRaisesRegex(Rejected, "linear capture"):
            Machine(Handle(body, {key(CHOOSE): twice})).run()
        for clause, error in (
            (lambda _, k: Done(0), "undisposed"),
            (lambda _, k: bind(Resume(k, 1), lambda _: Resume(k, 2)), "cannot resume"),
            (lambda _, k: Cancel(k, 0), "cannot cancel"),
        ):
            with self.assertRaisesRegex(Rejected, error):
                Machine(Handle(Request(READ), {key(READ): clause})).run()
        for action in (lambda k: Resume(k, 4), lambda k: Cancel(k, 0)):
            def invalid(_, k):
                return bind(Cancel(k, 0), lambda _: action(k))
            with self.assertRaisesRegex(Rejected, "cannot"):
                Machine(Handle(Request(STOP), {key(STOP): invalid})).run()

    def test_suspension(self):
        m = Machine(bind(Request(READ), lambda r: Done(r + 1)), expose={key(READ)})
        ticket = m.run()
        self.assertIsInstance(ticket, Suspended)
        self.assertIs(m.run(), ticket)
        self.assertEqual(m.counts[key(READ)], 1)
        with self.assertRaisesRegex(Rejected, "invalid response"):
            m.supply(ticket, False)  # bool is a Python subclass of int
        m.supply(ticket, 41)
        self.assertEqual(m.run(), Done(42))
        with self.assertRaisesRegex(Rejected, "stale"):
            m.supply(ticket, 42)
        with self.assertRaisesRegex(Rejected, "unhandled"):
            Machine(Request(READ)).run()

    def test_divergence(self):
        def loop():
            return Call(loop)
        m = Machine(loop())
        self.assertEqual(m.run(25), OutOfFuel())
        self.assertEqual(m.run(25), OutOfFuel())
        self.assertFalse(m.stopped())

    def test_contract(self):
        for n, reply in product(range(4), range(5)):
            m = Machine(Handle(Request(BELOW, n), {key(BELOW): direct(lambda _: reply)}))
            if reply < n:
                self.assertEqual(m.run(), Done(reply))
            else:
                with self.assertRaisesRegex(Rejected, "invalid response" if n else "precondition"):
                    m.run()


if __name__ == "__main__":
    unittest.main()
