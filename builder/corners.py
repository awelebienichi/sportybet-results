#!/usr/bin/env python3
"""Corners – all markets (user, 4 Dec: "add all corners markets with the best stats sites backing"). Total corners and each team's
corners, full time and 1st half – SportyBet 166, 177 and 900300-900303, the corner markets the tracker can settle (corner handicap,
corners 1X2, first/last corner, ranges and odd/even are left out). Every price comes from SportyBet's game list (one request per
market, not one per game); each option is rated from both teams' real corner counts in their last 10 (Sportradar match details:
full time "124" and the 1st/2nd-half split "1634", kept for good once fetched) and checked against footybets.io's corner tips –
a leg footybets tips the other way is dropped, one it backs says so."""
import json, os, re, subprocess, time
from concurrent.futures import ThreadPoolExecutor
import phonebuild as P

HERE = os.path.dirname(os.path.abspath(__file__)); CDIR = os.path.join(HERE, "cache", "corners"); os.makedirs(CDIR, exist_ok=True)
# market id -> (team: "h"/"a"/None for the match total, 1st half?, label)
MKS = {"166": (None, False, "Corners"), "177": (None, True, "1st half corners"),
       "900300": ("h", False, "{h} corners"), "900301": ("a", False, "{a} corners"),
       "900302": ("h", True, "1st half {h} corners"), "900303": ("a", True, "1st half {a} corners")}
BAR = .80              # both teams' last 10 together (Normal lowers it by .03, Relaxed by .08 – same shifts as the other markets)
_PR = {"at": 0, "hi": 0, "eids": frozenset(), "p": {}}

