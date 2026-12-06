#!/usr/bin/env python3
"""3 goals in a row – No (user, 6 Dec: "pull out the best 3 goals in a row No ... for both teams and also separately").
SportyBet 60020 (any team scores 3+ goals in a row), 60021 (home team), 60022 (away team); outcome 76 = No.
Each game is rated from the ORDER of goals in both teams' last 10 (Sportradar match timeline, kept for good once a match is over)
and backed by every stats site through the nearest thing they rate – a game of few goals: the game goes through the builder's full
source check (Flashscore home/away form, footybets, FotMob, DFP, Vitibet, season records, CompactStats) as Under 3.5, and any site
expecting a goal-fest drops it; meetings with 4+ goals twice drop it too; SportyBet's own price must agree with the stats.
Prices come from SportyBet's game list (one request per 100 games), never game by game."""
import json, os, time
from concurrent.futures import ThreadPoolExecutor
import phonebuild as P

HERE = os.path.dirname(os.path.abspath(__file__)); RDIR = os.path.join(HERE, "cache", "rows"); os.makedirs(RDIR, exist_ok=True)
MKS = {"any": ("60020", "Any team 3+ goals in a row – No"), "h": ("60021", "{h} 3+ goals in a row – No"), "a": ("60022", "{a} 3+ goals in a row – No")}
BAR = {"any": .85, "h": .90, "a": .90}     # stats bar (both teams' last 10 together), lowered by Normal/Relaxed like the other markets
MIN_ODDS = 1.05                             # "home team No" is often 1.01 – adds nothing to a ticket

def seq(mid):
    """['home', 'away', ...] in scoring order for a finished match (None if Sportradar has no timeline)"""
    f = os.path.join(RDIR, f"{mid}.json")
    if os.path.exists(f):
        try: return json.load(open(f))
        except Exception: pass
    d = P.get(f"https://stats.fn.sportradar.com/sportybet/en/Europe:Berlin/gismo/match_timeline/{mid}", "https://www.sportybet.com/")
    try: data = d["doc"][0]["data"]; ev = data["events"]
    except Exception: return None                                     # no answer: asked again next time
    s = [e.get("team") for e in sorted((e for e in ev if e.get("type") == "goal" and not e.get("disabled")), key=lambda e: (e.get("time") or 0, e.get("seconds") or 0))]
    s = [x for x in s if x in ("home", "away")]
    try: json.dump(s, open(f, "w"))
    except OSError: pass
    return s

def runs(s):
    """longest run of goals in a row for (home, away)"""
    best = {"home": 0, "away": 0}; cur, who = 0, None
    for x in s:
        cur = cur + 1 if x == who else 1; who = x; best[x] = max(best[x], cur)
    return best["home"], best["away"]

def record(t, LX):
    """this team's last 10 as (its longest run, the opponent's longest run)"""
    out = []
    for m in LX.get(t, []):
        s = seq(m["id"])
        if s is None: continue
        h, a = runs(s)
        out.append((h, a) if m["home"] else (a, h))
    return out

def warm(G):
    pr = P.list_prices("60020", max((g["ts"] for g in G), default=0)) if G else {}
    G = [g for g in G if (g["eid"], "", "76") in pr]
    LX = P.fetch_teams(G)
    ids = {m["id"] for g in G for t in (g["hid"], g["aid"]) for m in LX.get(t, [])}
    with ThreadPoolExecutor(3) as ex: list(ex.map(seq, ids))
    return len(ids)

