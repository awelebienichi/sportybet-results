#!/usr/bin/env python3
"""GG bankers (user, 17 Dec: "enhance the GG option so it can be a banker like Over 2.5 – very solid and smart").
Tested on 32,867 matches of 21 leagues over 5 seasons (football-data closing prices; SportyBet's own GG and 'Team or GG' prices
rebuilt from its Over/Under 2.5 + 1X2 prices – fitted on 719 / 448 SportyBet games, mean error 0.5 / 0.7-0.9 points; every team
number from earlier games only):
- plain GG never gets banker-like: its most likely band (market 63-68%, price ~1.35-1.46) came in 68%; the best rule (market 62%+,
  no big favourite, both teams scored in 80%+ and conceded in 70%+ of their last 10, or their games GG in 60%+) 68.8% – and no
  rule beat SportyBet's GG price (its cut is ~9%); your own GG legs: 57.7% won vs 66.3% the price said.
- 'Favourite or GG' (SportyBet 860 Home Team or GG / 862 Away Team or GG) wins when the favourite wins OR both teams score:
  at ~1.05 it came in 93.3%, ~1.12 86.3% (87.5% when the favourite won 60%+ of its last 10), ~1.18 82.5%. Still a little under
  SportyBet's price (its cut on 'Yes' is ~6 points) – a high win rate, not a hidden edge.
So the ticket is built from 'Favourite or GG' at 1.08-1.20 first (the favourite in form), then plain GG only when it passes the
best GG rule, shortest price (most likely) first. Every leg then goes through the builder's source checks."""
import phonebuild as P

LO, HI = 1.08, 1.20                          # 'Favourite or GG': below 1.08 adds almost nothing to a ticket, above 1.20 under 83%
GG_TOP = 1.50                                # plain GG: only the market's own most likely games

def rate(L, f):
    return sum(f(m) for m in L) / len(L) if len(L) >= 8 else None

def pick(G, LX):
    L = round(P.ST.get("L", .1), 1); out = []
    if not G: return out
    hi = max(g["ts"] for g in G)
    MX = {m: P.list_prices(m, hi) for m in ("860", "862", "29")}
    for g in G:
        h1, x, a2 = g["x"].get("1"), g["x"].get("2"), g["x"].get("3")
        H, A = LX.get(g["hid"], [])[-10:], LX.get(g["aid"], [])[-10:]
        if not (h1 and a2) or len(H) < 8 or len(A) < 8: continue
        home = h1 <= a2; mid = "860" if home else "862"; F, U = (H, A) if home else (A, H)
        fwin = rate(F, lambda m: m["gf"] > m["ga"]); usc = rate(U, lambda m: m["gf"] > 0)
        od = MX[mid].get((g["eid"], "", "74"))
        if od and LO <= od <= HI:
            ok = fwin >= .6 if L <= 0.0 else (fwin >= .6 or (fwin >= .5 and usc >= .7)) if L == 0.1 else fwin >= .4
            if ok:
                side = g["h"] if home else g["a"]
                out.append(dict(eid=g["eid"], mid=mid, spec="", oid="74", pick=f"{side} or GG", odds=od, ts=g["ts"], game=f"{g['h']} vs {g['a']}", lg=g["lg"],
                                rate=1 / (od * 1.03), s=1 / od + (fwin - .5) * .05,
                                why=f"{side} or GG at {od:.2f} (the favourite wins or both teams score: 82-93% in the test); {side} won {fwin:.0%} of its last 10, "
                                    f"{(g['a'] if home else g['h'])} scored in {usc:.0%} of theirs"))
                continue
        if L <= 0.0: continue                                                    # Strict: 'Favourite or GG' only
        y, n = MX["29"].get((g["eid"], "", "74")), MX["29"].get((g["eid"], "", "76"))
        if not (y and n) or y > GG_TOP or min(h1, a2) < 1.70: continue            # no big favourite (they keep clean sheets)
        mk = (1 / y) / (1 / y + 1 / n)
        sc = min(rate(H, lambda m: m["gf"] > 0), rate(A, lambda m: m["gf"] > 0)); cc = min(rate(H, lambda m: m["ga"] > 0), rate(A, lambda m: m["ga"] > 0))
        bt = min(rate(H, lambda m: m["gf"] > 0 and m["ga"] > 0), rate(A, lambda m: m["gf"] > 0 and m["ga"] > 0))
        if mk >= .62 and ((sc >= .8 and cc >= .7) or bt >= .6):
            out.append(dict(eid=g["eid"], mid="29", spec="", oid="74", pick="GG – Yes", odds=y, ts=g["ts"], game=f"{g['h']} vs {g['a']}", lg=g["lg"],
                            rate=mk, s=mk - .2,                                   # after every 'Favourite or GG' leg
                            why=f"GG at {y:.2f}: market {mk:.0%}, both teams scored in {sc:.0%} / conceded in {cc:.0%} of their last 10, their games GG {bt:.0%} "
                                f"(the best GG rule in the test: 69%)"))
    return sorted(out, key=lambda p: -p["s"])
