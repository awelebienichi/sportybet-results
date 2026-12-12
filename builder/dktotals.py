#!/usr/bin/env python3
"""College basketball total points against DraftKings (user, 12 Dec: "for total points over and under can all these sites pull out
the sharpest one"). None of the rating sites beat the line on totals (Haslametrics 48-51.5% when it disagreed with DraftKings), but
DraftKings' own total is the sharpest number there is: on 1,665 college games this season (2 Nov - 11 Dec, ESPN) the real total
landed on its closing line on average (mean 0.0, spread 16.8 points). So each SportyBet total line gets a true chance from where it
sits against DraftKings' line (that 1,665-game spread, overtime included like SportyBet's 225 market), and value = price x chance.
12 Dec, 22 games / 727 SportyBet lines: Overs near or behind the line paid 0.85-0.94 of fair, Unders 0-10 points clear 0.97-0.98,
and lines 10-15 points clear of DraftKings' line 1.04-1.05 (all 12 at fair or better) – SportyBet's far lines are priced too short.
A total leg is dropped below 0.92 of fair and noted as backed at fair or better."""
import bisect, json, os, subprocess, time
from concurrent.futures import ThreadPoolExecutor
import ncaa

HERE = os.path.dirname(os.path.abspath(__file__)); CACHE = os.path.join(HERE, "cache", "bb"); os.makedirs(CACHE, exist_ok=True)
SPREAD = json.load(open(os.path.join(HERE, "ncaa_total_spread.json")))     # sorted (real total - DraftKings closing line), 1,665 games
LOW, GOOD = .92, 1.0
_L = {}

def _get(url):
    r = subprocess.run(["curl", "-s", "--compressed", "-m", "60", url], capture_output=True, text=True, errors="ignore").stdout
    try: return json.loads(r)
    except Exception: return None

def lines(fetch=False):
    """{(home TR name, away TR name): DraftKings total} for today's and tomorrow's Division I games (kept 30 minutes)"""
    f = os.path.join(CACHE, "dk_totals.json")
    if _L and time.time() - _L["at"] < 300: return _L["v"]
    try: saved = json.load(open(f))
    except Exception: saved = None
    if fetch and (not saved or time.time() - saved["at"] > 1800):
        E = []
        for d in (0, 1):
            day = time.strftime("%Y%m%d", time.gmtime(time.time() + d * 86400 - 5 * 3600))     # US Eastern date
            s = _get(f"https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?dates={day}&groups=50&limit=500")
            E += [e for e in (s or {}).get("events", []) if e["competitions"][0]["status"]["type"]["state"] == "pre"]
        def one(e):
            o = _get(f"https://sports.core.api.espn.com/v2/sports/basketball/leagues/mens-college-basketball/events/{e['id']}/competitions/{e['id']}/odds")
            try: t = o["items"][0]["overUnder"]
            except Exception: return None
            T = {c["homeAway"]: c["team"]["displayName"] for c in e["competitions"][0]["competitors"]}
            h, a = ncaa.find(T["home"]), ncaa.find(T["away"])
            return (f"{h}|{a}", t) if h and a and t else None
        with ThreadPoolExecutor(6) as ex: v = dict(x for x in ex.map(one, E) if x)
        if v:
            saved = dict(at=time.time(), v=v)
            tmp = f + ".tmp"; json.dump(saved, open(tmp, "w")); os.replace(tmp, f)
    v = (saved or {}).get("v") or {}
    _L.update(at=time.time(), v=v)
    return v

def chance(line, dk, over):
    """true chance this SportyBet total line comes in, from where it sits against DraftKings' total"""
    k = line - dk
    p = 1 - bisect.bisect_right(SPREAD, k) / len(SPREAD)
    return p if over else bisect.bisect_left(SPREAD, k) / len(SPREAD)

def check(g, leg):
    """(support, against) for a college total-points leg (225); anything else untouched"""
    if leg["mid"] != "225" or "NCAA" not in g.get("lg", "") or leg.get("oid") not in ("12", "13"): return [], []
    h, a = ncaa.find(g["h"]), ncaa.find(g["a"])
    dk = lines().get(f"{h}|{a}") if h and a else None
    if dk is None: return [], []
    try: ln = float(leg["spec"].split("=")[1].split("|")[0])
    except Exception: return [], []
    over = leg["oid"] == "12"; ch = chance(ln, dk, over); v = leg["odds"] * ch
    what = f"DraftKings total {dk}: {'Over' if over else 'Under'} {ln} comes in {ch:.0%}, price {leg['odds']} = {v:.2f} of fair"
    if v < LOW: return [], [what]
    return ([what] if v >= GOOD else []), []