def pick(G, LX, kind):
    """kind 'row3any': any team; 'row3team': home / away team separately (the stronger side of each game)"""
    L = P.ST["L"]; shift = P.SAFE.get(round(L, 1), P.SAFE[0.1])[1]; cap = P.SAFE.get(round(L, 1), P.SAFE[0.1])[0]
    sides = ["any"] if kind == "row3any" else ["h", "a"]
    hi = max((g["ts"] for g in G), default=0)
    PR = {s: P.list_prices(MKS[s][0], hi) for s in sides} if G else {}
    G = [g for g in G if any((g["eid"], "", "76") in PR[s] for s in sides)]
    if not G: return []
    with ThreadPoolExecutor(6) as ex: list(ex.map(seq, {m["id"] for g in G for t in (g["hid"], g["aid"]) for m in LX.get(t, [])}))
    cand = []
    for g in G:
        H, A = record(g["hid"], LX), record(g["aid"], LX)
        if len(H) < 6 or len(A) < 6: continue
        f = lambda R, c: sum(1 for r in R if c(r)) / len(R)
        for s in sides:
            od = PR[s].get((g["eid"], "", "76"))
            if not od or od < MIN_ODDS or od > cap: continue
            if s == "any": rh, ra = f(H, lambda r: max(r) < 3), f(A, lambda r: max(r) < 3)
            elif s == "h": rh, ra = f(H, lambda r: r[0] < 3), f(A, lambda r: r[1] < 3)       # home doesn't score 3 in a row; away doesn't concede 3 in a row
            else: rh, ra = f(H, lambda r: r[1] < 3), f(A, lambda r: r[0] < 3)
            rate = (rh + ra) / 2; bar = BAR[s] + shift
            if rate < bar or min(rh, ra) < bar - .07: continue
            if (rate + 1 / (od * 1.06)) / 2 < .82 - L / 2: continue                   # the stats and SportyBet's price must agree
            cand.append(dict(g=g, s=s, od=od, rate=rate, rh=rh, ra=ra))
    if not cand: return []
    # meetings: two or more with 4+ goals -> out
    gs = {id(c["g"]): c["g"] for c in cand}.values()
    with ThreadPoolExecutor(6) as ex: HH = dict(zip([g["eid"] for g in gs], ex.map(lambda g: P.h2h(g["hid"], g["aid"]), gs)))
    cand = [c for c in cand if sum(1 for a, b in HH.get(c["g"]["eid"], []) if a + b >= 4) < 2]
    # every stats site through its nearest market: this game as Under 3.5 – a site expecting a goal-fest drops it
    proxies = []
    for g in {c["g"]["eid"]: c["g"] for c in cand}.values():
        proxies.append(dict(eid=g["eid"], mid="18", spec="total=3.5", oid="13", pick="Under 3.5", odds=g["ou"].get(("total=3.5", "13")) or 1.3, ts=g["ts"],
                            game=f"{g['h']} vs {g['a']}", lg=g["lg"], why="", rate=.8))
    note_src = {}
    try:
        import extra
        kept, _ = extra.confirm(proxies, len(proxies))
        ok = {p["eid"] for p in kept}; note_src = {p["eid"]: p["why"].lstrip("; ") for p in kept}
        cand = [c for c in cand if c["g"]["eid"] in ok]
    except Exception as e: print("rows: source checks skipped:", e, flush=True)
    out = []
    for c in cand:
        g, s = c["g"], c["s"]; mid, lab = MKS[s]
        if s == "any": why = f"no team scored 3 in a row in {c['rh']:.0%} of {g['h']}'s and {c['ra']:.0%} of {g['a']}'s last games"
        else:
            me, op = (g["h"], g["a"]) if s == "h" else (g["a"], g["h"])
            rm, ro = (c["rh"], c["ra"]) if s == "h" else (c["ra"], c["rh"])
            why = f"{me} didn't score 3 in a row in {rm:.0%} of its last games; {op} didn't concede 3 in a row in {ro:.0%} of theirs"
        hh = HH.get(g["eid"], [])
        if len(hh) >= 3: why += f"; meetings {sum(1 for a, b in hh if a + b >= 4)} of {len(hh)} with 4+ goals"
        if note_src.get(g["eid"]): why += "; few-goals check: " + note_src[g["eid"]]
        out.append(dict(eid=g["eid"], mid=mid, spec="", oid="76", pick=lab.format(h=g["h"], a=g["a"]), odds=c["od"], ts=g["ts"], game=f"{g['h']} vs {g['a']}",
                        lg=g["lg"], rate=c["rate"], why=why))
    return out
