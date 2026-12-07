#!/usr/bin/env python3
"""Full-time 0-0 (user, 7 Dec: "full time 0-0 using all sites' stats"). SportyBet Correct Score (45), outcome 274 = 0:0.
Tested first on 34,932 matches (football-data.co.uk, 21 leagues x 5 seasons): no team stat – 0-0 history, failing to score,
clean sheets, low-scoring teams, meetings, high-0-0 leagues – found more 0-0s than games the market rated the same; only the
market's own goal expectation predicts it (Over 2.5 chance < 40%: 12.6% 0-0s; all games 7.1%). And SportyBet prices 0:0 BELOW
that fair chance on practically every game (7 Dec: 0 of 503 games paid more than fair; the best was break-even). So this
picks the games most likely to end 0-0 whose price is closest to fair, and drops any that the stats sites see as goal games
(the game checked as Under 2.5 through extra.confirm: Flashscore, footybets, FotMob, DFP, Vitibet, season, CompactStats).
It cannot beat the odds; at ~7-9 a 0:0 lands about 1 time in 8 – singles or doubles, not accumulators.
nil_table.json: [0-0s, matches] per (Over 2.5 chance in 5% steps | draw price band of 0.30 from 2.40)."""
import json, os
import phonebuild as P

HERE = os.path.dirname(os.path.abspath(__file__))
TABLE = json.load(open(os.path.join(HERE, "nil_table.json")))
# 7 Dec: on the likely 0-0 games SportyBet's 0:0 pays only ~80-87% of fair (one game in a week at fair) – so the bars follow its
# real prices: SportyBet price x fair chance at least .88 / .82 / .78 (Strict / Normal / Relaxed; 1.00 = fair)
VALUE = {0.0: .88, 0.1: .82, 0.2: .78}
FEW = {0.0: .45, 0.1: .50, 0.2: .55}       # the market's Over 2.5 chance must be under this

def fair(g):
    """(fair 0-0 chance, Over 2.5 chance, matches behind it) from the market's own Over/Under 2.5 and draw prices"""
    o, u, D = g["ou"].get(("total=2.5", "12")), g["ou"].get(("total=2.5", "13")), g["x"].get("2")
    if not (o and u and D): return None
    p25 = (1 / o) / (1 / o + 1 / u)
    w, n = TABLE.get(f"{min(int(p25 * 20), 19)}|{min(int((D - 2.4) / .3), 6) if D >= 2.4 else -1}", [0, 0])
    return (w / n, p25, n) if n >= 80 else None

def pick(G, LX):
    L = round(P.ST["L"], 1)
    C = []
    for g in G:
        f = fair(g)
        if f and f[1] < FEW.get(L, .50): C.append((g, f))
    if not C: return []
    LP = P.list_prices("45", max(c[0]["ts"] for c in C))           # every 0:0 price in a few list pages (never game by game)
    out = []
    for g, (fz, p25, n) in C:
        z = LP.get((g["eid"], "", "274"))
        if not z or z * fz < VALUE.get(L, .82): continue
        out.append(dict(eid=g["eid"], mid="45", spec="", oid="274", pick="Correct score 0:0", odds=z, ts=g["ts"], game=f"{g['h']} vs {g['a']}", lg=g["lg"],
                        rate=fz, val=z * fz,
                        why=f"market expects few goals (Over 2.5 {p25:.0%}); 0-0 in {fz:.0%} of {n} similar matches (fair price {1 / fz:.2f}, SportyBet {z})"))
    if not out: return []
    # every stats site through its nearest market: this game as Under 2.5 – any site seeing goals drops it
    proxies = [dict(p, mid="18", spec="total=2.5", oid="13", pick="Under 2.5", odds=next((g["ou"].get(("total=2.5", "13")) for g in G if g["eid"] == p["eid"]), 1.8), why="", rate=.6)
               for p in out]
    try:
        import extra
        kept, _ = extra.confirm(proxies, len(proxies))
        ok = {p["eid"]: p["why"].lstrip("; ") for p in kept}
        out = [dict(p, why=p["why"] + (f"; few-goals check: {ok[p['eid']]}" if ok[p["eid"]] else "")) for p in out if p["eid"] in ok]
    except Exception as e: print("nil: source checks skipped:", e, flush=True)
    return out
