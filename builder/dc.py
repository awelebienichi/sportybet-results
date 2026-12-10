#!/usr/bin/env python3
"""Double chance – all together (user, 10 Dec: "double chance seems weak on the builder ... have lost quite a lot on double chance").
Your results first: 106 full-time double chance legs from the builder won 83.0% vs 83.1% implied (-5.3% at the odds), 1st half double
chance 71.2% vs 75.9% (-12.4%); in the main tracker "draw or away" at 1.50+ won 41% vs 52%.
Then tested on 34,932 matches of 21 leagues over 5 seasons (football-data.co.uk, closing odds, every team number from earlier games):
- backing the favourite (or draw) came in +1.5 pts more than its price, the underdog (or draw) -1.5
- the side's shots (chances made minus allowed, shots on target x 0.332): better by 0.5+ +1.5, worse -1.8; "lucky form" – better
  results but worse shots – -2.2
- the rule below: favourite or draw, short price, better recent form AND better shots: Strict 90.4% vs 87.9% (+2.5), Normal 84.5% vs
  82.3% (+2.3), Relaxed 83.7% vs 81.4% (+2.3) – positive in every one of the 5 seasons (+1.1 to +4.1)
SportyBet pays about 94% of fair on favourite-or-draw (10 Dec, 349 games), so this loses less (about -3% at the odds), it is no profit.
Every leg then goes through the builder's source checks (FotMob table, DFP, Vitibet, Zulubet, Flashscore, footybets ...)."""
import phonebuild as P

def ppg(L):
    return sum(3 if m["gf"] > m["ga"] else 1 if m["gf"] == m["ga"] else 0 for m in L) / len(L)

def shots_diff(t, LX):
    """chances made minus allowed a game over the team's last games (saved shots only); None with under 6"""
    try:
        import shots
        R = shots.team_record(t, LX, False)
    except Exception: return None
    return sum(r[2] - r[3] for r in R) / len(R) if len(R) >= 6 else None

def ok(p, form, sh, L):
    if L <= 0.0: return p >= .82 and form >= .3 and sh >= .3
    if L >= 0.2: return p >= .70 and form >= -.1 and sh >= .3
    return (p >= .78 and form >= .2 and sh >= .3) or (p >= .70 and form >= 0 and sh >= .5)

def pick(G, LX):
    L = round(P.ST.get("L", .1), 1)
    if not G: return []
    LP = P.list_prices("10", max(g["ts"] for g in G))                 # every double chance price in a few list pages
    out = []
    for g in G:
        x = [g["x"].get(k) for k in ("1", "2", "3")]
        if not all(x): continue
        inv = sum(1 / v for v in x); ph, pd, pa = ((1 / v) / inv for v in x)
        home = ph >= pa                                                   # the favourite only (the underdog-or-draw: -1.5 pts)
        me, op = (g["hid"], g["aid"]) if home else (g["aid"], g["hid"])
        M, O = LX.get(me, []), LX.get(op, [])
        if len(M) < 8 or len(O) < 8: continue
        od = LP.get((g["eid"], "", "9" if home else "11"))
        if not od or od > 1.40 or od < 1.05: continue                    # above 1.40 lost to its odds (29 Nov review); 1.02-1.04 adds nothing
        p = (ph if home else pa) + pd
        sm, so = shots_diff(me, LX), shots_diff(op, LX)
        if sm is None or so is None: continue                            # the rule needs the shots (warm-up saves them 2 days ahead)
        form, sh = ppg(M) - ppg(O), sm - so
        if not ok(p, form, sh, L): continue
        name = g["h"] if home else g["a"]
        out.append(dict(eid=g["eid"], mid="10", spec="", oid="9" if home else "11", pick=f"Double chance {name} or draw", odds=od, ts=g["ts"],
                        game=f"{g['h']} vs {g['a']}", lg=g["lg"], rate=p, s=p + .05 * sh + .03 * form,
                        why=f"{name} the favourite ({p:.0%} by the prices); last 10: {ppg(M):.1f} vs {ppg(O):.1f} points a game, "
                            f"chances {sm:+.1f} vs {so:+.1f} a game (shots on target)"))
    return sorted(out, key=lambda o: -o["s"])
