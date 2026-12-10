#!/usr/bin/env python3
"""Shot-based expected goals (xG) for Over / Under legs (user, 10 Dec: "add it").
Each team's last 10 from Sportradar's match stats (shots on target, goal attempts, kept for good once a match is over).
A shot on target is worth 0.332 goals, one off target -0.016 – fitted on 13,800 matches (football-data.co.uk, before May 2023)
and tested on the 20,278 after it, every team number from earlier games only, against closing odds:
- Over 2.5 at short prices (market 60%+): won 68.6% vs 65.5% implied; with games dropped whose goals beat their shots by 0.3+ a
  game (scoring more than their chances were worth) the rest won 69.8% vs 65.0% – and made +1.0% at the odds instead of -1.3%.
  The dropped ones were at the odds (66.9 vs 66.1); goal-fest teams without the shots: 48.0% vs 51.7%.
- Under 2.5 (market 55%+): with games dropped whose shots say 0.3+ more goals than were scored, the dropped ones won 57.3% vs
  60.2% implied (-10.5% at the odds).
- Beyond the bookmaker's own price, "shots minus goals" is a real signal (z = +2.6); goals alone mislead slightly (z = -3.2).
The edge is small: it is a filter that drops the lucky ones, it never adds a leg."""
import json, os
from concurrent.futures import ThreadPoolExecutor
import phonebuild as P

HERE = os.path.dirname(os.path.abspath(__file__)); SDIR = os.path.join(HERE, "cache", "shots"); os.makedirs(SDIR, exist_ok=True)
ON, OFF = .332, -.016
OVER = {0.0: .3, 0.1: .4, 0.2: .5}         # drop an Over when goals beat the shots by this much a game (Strict / Normal / Relaxed)
UNDER = {0.0: .2, 0.1: .3, 0.2: .4}        # drop an Under when the shots say this many more goals than were scored

def match_shots(mid, fetch=True):
    """[home on target, away on target, home attempts, away attempts] of one finished match (None: Sportradar has no shots).
    fetch=False (during a build): only what the warm-up already saved – fetching a game's 20 matches took ~10 s"""
    f = os.path.join(SDIR, f"{mid}.json")
    if os.path.exists(f):
        try: return json.load(open(f))
        except Exception: pass
    if not fetch: return None
    d = P.get(f"https://stats.fn.sportradar.com/sportybet/en/Europe:Berlin/gismo/match_detailsextended/{mid}", "https://www.sportybet.com/")
    try: v = d["doc"][0]["data"]["values"]
    except Exception: return None                                   # no answer: not saved, asked again next time
    try:
        on, att = v["125"]["value"], v["goalattempts"]["value"]
        r = [int(on["home"]), int(on["away"]), int(att["home"]), int(att["away"])]
    except Exception: r = None
    try: json.dump(r, open(f, "w"))                                 # a match with no shot data stays "none" for good
    except OSError: pass
    return r

def team_record(t, LX, fetch=True):
    """this team's last games as (goals for, against, xG for, against)"""
    out = []
    for m in LX.get(t, []):
        s = match_shots(m["id"], fetch)
        if not s: continue
        on_f, on_a, at_f, at_a = (s[0], s[1], s[2], s[3]) if m["home"] else (s[1], s[0], s[3], s[2])
        out.append((m["gf"], m["ga"], ON * on_f + OFF * max(at_f - on_f, 0), ON * on_a + OFF * max(at_a - on_a, 0)))
    return out

def game_view(hid, aid, LX, fetch=True):
    """(goals a game, shot xG a game, goals minus xG) over both teams' last games, as in the test; None with under 6 each"""
    H, A = team_record(hid, LX, fetch), team_record(aid, LX, fetch)
    if len(H) < 6 or len(A) < 6: return None
    av = lambda R, i: sum(r[i] for r in R) / len(R)
    G = (av(H, 0) + av(H, 1) + av(A, 0) + av(A, 1)) / 2; X = (av(H, 2) + av(H, 3) + av(A, 2) + av(A, 3)) / 2
    return G, X, G - X

def check(p):
    """(backing notes, notes against) for a full-time Over / Under leg (match total, lines 1.5-4.5); other markets: nothing"""
    if p.get("mid") != "18" or p.get("oid") not in ("12", "13") or not str(p.get("spec", "")).startswith("total="): return [], []
    try: ln = float(p["spec"].split("=")[1])
    except ValueError: return [], []
    if not 1.5 <= ln <= 4.5: return [], []
    g = next((x for x in P._GAMES["list"] if x["eid"] == p["eid"]), None)
    if not g or not g.get("hid") or not g.get("aid"): return [], []
    LX = {t: P.lastx(t) for t in (g["hid"], g["aid"])}
    v = game_view(g["hid"], g["aid"], LX, fetch=False)
    if not v: return [], []                                         # shots not saved yet (warm-up still going): no verdict
    G, X, luck = v; L = round(P.ST.get("L", .1), 1)
    if p["oid"] == "12":
        if luck >= OVER.get(L, .4): return [], [f"shots: goals {G:.1f} a game but chances worth {X:.1f} – lucky goals"]
        return ([f"shots back it (chances worth {X:.1f} goals a game)"] if X >= ln + .3 and luck < .15 else []), []
    if -luck >= UNDER.get(L, .3): return [], [f"shots: chances worth {X:.1f} goals a game but only {G:.1f} scored – due goals"]
    return ([f"shots back it (chances worth {X:.1f} goals a game)"] if X <= ln - .4 and luck > -.15 else []), []

def warm(G):
    """fetch the shot history of every team in G (the listener runs this in the background, gently)"""
    LX = P.fetch_teams(G)
    ids = {m["id"] for g in G for t in (g["hid"], g["aid"]) for m in LX.get(t, [])}
    with ThreadPoolExecutor(3) as ex: list(ex.map(match_shots, ids))
    return len(ids)
