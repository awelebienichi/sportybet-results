#!/usr/bin/env python3
"""1st half Under 1.5 – all together (user, 10 Dec: "let's work with half-time Under 1.5, use the best skills").
Tested on 34,932 matches of 21 leagues over 5 seasons (football-data.co.uk; every team number from earlier games only). There are
no 1st-half prices in that data, so each game was judged against the market's own view rebuilt from its closing full-time prices
(Over 2.5 -> expected goals, 45% of them before half time); on all games that view was right (66.1% came in vs 65.8%).
What came in more often than the market said:
- market expects few goals (Over 2.5 < 45%) +1.3 pts; both teams' 1st halves Under 1.5 in 80%+ of their last 10, with few goals
  expected, +2.0; few shots (chances worth < 2.5 goals) +1.9
- against it: a big favourite playing (win price < 1.50: 57.0% vs 58.4% – they score early), lots of shots (xG 3.0+: -0.7)
By strictness: Strict +3.6 pts (77.1% vs 73.5%, 855 games), Normal +2.0 (74.9% vs 72.9%, 2,879), Relaxed +1.7 (73.6% vs 71.9%, 4,708).
Season by season the edge was +3 to +8 in two seasons and about level in the other two: small and not steady – it loses less than
picking 1st half Unders blind, it is no sure thing. SportyBet pays about 93% of fair on this market (10 Dec, 439 games).
Every game then goes through the builder's source checks (Flashscore, footybets, FotMob, DFP, Vitibet, season, CompactStats,
shots) as Under 3.5: any site expecting a goal-fest drops it."""
import phonebuild as P
import draws as D

# by strictness (P.ST["L"] 0 / .1 / .2): (Over 2.5 chance below, rule, shots xG below)
LEVELS = {0.0: (.45, "strict", 2.5), 0.1: (.45, "normal", 3.0), 0.2: (.48, "relaxed", 3.0)}
LO, HI = 1.25, 1.85                         # SportyBet's 1st half Under 1.5 price: most games 1.38-1.74

def u15_rate(L):
    """share of a team's last games with 1 goal or fewer before half time (None without 6 with a half-time score)"""
    M = [m for m in L if m.get("h1f") is not None]
    return sum(m["h1f"] + m["h1a"] <= 1 for m in M) / len(M) if len(M) >= 6 else None

def shots_xg(g, LX):
    """chances worth this many goals a game in both teams' games (saved shots only – never slows a build); None if not saved yet"""
    try:
        import shots
        H, A = shots.team_record(g["hid"], LX, False), shots.team_record(g["aid"], LX, False)
    except Exception: return None
    if len(H) < 6 or len(A) < 6: return None
    av = lambda R: sum(r[2] + r[3] for r in R) / len(R)
    return (av(H) + av(A)) / 2

def pick(G, LX):
    L = round(P.ST.get("L", .1), 1); few_bar, rule, xg_bar = LEVELS.get(L, LEVELS[0.1])
    if not G: return []
    LP = P.list_prices("68", max(g["ts"] for g in G))                 # every 1st-half total in a few list pages (never game by game)
    out = []
    for g in G:
        od = LP.get((g["eid"], "total=1.5", "13")); ov = LP.get((g["eid"], "total=1.5", "12"))
        if not od or not LO <= od <= HI: continue
        o25 = D.few_goals(g)
        if o25 is None or o25 >= few_bar: continue
        if min(g["x"].get("1") or 9, g["x"].get("3") or 9) < 1.5: continue    # a big favourite scores early: 57.0% vs 58.4%
        H, A = LX.get(g["hid"], []), LX.get(g["aid"], [])
        uh, ua = u15_rate(H), u15_rate(A); h1 = D.h1_avg(g, LX)
        if uh is None or ua is None or h1 is None: continue
        both = min(uh, ua) >= .8; quiet = h1 < (1.0 if rule == "relaxed" else .9)
        if rule == "strict" and not (both and quiet): continue
        if rule == "normal" and not (both or quiet): continue
        if rule == "relaxed" and not quiet: continue
        xg = shots_xg(g, LX)
        if xg is not None and xg >= xg_bar: continue                     # lots of chances: out (not yet saved: the source checks still run)
        imp = (1 / od) / (1 / od + 1 / ov) if ov else 1 / (od * 1.07)
        why = f"1st halves: {h1:.1f} goals a game, Under 1.5 in {uh:.0%} / {ua:.0%} of the teams' last games; market expects few goals (Over 2.5 {o25:.0%})"
        if xg is not None: why += f"; chances worth {xg:.1f} goals a game"
        out.append(dict(eid=g["eid"], mid="68", spec="total=1.5", oid="13", pick="1st half Under 1.5", odds=od, ts=g["ts"], game=f"{g['h']} vs {g['a']}",
                        lg=g["lg"], rate=imp, s=imp + (min(uh, ua) - .7) * .2, why=why))
    if not out: return []
    # every stats site through its nearest market: this game as Under 3.5 – a site (or the shots) expecting a goal-fest drops it
    proxies = [dict(p, mid="18", spec="total=3.5", oid="13", pick="Under 3.5", why="", rate=.8,
                    odds=next((g["ou"].get(("total=3.5", "13")) for g in G if g["eid"] == p["eid"]), None) or 1.3) for p in out]
    try:
        import extra
        kept, _ = extra.confirm(proxies, len(proxies))
        ok = {p["eid"]: p["why"].lstrip("; ") for p in kept}
        out = [dict(p, why=p["why"] + (f"; few-goals check: {ok[p['eid']]}" if ok[p["eid"]] else "")) for p in out if p["eid"] in ok]
    except Exception as e: print("h1u15: source checks skipped:", e, flush=True)
    return sorted(out, key=lambda p: -p["s"])
