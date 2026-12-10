#!/usr/bin/env python3
"""Price moves (user, 10 Dec: asked for fixed matches; offered instead: "when insiders or big bettors know something it shows as a
sudden odds drop"). Tested on 37,221 matches of 21 leagues over 5 seasons (football-data.co.uk, early vs closing market prices):
- 1X2: a home / draw / away price that dropped won exactly as often as its NEW price said (e.g. home dropped 10-15%: 43.7% vs
  42.2%, dropped 15-25%: 36.7% vs 36.9%) – following a drop after it has happened gives nothing; only the price BEFORE the drop
  paid, and every Nigerian bookmaker moves together on the same Sportradar feed (29 Oct). So no 1X2 drop alert.
- Over / Under 2.5 did keep a signal at the new price:
    moved FOR the pick (price shortened 10%+): Over 57.8% vs 55.6% (+2.3), Under 53.2% vs 51.1% (+2.1)
    moved AGAINST it (price went out 10%+):    Over 40.2% vs 41.5% (-1.3), Under 34.8% vs 37.9% (-3.1, every season negative)
So the builder remembers each game's first Over/Under price (the game list is read up to 7 days ahead) and, at build time,
drops an Over/Under leg whose price has gone out 10%+ since, and notes it when the price has come in 10%+."""
import json, os, time
import phonebuild as P

F = os.path.join(P.CACHE, "moves.json")
_M = {}
LINES = ("total=1.5", "total=2.5", "total=3.5")
BAR = .10

def _load():
    if not _M:
        try: _M.update(json.load(open(F)))
        except Exception: _M["_"] = {}
    return _M

def record(G):
    """keep the first price seen for every game's Over/Under 1.5-3.5 (games already kicked off are forgotten)"""
    M = _load(); now = time.time(); new = 0
    for g in G:
        e = M.setdefault(g["eid"], {"ts": g["ts"], "at": now, "p": {}})
        for (spec, oid), od in g["ou"].items():
            k = f"{spec}|{oid}"
            if k not in e["p"]: e["p"][k] = od; new += 1
    for eid in [k for k, v in M.items() if k != "_" and v["ts"] < now - 6 * 3600]: del M[eid]
    if new:
        tmp = F + ".tmp"
        json.dump(M, open(tmp, "w")); os.replace(tmp, F)
    return len(M) - 1

def move(eid, spec, oid, now_od):
    """how far the price has moved since first seen: -0.12 = came in 12%, +0.12 = went out 12% (None if not remembered)"""
    e = _load().get(eid)
    first = e and e["p"].get(f"{spec}|{oid}")
    return (now_od / first - 1, first, (time.time() - e["at"]) / 3600) if first and now_od else None

def check(p):
    """(backing notes, notes against) for a full-time Over / Under 1.5-3.5 leg; other markets: nothing"""
    if p.get("mid") != "18" or p.get("oid") not in ("12", "13") or p.get("spec") not in LINES: return [], []
    g = next((x for x in P._GAMES["list"] if x["eid"] == p["eid"]), None)
    now_od = (g and g["ou"].get((p["spec"], p["oid"]))) or p.get("odds")
    m = move(p["eid"], p["spec"], p["oid"], now_od)
    if not m: return [], []
    mv, first, hrs = m
    word = "Over" if p["oid"] == "12" else "Under"
    if mv >= BAR: return [], [f"price moving against it: {word} went out {first} → {now_od} in {hrs:.0f}h"]
    if mv <= -BAR: return [f"money coming in: {word} {first} → {now_od} in {hrs:.0f}h"], []
    return [], []
