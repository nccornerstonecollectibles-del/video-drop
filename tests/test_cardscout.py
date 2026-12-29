import pandas as pd
import pytest

from cardscout import deals, imports, sync
from cardscout.ledger import Ledger

CAT = pd.DataFrame([
    dict(name="Charizard ex - 199/165", set="151", sub="Holofoil", num="199/165", n="199", tot="165", mkt=300.0, url="u"),
    dict(name="Pikachu", set="Base", sub="Normal", num="025/100", n="25", tot="100", mkt=10.0, url="u"),
    dict(name="Pikachu", set="Base", sub="Reverse Holofoil", num="025/100", n="25", tot="100", mkt=30.0, url="u"),
])


def test_species():
    assert sync.species("Mewtwo ex") == "Mewtwo"
    assert sync.species("Dark Charizard") == "Charizard"
    assert sync.species("Potion") is None
    assert sync.species("Snubbull - SM200 (Detective Pikachu Stamp)") is None


def test_buy_limits_and_leading_zero():
    e = deals.evaluate("Charizard ex 199/165 NM", ask=300, cat=CAT)
    assert e["value"] == 300 and e["target"] == pytest.approx(210) and e["ceiling"] == pytest.approx(225)
    assert e["verdict"].startswith("NEGOTIATE")
    assert deals.evaluate("Pikachu 25/100 NM", cat=CAT)["value"] == 10


def test_variant_condition_and_quantity():
    assert deals.evaluate("2x Pikachu 025/100 reverse holo LP", cat=CAT)["value"] == pytest.approx(51)
    assert "assumed LP" in deals.evaluate("Pikachu 025/100", cat=CAT)["rows"][0]["cond"]


def test_unpriceable_lines_are_reported():
    e = deals.evaluate("PSA 10 Charizard 199/165\nbinder of holos\nSnorlax 199/165", ask=5, cat=CAT)
    assert not e["rows"] and len(e["problems"]) == 3 and e["verdict"].startswith("PASS")


def test_fees_can_kill_a_cheap_deal():
    assert deals.evaluate("Pikachu 025/100 HP", ask=2, cat=CAT)["verdict"].startswith("PASS")


def test_ledger_rules(tmp_path):
    L = Ledger(tmp_path / "l.db")
    lot = L.buy("binder", 400, qty=4)
    with pytest.raises(ValueError):
        L.buy("too much", 101)
    assert L.sell(lot, 150, 20, 5) == pytest.approx(25)
    s = L.status()
    assert s["cash"] == pytest.approx(225) and s["tied_up"] == pytest.approx(300) and s["net_profit"] == pytest.approx(25)
    with pytest.raises(ValueError):
        L.sell(lot, 1, 0, 0, qty=4)
    assert L.supply_price("toploader", "Amazon", 20, 200)[1]


def test_sold_csv(tmp_path):
    f = tmp_path / "s.csv"
    f.write_text("Title,Sold price\nPikachu,$10.00\nPikachu,\"$1,020.00\"\nPSA 10 Pikachu,$90\nPikachu lot,$5\n")
    s = imports.sold_summary(f)
    assert s.loc["raw", "count"] == 2 and s.loc["graded", "50%"] == 90


def test_weekly_grid_stays_on_mondays(monkeypatch, tmp_path):
    from cardscout import backtest
    monkeypatch.setattr(backtest, "DATA", tmp_path)
    pd.DataFrame([dict(pid=1, name="Pikachu", set="Base", num="1/2")]).to_parquet(tmp_path / "products.parquet")
    days = ["2026-12-14", "2026-12-21", "2026-12-28", "2026-12-29"]
    h = pd.DataFrame([dict(pid=1, sub="Normal", low=1.0, mkt=float(i), day=d) for i, d in enumerate(days)])
    assert list(backtest.weekly(h)[0].iloc[:, 0]) == [0, 1, 2]
    assert list(backtest.weekly(h, latest=True)[0].iloc[:, 0]) == [0, 1, 3]


def test_reply_steps_up_and_stops_at_ceiling():
    e = deals.evaluate("Charizard ex 199/165 NM", cat=CAT)
    act, offer, _ = deals.reply(e, 10_000)
    seen = [offer]
    for _ in range(5):
        act, offer, _ = deals.reply(e, 10_000, offer)
        if act == "WALK AWAY":
            break
        seen.append(offer)
    assert act == "WALK AWAY" and seen == sorted(set(seen)) and len(seen) == 3
    assert max(seen) <= e["ceiling"]
    assert deals.reply(e, seen[0], seen[0])[0] == "ACCEPT"
    assert deals.reply(e, e["ceiling"] + 1, seen[1])[0] != "ACCEPT"
