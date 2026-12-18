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
18 Dec (user: "double chance needs balance of home or draw, away or draw and home or away"): Home or Away (no draw) tested on the
same 32,867 matches (claude-tests/dc12.py): it never beat its price – the market prices the draw well, and "teams that rarely draw",
goal averages or shots did not help. Where the market gives the draw under 22% (price ~1.10-1.20) it came in 83.3%; with Over 2.5
at 60%+ as well 84.6%. So Home or Away joins only in those games, and the ticket mixes the three in turn instead of one kind.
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
        form = ppg(M) - ppg(O); sh = sm - so if sm is not None and so is not None else None   # the full rule needs the shots (warm-up saves them 2 days ahead)
        # 18 Dec, for balance: a second tier – favourite at 1.10-1.40 with better form (no worse than Home or Away in the test, both about
        # -4 at the price); without saved shots (most games) the form must be clearly better – used only after every leg of the full rule
        tier2 = sh is None or not ok(p, form, sh, L)
        if tier2 and not (1.10 <= od and p >= (.75 if L <= 0.0 else .72)
                          and (form >= (.5 if L <= 0.0 else .3) if sh is None else form >= (.2 if L <= 0.0 else 0) and sh >= 0)): continue
        sh = sh or 0.0
        name = g["h"] if home else g["a"]
        out.append(dict(eid=g["eid"], mid="10", spec="", oid="9" if home else "11", pick=f"Double chance {name} or draw", odds=od, ts=g["ts"],
                        game=f"{g['h']} vs {g['a']}", lg=g["lg"], rate=p, s=p + .05 * sh + .03 * form - (1 if tier2 else 0), kind="1X" if home else "X2",
                        why=f"{name} the favourite ({p:.0%} by the prices); last 10: {ppg(M):.1f} vs {ppg(O):.1f} points a game, "
                            + (f"chances {sm:+.1f} vs {so:+.1f} a game (shots on target)" if sm is not None and so is not None else "better form")))
    # Home or Away (no draw): only where the market gives the draw under 22% (83% in the test), price 1.08-1.25; Strict also wants goals
    took = {o["eid"] for o in out}
    for g in G:
        x = [g["x"].get(k) for k in ("1", "2", "3")]
        if g["eid"] in took or not all(x): continue
        inv = sum(1 / v for v in x); pd = (1 / x[1]) / inv
        od = LP.get((g["eid"], "", "10"))
        if pd >= .22 or not od or not 1.08 <= od <= 1.25: continue
        o25, u25 = g.get("ou", {}).get(("total=2.5", "12")), g.get("ou", {}).get(("total=2.5", "13"))
        po = (1 / o25) / (1 / o25 + 1 / u25) if o25 and u25 else None
        if L <= 0.0 and not (po and po >= .6): continue
        if len(LX.get(g["hid"], [])) < 8 or len(LX.get(g["aid"], [])) < 8: continue
        out.append(dict(eid=g["eid"], mid="10", spec="", oid="10", pick=f"Double chance {g['h']} or {g['a']} (no draw)", odds=od, ts=g["ts"],
                        game=f"{g['h']} vs {g['a']}", lg=g["lg"], rate=1 - pd, s=1 - pd + (.01 if po and po >= .6 else 0), kind="12",
                        why=f"the market gives the draw only {pd:.0%}" + (f", goals expected (Over 2.5 {po:.0%})" if po else "") + " – home or away came in 83% in games like this"))
    # balance: Home-or-draw, Draw-or-away and Home-or-away in turn (each best first), not a ticket of one kind
    B = {k: sorted([o for o in out if o["kind"] == k], key=lambda o: -o["s"]) for k in ("1X", "X2", "12")}
    mixed = []
    while any(B.values()):
        for k in ("1X", "X2", "12"):
            if B[k]: mixed.append(B[k].pop(0))
    for i, o in enumerate(mixed): o["s"] = 10 - i * .001                         # keep this order through the builder's ranking
    return mixed
