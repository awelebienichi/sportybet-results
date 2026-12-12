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
VALUE = {0.0: .82, 0.1: .82, 0.2: .78}   # 12 Dec: Strict = Normal's bars + Vitibet must tip 0-1 goals (.88 left none)
FEW = {0.0: .50, 0.1: .50, 0.2: .55}       # the market's Over 2.5 chance must be under this

def fair(g):
    """(fair 0-0 chance, Over 2.5 chance, matches behind it) from the market's own Over/Under 2.5 and draw prices"""
    o, u, D = g["ou"].get(("total=2.5", "12")), g["ou"].get(("total=2.5", "13")), g["x"].get("2")
    if not (o and u and D): return None
    p25 = (1 / o) / (1 / o + 1 / u)
    w, n = TABLE.get(f"{min(int(p25 * 20), 19)}|{min(int((D - 2.4) / .3), 6) if D >= 2.4 else -1}", [0, 0])
    return (w / n, p25, n) if n >= 80 else None

# 12 Dec (user: "work more on the 0-0 ... pull in more resources"): 7 settled 0-0 legs had won 1 (what their prices said).
# Retested with shots on 32,867 matches against games the market rated the same (few goals expected): fewer chances / weak attacks
# did NOT add 0-0s, but two things took them away in all 5 seasons – teams scoring well below their chances ("due goals": 9.5% vs
# 10.8%) and teams with many half-time 0-0s (50%+: 8.7% vs 11.1%). Vitibet's past tips (9,975 finished games, 60 days), compared at
# the same draw chance: a tip of 3+ goals came in 0-0 far less (28-31% draw: 5.8% vs 13.1% for a tip of 0-1 goals).
def extra_checks(g, LX, L):
    """(drop it?, note) – the shots, half-time 0-0 and Vitibet rules above"""
    note = ""
    try:
        import shots
        H, A = shots.team_record(g["hid"], LX, False), shots.team_record(g["aid"], LX, False)
        if len(H) >= 6 and len(A) >= 6:
            av = lambda R, i, j: sum(r[i] + r[j] for r in R) / len(R)
            luck = (av(H, 0, 1) + av(A, 0, 1)) / 2 - (av(H, 2, 3) + av(A, 2, 3)) / 2
            if luck < -.3: return True, ""                                  # goals overdue: 9.5% vs 10.8%
            note += f"; chances worth {(av(H, 2, 3) + av(A, 2, 3)) / 2:.1f} goals a game"
    except Exception: pass
    hh = [m for t in (g["hid"], g["aid"]) for m in LX.get(t, []) if m.get("h1f") is not None]
    if len(hh) >= 12 and sum(m["h1f"] + m["h1a"] == 0 for m in hh) / len(hh) >= .5: return True, ""   # 8.7% vs 11.1%
    try:
        import sources, datetime as dt
        day = dt.datetime.fromtimestamp(g["ts"], sources.LAGOS).date().isoformat()
        V = sources._match_rows(dict(game=f"{g['h']} vs {g['a']}", ts=g["ts"]), sources.vb_day(day))
    except Exception: V = None
    if V:
        t = V["sh"] + V["sa"]
        if t >= 3: return True, ""
        if L <= 0.0 and t > 1: return True, ""                              # Strict: Vitibet must tip 0-0, 1-0 or 0-1
        if t <= 1: note += f"; Vitibet tip {V['sh']}-{V['sa']} (draw {V['px']}%)"
    elif L <= 0.0: return True, ""                                          # Strict: no Vitibet tip, no leg
    return False, note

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
        bad, note = extra_checks(g, LX, L)
        if bad: continue
        out.append(dict(eid=g["eid"], mid="45", spec="", oid="274", pick="Correct score 0:0", odds=z, ts=g["ts"], game=f"{g['h']} vs {g['a']}", lg=g["lg"],
                        rate=fz, val=z * fz,
                        why=f"market expects few goals (Over 2.5 {p25:.0%}); 0-0 in {fz:.0%} of {n} similar matches (fair price {1 / fz:.2f}, SportyBet {z})" + note))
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
    return sorted(out, key=lambda p: -p["rate"])                              # most likely 0-0 first
