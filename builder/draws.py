#!/usr/bin/env python3
"""Full-time / half-time draw – all together (user, 7 Dec: "do for the draws what was done for Over 2.5").
Tested on 34,932 matches of 21 leagues over 5 seasons (football-data.co.uk, closing odds, every feature from earlier games only):
teams' own draw rates, head-to-head draws, high-draw leagues and low-scoring teams did NOT draw more often than their odds said
(teams drawing 40%+: 27.0% vs 27.4%). What did, a little – like Over 2.5, led by the price and by how many goals the market expects:
- full time: draw price 2.80-3.10 +1.3 pts; close match (win prices near equal) +0.7; market expects few goals (Over 2.5 < 45%) +0.6;
  together in a high-draw league +2.3 (34.3% vs 32.0%); draws at 4.00+ worst (17.9% vs 19.2%)
- half time (vs games at the same price): few goals expected +1.5/+2.3 (<45% / <40%); quiet 1st halves (< 0.8 a game) +2.1;
  few goals + close +1.7. Tracked half-time draws above 2.50 lost (29% vs 39%).
The edge is small (2-3 points); these rules lose less than the draw-streak ones, they are not a sure thing. Every leg then goes
through the builder's source checks (extra.confirm) like Over 2.5, shortest price first."""
import phonebuild as P

# by strictness (ST["L"] 0 / .1 / .2), from the looser-threshold test on the same 34,932 matches:
# FT  Strict close<.10 few<.45 (+1.4 pts)  Normal close<.10 few<.48 (+1.3)  Relaxed close<.15 few<.50 (+0.4)
# HT  Strict few<.45 1H<.9 (+2.2)          Normal few<.48 1H<1.0 (+1.8)       Relaxed few<.50 1H<1.0 (+1.6)
FT = {0.0: (.10, .45), 0.1: (.10, .48), 0.2: (.15, .50)}
HT = {0.0: (.45, .9), 0.1: (.48, 1.0), 0.2: (.50, 1.0)}

def few_goals(g):
    """the market's own chance of Over 2.5 (SportyBet's Over/Under 2.5 prices, margin taken out), None if not priced"""
    o, u = g["ou"].get(("total=2.5", "12")), g["ou"].get(("total=2.5", "13"))
    return (1 / o) / (1 / o + 1 / u) if o and u else None

def closeness(g):
    """how far apart the two win chances are (0 = level), from SportyBet's 1X2 with the margin taken out"""
    h, d, a = (g["x"].get(k) for k in ("1", "2", "3"))
    if not (h and d and a): return None
    inv = 1 / h + 1 / d + 1 / a
    return abs(1 / h - 1 / a) / inv, (1 / d) / inv

def h1_avg(g, LX):
    """both teams' average 1st-half goals in their last 10 (None without 6+ games each)"""
    H = [m for m in LX.get(g["hid"], []) if m["h1f"] is not None]; A = [m for m in LX.get(g["aid"], []) if m["h1f"] is not None]
    if len(H) < 6 or len(A) < 6: return None
    return (sum(m["h1f"] + m["h1a"] for m in H) / len(H) + sum(m["h1f"] + m["h1a"] for m in A) / len(A)) / 2

def pick_ft(G, LX):
    L = P.ST["L"]; out = []
    for g in G:
        D = g["x"].get("2"); c = closeness(g); o25 = few_goals(g)
        if not D or not c or o25 is None: continue
        gap, pD = c
        if not 2.80 <= D <= 3.50: continue                           # never the 4.00+ draws (17.9% vs 19.2%)
        cl, few = FT.get(round(L, 1), FT[0.1])
        if gap >= cl or o25 >= few: continue
        out.append(dict(eid=g["eid"], mid="1", spec="", oid="2", pick="Draw", odds=D, ts=g["ts"], game=f"{g['h']} vs {g['a']}", lg=g["lg"], rate=pD,
                        why=f"close match (win chances {gap:.0%} apart), market expects few goals (Over 2.5 {o25:.0%}), draw price {D}"))
    return out

def pick_ht(G, LX):
    L = P.ST["L"]
    C = []
    for g in G:
        c = closeness(g); o25 = few_goals(g)
        if not c or o25 is None or (g["x"].get("2") or 9) > 3.50: continue
        few, q = HT.get(round(L, 1), HT[0.1])
        if o25 >= few: continue
        h1 = h1_avg(g, LX)
        if h1 is None or h1 >= q: continue
        C.append((g, c[0], o25, h1))
    if not C: return []
    LP = P.list_prices("60", max(x[0]["ts"] for x in C))           # half-time 1X2 for every game in one go (never game by game)
    out = []
    for g, gap, o25, h1 in C:
        hx = [LP.get((g["eid"], "", k)) for k in ("1", "2", "3")]
        if not all(hx) or hx[1] > 2.50: continue                    # tracked HT draws above 2.50 won 29% vs 39% implied
        inv = sum(1 / v for v in hx)
        out.append(dict(eid=g["eid"], mid="60", spec="", oid="2", pick="Half-time draw", odds=hx[1], ts=g["ts"], game=f"{g['h']} vs {g['a']}", lg=g["lg"],
                        rate=(1 / hx[1]) / inv,
                        why=f"quiet 1st halves ({h1:.1f} goals a game), market expects few goals (Over 2.5 {o25:.0%}), win chances {gap:.0%} apart, HT draw price {hx[1]}"))
    return out
