"""Two SQLite stores, one in-memory transport model. Python 3.10+."""
from contextlib import contextmanager
from dataclasses import astuple, dataclass
from pathlib import Path
import sqlite3


@dataclass(frozen=True)
class Request:
    key: str
    tenant: str
    order: str
    epoch: int
    currency: str
    amount: int

    @property
    def account(self):
        return self.tenant, self.order

    def validate(self):
        for field in (self.key, self.tenant, self.order, self.currency):
            if type(field) is not str or not field:
                raise ValueError("invalid identifier")
        for value in (self.epoch, self.amount):
            if type(value) is not int or not 0 < value < 2**63:
                raise ValueError("invalid integer")


@contextmanager
def transaction(path):
    db = sqlite3.connect(path, timeout=15, isolation_level=None)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    finally:
        db.close()  # Rolls back any uncommitted changes.


FIELDS = "k,tenant,ord,epoch,currency,amount"
SCHEMA = """k TEXT PRIMARY KEY, tenant TEXT NOT NULL, ord TEXT NOT NULL,
    epoch INTEGER NOT NULL, currency TEXT NOT NULL, amount INTEGER NOT NULL"""


def lookup(db, table, req):
    req.validate()
    row = db.execute(f"SELECT {FIELDS},phase FROM {table} WHERE k=?", (req.key,)).fetchone()
    if row is None:
        return None
    if row[:-1] != astuple(req):
        raise ValueError("key already bound to different payload")
    return row[-1]


class Stores:
    def __init__(self, root):
        self.local = Path(root) / "ledger.db"
        self.provider = Path(root) / "provider.db"

    def initialize(self):
        with transaction(self.local) as db:
            db.execute("""CREATE TABLE orders(
                tenant TEXT, ord TEXT, epoch INTEGER, currency TEXT, paid INTEGER,
                PRIMARY KEY(tenant,ord))""")
            db.execute(f"""CREATE TABLE refunds({SCHEMA},
                phase TEXT CHECK(phase IN ('open','cancel','paid','refused')),
                FOREIGN KEY(tenant,ord) REFERENCES orders)""")
            # A row is one permanent debit, including a lost or void ticket.
            db.execute("""CREATE TABLE permits(
                id INTEGER PRIMARY KEY AUTOINCREMENT, k TEXT REFERENCES refunds,
                state TEXT CHECK(state IN ('live','sent','void')))""")
        with transaction(self.provider) as db:
            db.execute(f"""CREATE TABLE decisions({SCHEMA},
                phase TEXT CHECK(phase IN ('paid','refused')))""")

    def approve(self, req):
        req.validate()
        with transaction(self.local) as db:
            db.execute("INSERT INTO orders VALUES(?,?,?,?,3)",
                       (*req.account, req.epoch, req.currency))

    def reserve(self, req):
        with transaction(self.local) as db:
            if lookup(db, "refunds", req) is not None:
                return False
            order = db.execute("SELECT paid FROM orders WHERE tenant=? AND ord=? AND epoch=? AND currency=?",
                               (*req.account, req.epoch, req.currency)).fetchone()
            held, = db.execute("""SELECT coalesce(sum(amount),0) FROM refunds
                WHERE tenant=? AND ord=? AND phase!='refused'""", req.account).fetchone()
            if order is None or req.amount > order[0] - held:
                return False
            db.execute("INSERT INTO refunds VALUES(?,?,?,?,?,?,'open')", astuple(req))
            return True

    def debit(self, req):
        with transaction(self.local) as db:
            if lookup(db, "refunds", req) != "open":
                return None
            n, = db.execute("""SELECT count(*) FROM permits JOIN refunds USING(k)
                WHERE tenant=? AND ord=?""", req.account).fetchone()
            if n >= 3:
                return None
            return db.execute("INSERT INTO permits(k,state) VALUES(?,'live')", (req.key,)).lastrowid

    def dispatch(self, ticket, req):
        """Consumption and local handoff share a commit. Only a winner gets a packet."""
        if type(ticket) is not int:
            return None
        with transaction(self.local) as db:
            if lookup(db, "refunds", req) != "open":
                return None
            win = db.execute("""UPDATE permits SET state='sent'
                WHERE id=? AND k=? AND state='live'""", (ticket, req.key)).rowcount
            return req if win else None

    def restart(self):
        # A single supervisor runs recovery before it starts new workers.
        with transaction(self.local) as db:
            db.execute("UPDATE permits SET state='void' WHERE state='live'")

    def cancel(self, req):
        with transaction(self.local) as db:
            if lookup(db, "refunds", req) == "open":
                db.execute("UPDATE refunds SET phase='cancel' WHERE k=?", (req.key,))
                db.execute("UPDATE permits SET state='void' WHERE k=? AND state='live'", (req.key,))

    def decision(self, req, action=None):
        """Provider model. None reads. A terminal result wins forever."""
        if action not in (None, "paid", "refused"):
            raise ValueError("unknown decision")
        with transaction(self.provider) as db:
            existing = lookup(db, "decisions", req)
            if existing is not None or action is None:
                return existing
            db.execute("INSERT INTO decisions VALUES(?,?,?,?,?,?,?)", (*astuple(req), action))
            return action

    def reconcile(self, req):
        with transaction(self.local) as db:
            state = lookup(db, "refunds", req)
        if state is None:
            raise ValueError("unknown refund")
        # Never request a fence for an active refund. An absent read does nothing.
        terminal = self.decision(req, "refused" if state == "cancel" else None)
        if terminal is not None:
            with transaction(self.local) as db:
                lookup(db, "refunds", req)
                db.execute("UPDATE refunds SET phase=? WHERE k=? AND phase IN ('open','cancel')",
                           (terminal, req.key))
                db.execute("UPDATE permits SET state='void' WHERE k=? AND state='live'", (req.key,))
        return terminal

    def audit(self, req):
        """Snapshot after workers join, never used to admit work."""
        with transaction(self.local) as db:
            rows = db.execute("""SELECT k,phase,amount FROM refunds
                WHERE tenant=? AND ord=?""", req.account).fetchall()
            states = db.execute("""SELECT state FROM permits JOIN refunds USING(k)
                WHERE tenant=? AND ord=? ORDER BY id""", req.account).fetchall()
        with transaction(self.provider) as db:
            payments = dict(db.execute("""SELECT k,amount FROM decisions
                WHERE tenant=? AND ord=? AND phase='paid'""", req.account))
        held = {k: v for k, phase, v in rows if phase != "refused"}
        if not payments.items() <= held.items() or sum(held.values()) > 3:
            raise AssertionError(f"paid={sum(payments.values())}, held={sum(held.values())}")
        assert len(states) <= 3
        return [x[0] for x in states]
