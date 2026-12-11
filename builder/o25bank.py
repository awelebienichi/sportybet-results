#!/usr/bin/env python3
"""Over 2.5 bankers – highest win rate (user, 11 Dec: "I really need this builder to pull crazy Over 2.5 goals, let winning rates be
really high").
Your own results (813 settled Over 2.5 legs): the price decides the win rate and above 1.45 they lost to their odds:
  under 1.30 won 83.6% (price said 80.6%, +3.0) · 1.30-1.44 71.7% (73.0%) · 1.45-1.59 60.3% (65.8%, -5.5) · 1.60-1.79 55.9% (61.9%)
Tested on 37,221 matches of 21 leagues over 5 seasons (closing prices, every team number from earlier games only):
  under 1.30 won 80.7% vs 76.3%; 1.30-1.45 71.7% vs 68.3%, and with chances worth 3.0+ goals a game (shots on target) 73.1%,
  with that AND both teams Over 2.5 in 70%+ of their last 10 75.1% (+6.2). At 1.45-1.60 the same filters did nothing or worse.
So: never above 1.45; under 1.30 taken as they come; 1.30-1.45 only with the shots (and, on Strict, both teams' Over runs).
Every leg then goes through the builder's source checks (Flashscore, footybets, FotMob, DFP, Vitibet, shots, price moves)."""
import phonebuild as P

TOP = 1.45
SURE = 1.30

def chances(g, LX):
    """chances worth this many goals a game in both teams' games (saved shots only); None if not saved yet"""
    try:
        import shots
        H, A = shots.team_record(g["hid"], LX, False), shots.team_record(g["aid"], LX, False)
    except Exception: return None
    if len(H) < 6 or len(A) < 6: return None
    av = lambda R: sum(r[2] + r[3] for r in R) / len(R)
    return (av(H) + av(A)) / 2

def pick(G, LX):
    L = round(P.ST.get("L", .1), 1); out = []
    for g in G:
        od = g["ou"].get(("total=2.5", "12"))
        if not od or od > TOP: continue
        H, A = LX.get(g["hid"], []), LX.get(g["aid"], [])
        if len(H) < 6 or len(A) < 6: continue
        oh = sum(m["gf"] + m["ga"] >= 3 for m in H) / len(H); oa = sum(m["gf"] + m["ga"] >= 3 for m in A) / len(A)
        x = chances(g, LX)
        if od > SURE:
            runs = min(oh, oa) >= .7
            if L <= 0.0 and not (x is not None and x >= 3.0 and runs): continue          # 75.1% vs 68.9%
            if L == 0.1 and not ((x is not None and x >= 3.0) or (x is None and runs)): continue   # 73.1% vs 68.6%
            # Relaxed: any game at 1.30-1.45 (71.7% vs 68.3%)
        imp = 1 / (od * 1.06)
        why = f"Over 2.5 at {od:.2f} – the bankers' range (under 1.30 won 84% in your results)" if od <= SURE else f"Over 2.5 at {od:.2f}"
        why += f"; teams' last 10 Over 2.5: {oh:.0%} / {oa:.0%}"
        if x is not None: why += f"; chances worth {x:.1f} goals a game (shots on target)"
        out.append(dict(eid=g["eid"], mid="18", spec="total=2.5", oid="12", pick="Over 2.5", odds=od, ts=g["ts"], game=f"{g['h']} vs {g['a']}",
                        lg=g["lg"], rate=imp, s=imp + (.02 if x and x >= 3.0 else 0), why=why))
    return sorted(out, key=lambda p: -p["s"])                                          # lowest price (highest chance) first
