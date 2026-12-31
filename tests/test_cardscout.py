import pandas as pd
import pytest

from cardscout import deals, hunt, alerts, imports, leads, liquidity, mastersets, packs, page, products, score, sync
from cardscout.common import sale_net
from cardscout.ledger import Ledger

CAT = pd.DataFrame([
    dict(name="Charizard ex - 199/165", set="151", sub="Holofoil", num="199/165", n="199", tot="165", mkt=300.0, url="u"),
    dict(name="Pikachu", set="Base", sub="Normal", num="025/100", n="25", tot="100", mkt=10.0, url="u"),
    dict(name="Pikachu", set="Base", sub="Reverse Holofoil", num="025/100", n="25", tot="100", mkt=30.0, url="u"),
    dict(name="Mew", set="X", sub="Holofoil", num="80/90", n="80", tot="90", mkt=80.0, url="u"),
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


def test_hunt_judges_listings():
    x = dict(title="Pikachu 025/100 reverse holo NM", price=12.0, shipping=1.0, best_offer=False, url="u")
    assert hunt.judge(x, CAT)["action"] == "BUY"
    assert hunt.judge(dict(x, price=29.0), CAT) is None
    assert hunt.judge(dict(x, price=20.0, best_offer=True), CAT)["action"].startswith("OFFER")
    for bad in ("PSA 9 Pikachu 025/100", "Pikachu 025/100 Japanese", "Pikachu card lot 025/100"):
        assert hunt.judge(dict(x, title=bad), CAT) is None
    assert hunt.judge(dict(x, shipping=None), CAT) is None


def chat(*msgs, cat=CAT):
    s, out = {}, []
    for m in msgs:
        out.append(page.step(s, m, cat=cat))
    return s, out


def test_page_negotiates_and_hands_over():
    lot = "Mew 80/90 NM"
    s, out = chat("hi", lot, "no, I want $75", "deal")
    assert "automated" in out[0][0] and "automated" not in out[1][0]
    assert "$48" in out[1][0] and "$56" in out[2][0]
    assert chat(lot, "can we meet at 5")[1][1][1] is None
    assert out[3][1].startswith("AGREED") and s["stage"] == "person"
    assert page.step(s, "hello?", cat=CAT) == (None, None)
    s, out = chat(lot, "$500", "$500", "$500", "$500")
    assert s["ours"] <= deals.evaluate(lot, cat=CAT)["ceiling"] and s["stage"] == "person"


def test_page_sends_doubtful_cases_to_a_person():
    for m in ("Charizard ex 199/165 NM", "Snorlax 199/165", "is this a real human?"):
        s, out = chat(m)
        assert s["stage"] == "person" and out[0][1]


def test_page_webhook_guards(tmp_path):
    assert page.signed(b"x", "sha256=" + page.hmac.new(b"k", b"x", "sha256").hexdigest(), "k")
    assert not page.signed(b"x", None, "k")
    sent, st = [], page.Store(tmp_path / "p.db")
    ev = {"sender": {"id": "1"}, "message": {"mid": "m1", "text": "hi"}}
    st.handle(ev, lambda *a: sent.append(a), CAT), st.handle(ev, lambda *a: sent.append(a), CAT)
    st.handle({"sender": {"id": "1"}, "message": {"mid": "m2", "is_echo": True}}, lambda *a: sent.append(a), CAT)
    assert len(sent) == 1


def test_hunt_needs_the_listing_itself_to_drop(monkeypatch, tmp_path):
    def rows(pid, lows, mkts):
        return [dict(pid=pid, sub="Holofoil", low=a, mkt=b, day=f"2026-12-{i + 1:02d}") for i, (a, b) in enumerate(zip(lows, mkts))]
    h = pd.DataFrame(rows(1, [40] * 10, [40] * 9 + [90]) + rows(2, [40] * 9 + [20], [42 + i / 10 for i in range(10)]))
    pd.DataFrame([dict(pid=p, name="Eevee", set="X", num="1/2", url="u") for p in (1, 2)]).to_parquet(tmp_path / "products.parquet")
    monkeypatch.setattr(hunt, "load_history", lambda: h.copy()), monkeypatch.setattr(hunt, "DATA", tmp_path)
    assert list(hunt.tcgplayer()[0].pid) == [2]


def test_eras():
    assert [packs.era(d) for d in ("1999-01-09", "2003-06-18", "2016-11-02", "2017-02-03")] == ["vintage", "mid", "mid", "modern"]


def test_pack_value(monkeypatch):
    monkeypatch.setattr(packs, "RATES", {"S": {"Hit": 10.0}})
    base = dict(set="S", pub="2024-01-01", url="u")
    P = pd.DataFrame([dict(base, pid=1, name="S Booster Pack", num=None, rarity=None), dict(base, pid=2, name="S Booster Box", num=None, rarity=None),
                      dict(base, pid=3, name="A", num="1/3", rarity="Hit"), dict(base, pid=4, name="B", num="2/3", rarity="Hit"),
                      dict(base, pid=5, name="C", num="3/3", rarity="Common"), dict(base, pid=6, name="G", num="G1", rarity="Common", set="S: Vault")])
    X = pd.DataFrame(dict(pid=[1, 2, 3, 4, 5, 6], sub="N", low=1.0, mkt=[5.0, 144.0, 99.5, 0.5, 0.25, 3.75]))
    r = packs.summary(P, X, "2025-01-01").iloc[0]
    assert (r.pack, r.how, r.cards, r.singles) == (4.0, "box", 4, 104.0)  # box share is cheaper; the vault counts with its set
    assert r.ev == pytest.approx(0.1 * 99.5 / 2) and r.top_one_in == pytest.approx(20) and r.ev_net < r.ev


def _days(prices, lows, start="2026-01-01", pid=1):
    return pd.DataFrame(dict(day=pd.date_range(start, periods=len(prices)).astype(str), pid=pid, sub="N", mkt=prices, low=lows))


def test_liquidity():
    moving, still = [10 + i / 10 for i in range(11)], [10.0] * 11
    h = pd.concat([_days(moving, [8, 9] * 5 + [8]), _days(still, still, pid=2), _days([9.0, 9.5], [8, 8], "2025-12-20", 1)])
    s = liquidity.speed(h).reset_index().set_index("pid")
    assert s.days_checked.tolist() == [11, 10]  # December 20-21 counts; the gap to January 1 does not
    assert s.speed.to_dict() == {1: "fast", 2: "slow"}


def test_slow_cards_lower_the_ceiling():
    base = dict(pid=1, name="Eevee", set="S", sub="N", num="1/9", n="1", tot="9", mkt=100.0, low=90.0, url="u", hp="50")
    at = lambda speed: deals.evaluate("Eevee 1/9 NM", cat=pd.DataFrame([dict(base, speed=speed)]))["ceiling"]
    assert at("slow") == pytest.approx(65) and at("fast") == pytest.approx(75) and at("unknown") == pytest.approx(75)


def test_days_to_sell(tmp_path):
    L = Ledger(tmp_path / "l.db")
    lot = L.buy("Eevee", 10)
    L.listed(lot, "2026-01-01")
    L.sell(lot, 20, 2, 1)
    assert L.days_to_sell()[0]["days"] > 0
    with pytest.raises(ValueError):
        L.listed(99)


def test_flips_clear_the_minimum_profit(monkeypatch):
    f = pd.DataFrame(dict(price=[20.0, 60.0, 100.0, 100.0, 300.0], usual=[20.0, 60.0, 100.0, 100.0, 110.0], age_days=500, mom4=[0, 0, 0, -0.5, 1]),
                     index=pd.MultiIndex.from_product([[1, 2, 3, 4, 5], ["N"]], names=["pid", "sub"]))
    monkeypatch.setattr(liquidity, "add", lambda d, h=None: d.assign(speed="fast"))
    r = score.flips(f)
    assert r.index.get_level_values("pid").tolist() == [3, 2]  # $20 cannot pay for its postage; the falling and the spiking card are out
    assert (r.profit >= 5 - 1e-9).all() and (r.pay_up_to <= r.price * 0.75).all()
    up = score.rise_needed(30.0, 19.0)
    assert sale_net(30 * (1 + up)) - 19 >= 5 > sale_net(30 * (1 + up) * 0.99) - 19


def test_alerts_follow_up(monkeypatch, tmp_path):
    monkeypatch.setattr(alerts, "LOG", tmp_path / "a.csv")
    found = pd.DataFrame([dict(pid=1, sub="N", name="Eevee", low=50.0, mkt=100.0)])
    assert alerts.record(found, "2026-01-01") == 1 and alerts.record(found, "2026-01-05") == 0
    h = _days([100.0] * 3 + [110.0] * 32, [50, 50, 90] + [100] * 32)
    r = alerts.update(h).iloc[0]
    assert r.gone_after == 2 and r.mkt_30d == 110 and r.profit_30d == pytest.approx(sale_net(110) - 51.5, abs=0.01)
    alerts.result(1, "worn", "crease")
    assert alerts.load().result[0] == "worn"
    with pytest.raises(ValueError):
        alerts.result(9, "worn")


def test_history_keeps_every_card_worth_selling(monkeypatch, tmp_path):
    from cardscout import common
    monkeypatch.setattr(common, "HISTORY", tmp_path), monkeypatch.setattr(sync, "HISTORY", tmp_path)
    P = pd.DataFrame(dict(pid=[1, 2], name=["Lillie", "Bidoof"], num=["1/9", "2/9"], set="S", rarity="Rare"))
    day = lambda a, b: pd.DataFrame(dict(pid=[1, 2], sub="N", low=1.0, mkt=[a, b]))
    sync.add_to_history("2026-01-01", day(50.0, 0.1), P)
    sync.add_to_history("2026-01-02", day(3.0, 0.1), P)  # once tracked, a card stays tracked after it falls
    assert common.load_history()[["pid", "day"]].values.tolist() == [[1, "2026-01-01"], [1, "2026-01-02"]]


@pytest.mark.parametrize("text,call", [
    ("Marketplace: New listing matches your search: Pokemon card collection · $200 · Kannapolis, NC", "LOOK"),
    ("$250 Vintage Pokemon binder in Concord, NC https://www.facebook.com/marketplace/item/123456/", "LOOK"),
    ("Pokémon cards bulk lot $1,234 Charlotte", "MAYBE"),
    ("New listings match your search", "MAYBE"),
    ("Pokemon binder collection $200 Conway, SC", "MAYBE"),
    ("Pokemon binder collection $200 Dallas, TX", "SKIP"),
    ("Pokemon mystery box lot $150 Concord, NC", "SKIP"),
    ("Pokemon collection $900 Concord, NC", "SKIP"),
    ("Leather couch $200 Concord, NC", "SKIP"),
    ("Pokemon collection SOLD $200 Concord, NC", "SKIP"),
])
def test_lead_calls(text, call):
    assert leads.judge(leads.read(text))[0] == call


def test_leads_repeat_only_on_a_price_cut(tmp_path):
    log = tmp_path / "l.csv"
    line = "Pokemon card collection ${} Kannapolis, NC"
    assert [x["title"] for x in leads.triage([line.format(250)], log)] == ["Pokemon card collection"]
    assert leads.triage([line.format(250)], log) == []
    assert leads.triage([line.format(200)], log)[0]["why"] == "price cut from $250"


@pytest.mark.parametrize("name,kind", [
    ("Surging Sparks Booster Box", "Booster box"), ("Surging Sparks Half Booster Box", "Half booster box"),
    ("Surging Sparks Booster Box Case", None), ("Code Card - Surging Sparks Booster Pack", None),
    ("Evolving Skies Pokemon Center Elite Trainer Box (Exclusive)", "Pokémon Center Elite Trainer Box"),
    ("151 Booster Pack", "Loose booster pack"), ("Team Up Sleeved Booster Pack", "Sleeved booster pack"),
    ("Celestial Storm 3 Pack Booster Blister [Tapu Koko]", "Three-pack blister"), ("Checklane 2-Pack Blister [Archaludon]", "Two-pack blister"),
    ("Costco Pokemon Surging Sparks 2-Pack Trainer Box and Booster Bundle", "Store bundle"), ("Team Up - Mini Booster Pack", "Mini or fun pack"),
])
def test_product_kinds(name, kind):
    got = products.kind(pd.DataFrame([dict(name=name, num=None, rarity=None)]))[0]
    assert got == kind or (kind is None and pd.isna(got))


def test_products_keep_their_own_price():
    base = dict(set="S", pub="2024-01-01", num=None, rarity=None, url="")
    P = pd.DataFrame([dict(base, pid=1, name="S Booster Pack"), dict(base, pid=2, name="S Booster Box")])
    X = pd.DataFrame(dict(pid=[1, 2], low=[4.0, 300.0], mkt=[5.0, 360.0]))
    r = products.table(P, X, pd.DataFrame(dict(set=["S"], ev_net=[1.0])), "2025-01-01").set_index("type")
    assert r.price.to_dict() == {"Booster box": 360.0, "Loose booster pack": 5.0}
    assert r.back_net.round(2).to_dict() == {"Booster box": 0.10, "Loose booster pack": 0.20}


def test_master_set_counts_every_version_and_compares_like_with_like(monkeypatch, tmp_path):
    log = tmp_path / "sets.csv"
    log.write_text("day,set\n2026-01-01,S\n2026-01-01,Old\n"), monkeypatch.setattr(packs, "LOG", log)
    base = dict(num="1", rarity="Rare")
    P = pd.DataFrame([dict(base, pid=1, name="A", set="S", pub="2020-01-01"), dict(base, pid=2, name="B", set="Old", pub="2010-01-01")])
    X = pd.DataFrame(dict(pid=[1, 1, 2], sub=["Normal", "Reverse Holofoil", "Normal"], mkt=[10.0, 30.0, 99.0]))
    then = X.assign(mkt=[5.0, 15.0, 99.0])
    r, months = mastersets.tables(P, X, {"2025-12-29": then, "2020-01-20": then}, "2026-12-29")
    assert (r.set.tolist(), r.value[0], r.versions[0], r.chg_12m[0], r.since[0]) == (["S"], 40.0, 2, 1.0, "2025-12-29")
    assert months.value.tolist() == [20.0, 40.0]
    r = mastersets.tables(P, X, {"2025-12-29": then.iloc[:1]}, "2026-12-29")[0]  # half the versions unpriced: no change given
    assert r.chg_12m[0] is None
