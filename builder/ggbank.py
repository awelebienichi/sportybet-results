#!/usr/bin/env python3
"""GG bankers – both teams to score, with every check (user, 18 Dec: "I want both teams to score banker with all strong validation").
Tested on 32,867 matches of 21 leagues over 5 seasons (football-data closing prices; SportyBet's own GG chance rebuilt from its
Over/Under 2.5 + 1X2 prices – fitted on 719 SportyBet games, mean error 0.5 points; every team number from earlier games only).
SportyBet's GG price needs about 6 points more than the fair chance (cut ~9%).
  market GG chance 64%+ alone (price ~1.43 or shorter)                        69.7% won, price needs 72.4% (548 games)
  A: + both teams scored in 80%+ and conceded in 70%+ of their last 10 and
       their games GG in 60%+                                                  76.4% vs 72.6% (161; seasons 71-93%, newest 71%)
  B: + both conceded 70%+, their games GG 60%+, both attacks' chances 1.4+    76.0% vs 72.6% (125; seasons 73-89%, newest 76%)
  A or B                                                                       74.7% vs 72.5% (194)
These games are rare (30-55 a season in those 21 leagues). Strict = A and B, Normal = A or B, Relaxed = market 62%+ with both
conceding 70%+ and their games GG 60%+. A big step up from plain GG (your own GG legs: 57.7% vs 66.3% the price said) – but
seasons vary and the newest season was about level with the price, so it is a strong pick, never a sure thing.
Every leg then goes through the builder's source checks (footybets BTTS, Flashscore form, FotMob, DFP, Vitibet, shots)."""
import phonebuild as P

TOP = 1.45                                     # GG price: only the market's own most likely games

def rate(L, f):
    return sum(f(m) for m in L) / len(L) if len(L) >= 8 else None

def attack(t, LX):
    """this team's chances a game (shots on target, saved shot data only – never slows a build); None if not saved yet"""
    try:
        import shots
        R = shots.team_record(t, LX, False)
    except Exception: return None
    return sum(r[2] for r in R) / len(R) if len(R) >= 6 else None

def pick(G, LX):
    L = round(P.ST.get("L", .1), 1); out = []
    if not G: return out
    GG = P.list_prices("29", max(g["ts"] for g in G))
    for g in G:
        y, n = GG.get((g["eid"], "", "74")), GG.get((g["eid"], "", "76"))
        if not (y and n) or y > TOP: continue
        mk = (1 / y) / (1 / y + 1 / n)
        H, A = LX.get(g["hid"], [])[-10:], LX.get(g["aid"], [])[-10:]
        if len(H) < 8 or len(A) < 8: continue
        sc = min(rate(H, lambda m: m["gf"] > 0), rate(A, lambda m: m["gf"] > 0))
        cc = min(rate(H, lambda m: m["ga"] > 0), rate(A, lambda m: m["ga"] > 0))
        bt = min(rate(H, lambda m: m["gf"] > 0 and m["ga"] > 0), rate(A, lambda m: m["gf"] > 0 and m["ga"] > 0))
        xa, xb = attack(g["hid"], LX), attack(g["aid"], LX); ax = min(xa, xb) if xa is not None and xb is not None else None
        ruleA = mk >= .64 and sc >= .8 and cc >= .7 and bt >= .6
        ruleB = mk >= .64 and cc >= .7 and bt >= .6 and ax is not None and ax >= 1.4
        if L <= 0.0: ok = ruleA and ruleB
        elif L == 0.1: ok = ruleA or ruleB
        else: ok = mk >= .62 and cc >= .7 and bt >= .6
        if not ok: continue
        why = (f"GG at {y:.2f} (market {mk:.0%}); both teams scored in {sc:.0%} and conceded in {cc:.0%} of their last 10, their games GG {bt:.0%}"
               + (f"; both attacks create chances worth {ax:.1f}+ goals a game" if ax is not None else "")
               + (" – passes both strongest GG rules (76% in the test)" if ruleA and ruleB else " – strongest GG rule (76% in the test)" if ruleA or ruleB else " – relaxed GG rule"))
        out.append(dict(eid=g["eid"], mid="29", spec="", oid="74", pick="GG – Yes", odds=y, ts=g["ts"], game=f"{g['h']} vs {g['a']}", lg=g["lg"],
                        rate=mk, s=mk + (.03 if ruleA and ruleB else 0) + (bt - .6) * .05, why=why))
    return sorted(out, key=lambda p: -p["s"])                                    # most likely first