def prices(G):
    """{eid: [(mid, spec, oid, 'Over'/'Under', line, odds)]} for the games in G, from the game list (kept 15 minutes)"""
    eids = frozenset(g["eid"] for g in G); hi = max((g["ts"] for g in G), default=0)
    if time.time() - _PR["at"] < 15 * 60 and _PR["hi"] >= hi and eids <= _PR["eids"]: return _PR["p"]
    tl = max(24, int((hi - time.time()) / 3600) + 2)
    def page(arg):
        mk, p = arg
        for k in range(4):
            r = P.curl(["-H", "Accept: application/json", "-H", "Referer: https://www.sportybet.com/ng/",
                        f"https://www.sportybet.com/api/ng/factsCenter/pcUpcomingEvents?sportId=sr%3Asport%3A1&marketId={mk}&pageSize=100&pageNum={p}&timeline={tl}"], 60)
            d = (r or {}).get("data")
            if d: return d
            time.sleep(2 + 3 * k)
    out = {}
    def add(d):
        for t in (d or {}).get("tournaments") or []:
            for e in t["events"]:
                if e["eventId"] not in eids: continue
                for m in e.get("markets", []):
                    if m["id"] not in MKS or m.get("status") not in (0, None): continue
                    for o in m.get("outcomes", []):
                        side = (o.get("desc") or "").split(" ")[0]
                        if not o.get("isActive") or side not in ("Over", "Under") or not (m.get("specifier") or "").startswith("total="): continue
                        out.setdefault(e["eventId"], []).append((m["id"], m["specifier"], o["id"], side, float(m["specifier"][6:]), float(o["odds"])))
    first = {}
    with ThreadPoolExecutor(3) as ex:
        for mk, d in zip(MKS, ex.map(page, [(mk, 1) for mk in MKS])): first[mk] = d; add(d)
    more = [(mk, p) for mk, d in first.items() if d for p in range(2, -(-(d.get("totalNum") or 0) // 100) + 1)]
    with ThreadPoolExecutor(3) as ex:
        for d in ex.map(page, more): add(d)
    if out: _PR.update(at=time.time(), hi=hi, eids=eids, p=out)
    return out

def match_corners(mid):
    """[home FT, away FT, home 1H, away 1H] corners of one finished match (None for the halves when Sportradar has no split)"""
    f = os.path.join(CDIR, f"{mid}.json")
    if os.path.exists(f):
        try: return json.load(open(f))
        except Exception: pass
    d = P.get(f"https://stats.fn.sportradar.com/sportybet/en/Europe:Berlin/gismo/match_detailsextended/{mid}", "https://www.sportybet.com/")
    try: v = d["doc"][0]["data"]["values"]
    except Exception: return None                                   # no answer: not saved, asked again next time
    r = None
    try:
        c = v["124"]["value"]; r = [int(c["home"]), int(c["away"]), None, None]
        s = (v.get("1634") or {}).get("value") or {}
        if "/" in str(s.get("home", "")) and "/" in str(s.get("away", "")): r[2], r[3] = int(s["home"].split("/")[0]), int(s["away"].split("/")[0])
    except Exception: r = None
    try: json.dump(r, open(f, "w"))                                 # a match with no corner data stays "none" for good
    except OSError: pass
    return r

def team_record(t, LX):
    """this team's last 10 as (corners for, against, 1H for, 1H against), newest first"""
    out = []
    for m in LX.get(t, []):
        c = match_corners(m["id"])
        if not c: continue
        f, a, hf, ha = (c[0], c[1], c[2], c[3]) if m["home"] else (c[1], c[0], c[3], c[2])
        out.append((f, a, hf, ha))
    return out

def warm(G):
    """fetch the corner history of every team playing a game that has corner prices (the listener runs this in the background)"""
    pr = prices(G); T = {t for g in G if g["eid"] in pr for t in (g["hid"], g["aid"])}
    LX = P.fetch_teams([g for g in G if g["eid"] in pr])
    ids = {m["id"] for t in T for m in LX.get(t, [])}
    with ThreadPoolExecutor(3) as ex: list(ex.map(match_corners, ids))
    return len(ids)

# ---------- footybets.io corner tips ----------
_FBC = {"at": 0, "tips": []}
def fb_corner_tips():
    if time.time() - _FBC["at"] < 3 * 3600 and _FBC["tips"]: return _FBC["tips"]
    import extra
    out = []
    for slot in ("today", "tomorrow", "weekend"):
        html = subprocess.run(["curl", "-s", "-L", "--compressed", "-m", "60", "-A", P.UA, f"https://footybets.io/predictions/{slot}/corners/"], capture_output=True, text=True, errors="ignore").stdout
        t = re.sub(r"<script.*?</script>|<style.*?</style>", "", html, flags=re.S); t = re.sub(r"<[^>]+>", "|", t)
        t = re.sub(r"\s+", " ", t); t = re.sub(r"(\| ?)+", "|", t).replace("&amp;", "&")
        for m in re.finditer(r"\|(?:Mo|Di|Mi|Do|Fr|Sa|So)\., (\d+) (\w{3})\., (\d\d):(\d\d)\|([^|]+)\|([^|]+)\|Confidence\|(\d+)%\|([^|]+?) Corners\|", t):
            day, mon, hh, mm, h, a, conf, lab = m.groups()
            x = re.fullmatch(r"(?:(.+) )?(O|U|Over|Under) (\d+\.5)", lab.strip())
            if mon not in extra._MON or not x: continue
            yr = time.gmtime().tm_year + (1 if extra._MON[mon] < time.gmtime().tm_mon - 6 else 0)
            ts = time.mktime(time.strptime(f"{yr}-{extra._MON[mon]}-{day} {hh}:{mm}", "%Y-%m-%d %H:%M"))
            out.append(dict(h=h, a=a, t=ts, team=x.group(1), over=x.group(2)[0] == "O", line=float(x.group(3)), conf=int(conf)))
    if out: _FBC.update(at=time.time(), tips=out)
    return out

def fb_verdict(g, team, over, line, tips):
    """(footybets confidence backing this leg or None, footybets against it?) – full-time markets only"""
    import extra, scores
    sup, bad = None, False
    for x in tips:
        if abs(x["t"] - extra._cet_naive(g["ts"])) > 90 * 60 or min(scores.sim(g["h"], x["h"]), scores.sim(g["a"], x["a"])) < .6: continue
        side = None if not x["team"] else "h" if scores.sim(x["team"], g["h"]) >= scores.sim(x["team"], g["a"]) else "a"
        if side != team: continue
        if x["over"] == over and (line <= x["line"] if over else line >= x["line"]): sup = max(sup or 0, x["conf"])
        if x["over"] != over and x["conf"] >= 70 and abs(line - x["line"]) <= 2: bad = True    # tipped the other way near this line
    return sup, bad

def pick(G, LX):
    L = P.ST["L"]; shift = P.SAFE.get(round(L, 1), P.SAFE[0.1])[1]; cap = P.SAFE.get(round(L, 1), P.SAFE[0.1])[0]
    bar = BAR + shift
    pr = prices(G)
    G = [g for g in G if g["eid"] in pr]
    if not G: return []
    with ThreadPoolExecutor(6) as ex: list(ex.map(match_corners, {m["id"] for g in G for t in (g["hid"], g["aid"]) for m in LX.get(t, [])}))
    try: tips = fb_corner_tips()
    except Exception: tips = []
    out = []
    for g in G:
        H, A = team_record(g["hid"], LX), team_record(g["aid"], LX)
        if len(H) < 6 or len(A) < 6: continue
        H1, A1 = [r for r in H if r[2] is not None], [r for r in A if r[2] is not None]
        for mid, spec, oid, side, line, od in pr[g["eid"]]:
            team, half, lab = MKS[mid]; over = side == "Over"
            if od < 1.10 or od > cap: continue
            h_, a_ = (H1, A1) if half else (H, A)
            if len(h_) < 6 or len(a_) < 6: continue
            i = 2 if half else 0
            hit = (lambda n: n > line) if over else (lambda n: n < line)
            share = lambda R, val: sum(1 for r in R if hit(val(r))) / len(R)
            if team is None:      # match total: both teams' games
                rh, ra = share(h_, lambda r: r[i] + r[i + 1]), share(a_, lambda r: r[i] + r[i + 1])
            elif team == "h":     # home corners: what home wins and what away concedes
                rh, ra = share(h_, lambda r: r[i]), share(a_, lambda r: r[i + 1])
            else:
                rh, ra = share(h_, lambda r: r[i + 1]), share(a_, lambda r: r[i])
            rate = (rh + ra) / 2
            if rate < bar or min(rh, ra) < bar - .07: continue
            if (rate + 1 / (od * 1.06)) / 2 < .62: continue                         # no coin-flip prices (same rule as the rebuild)
            sup, bad = fb_verdict(g, team, over, line, tips) if not half else (None, False)
            if bad: continue
            avg = lambda R, val: sum(val(r) for r in R) / len(R)
            fa = (lambda r: r[i] + r[i + 1]) if team is None else (lambda r: r[i]) if team == "h" else (lambda r: r[i + 1])
            fb_ = (lambda r: r[i] + r[i + 1]) if team is None else (lambda r: r[i + 1]) if team == "h" else (lambda r: r[i])
            why = (f"{g['h']} {rh:.0%} and {g['a']} {ra:.0%} of their last games {'over' if over else 'under'} {line:g}"
                   f" (averages {avg(h_, fa):.1f} / {avg(a_, fb_):.1f})")
            if sup: why += f"; footybets {sup}%"
            out.append(dict(eid=g["eid"], mid=mid, spec=spec, oid=oid, pick=f"{lab.format(h=g['h'], a=g['a'])} {side} {line:g}", odds=od, ts=g["ts"],
                            game=f"{g['h']} vs {g['a']}", lg=g["lg"], rate=min(.99, rate + (.03 if sup else 0)), why=why, src=1 + bool(sup)))
    return out
