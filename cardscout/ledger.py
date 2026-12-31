"""Cash, inventory cost and true net profit, in one SQLite file."""
import datetime as dt
import sqlite3

from .common import CFG, ROOT

SCHEMA = """
create table if not exists lots(id integer primary key, day text, item text, qty int, cost real, left_qty int, source text);
create table if not exists sales(id integer primary key, day text, lot int, qty int, gross real, fees real, ship real, basis real, channel text);
create table if not exists expenses(id integer primary key, day text, what text, amount real);
create table if not exists supplies(id integer primary key, day text, item text, store text, pack_price real, units int);
"""


class Ledger:
    def __init__(self, path=ROOT / "ledger.db"):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        if "listed" not in {r["name"] for r in self.db.execute("pragma table_info(lots)")}:
            self.db.execute("alter table lots add column listed text")

    def _run(self, sql, args):
        with self.db:
            return self.db.execute(sql, args).lastrowid

    def _sum(self, expr, table):
        return self.db.execute(f"select coalesce(sum({expr}),0) from {table}").fetchone()[0]

    @staticmethod
    def _positive(**kw):
        for k, v in kw.items():
            if v <= 0:
                raise ValueError(f"{k} must be above zero")

    def buy(self, item, cost, qty=1, source=""):
        self._positive(cost=cost, qty=qty)
        if cost > self.cash():
            raise ValueError(f"Costs ${cost:.2f} but only ${self.cash():.2f} cash is left (rule 1: no adding money).")
        return self._run("insert into lots(day,item,qty,cost,left_qty,source) values(?,?,?,?,?,?)",
                         (str(dt.date.today()), item, qty, cost, qty, source))

    def sell(self, lot, gross, fees, ship, qty=1, channel=""):
        self._positive(gross=gross, qty=qty)
        r = self.db.execute("select * from lots where id=?", (lot,)).fetchone()
        if r is None or r["left_qty"] < qty:
            raise ValueError(f"Lot {lot} does not have {qty} left.")
        basis = r["cost"] / r["qty"] * qty
        with self.db:
            self.db.execute("update lots set left_qty=left_qty-? where id=?", (qty, lot))
            self.db.execute("insert into sales(day,lot,qty,gross,fees,ship,basis,channel) values(?,?,?,?,?,?,?,?)",
                            (str(dt.date.today()), lot, qty, gross, fees, ship, basis, channel))
        return gross - fees - ship - basis

    def listed(self, lot, day=None):
        day = str(dt.date.fromisoformat(day) if day else dt.date.today())
        with self.db:
            if not self.db.execute("update lots set listed=? where id=?", (day, lot)).rowcount:
                raise ValueError(f"There is no lot {lot}.")

    def days_to_sell(self):
        """Real posted-to-sold days for your own cards."""
        return [dict(r) for r in self.db.execute("select l.item, julianday(s.day)-julianday(l.listed) days from sales s "
                                                 "join lots l on l.id=s.lot where l.listed is not null order by s.id")]

    def expense(self, what, amount):
        self._positive(amount=amount)
        return self._run("insert into expenses(day,what,amount) values(?,?,?)", (str(dt.date.today()), what, amount))

    def cash(self):
        return (CFG["bankroll"]["start"] - self._sum("cost", "lots") + self._sum("gross-fees-ship", "sales")
                - self._sum("amount", "expenses"))

    def status(self):
        profit = self._sum("gross-fees-ship-basis", "sales") - self._sum("amount", "expenses")
        return dict(cash=self.cash(), tied_up=self._sum("cost*1.0/qty*left_qty", "lots"),
                    revenue=self._sum("gross", "sales"), net_profit=profit,
                    to_goal=CFG["bankroll"]["goal"] - profit,
                    max_next_buy=max(0, self.cash() * (1 - CFG["bankroll"]["reserve_pct"])))

    def inventory(self):
        return [dict(r) for r in self.db.execute("select * from lots where left_qty>0 order by day,id")]

    def supply_price(self, item, store, pack_price, units):
        """Log a shelf price you saw. Returns (unit price, is it a deal?)."""
        self._positive(pack_price=pack_price, units=units)
        s = CFG["supplies"]
        if item not in s["baseline"]:
            raise ValueError(f"Unknown supply {item!r}. Add it to [supplies] in config.toml.")
        self._run("insert into supplies(day,item,store,pack_price,units) values(?,?,?,?,?)",
                  (str(dt.date.today()), item, store, pack_price, units))
        unit = pack_price / units
        return unit, unit <= s["baseline"][item] * (1 - s["alert_pct"])
