#!/usr/bin/env python3
"""Daily rollover: one safe ticket of about the target odds each day (few legs, strongest stats), settled from the live
scores; a win rolls the whole return into the next day's stake, a loss starts again from the starting stake.
State lives in rollover.json (committed with the other builder files, shown on build.html)."""
import json, math, os, sys, time, subprocess, collections, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__)); SITE = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import phonebuild
import users
LAGOS = dt.timezone(dt.timedelta(hours=1))
CUR = {"uid": users.OWNER}                 # whose rollover is being worked on (handle/tick set it)
# 18 Dec (user: "asides mine and Constance's rollover add other markets to the rollover feature but don't touch mine and Constance's
# account, leave it the way it is"): everyone else can also pick GG bankers, double chance, Over 1.5 or a mix of markets
KEEP = {users.OWNER, "constancebieni-7tv2"}
OLD_LEVELS = ("o25", "h1u15"); NEW_LEVELS = ("gg", "dc", "o15", "mix")
LEVEL_NAME = {"o25": "Over 2.5 only", "h1u15": "1st half Under 1.5 (3 legs)", "gg": "GG bankers", "dc": "double chance (home or draw, away or draw, home or away)",
              "o15": "Over 1.5 bankers", "mix": "mixed markets (best leg of each)", "h1": "1st-half markets", "strong": "strong checks", "strictest": "strictest checks"}
def levels_for(uid): return OLD_LEVELS if uid in KEEP else OLD_LEVELS + NEW_LEVELS
def today(): return dt.datetime.now(LAGOS).date().isoformat()
def load():
    try: return json.load(open(users.paths(CUR["uid"])["roll"]))
    except Exception: return {"active": False, "history": []}
def save(s): json.dump(s, open(users.paths(CUR["uid"])["roll"], "w"), indent=0)
def naira(x): return f"₦{x:,.0f}"

def handle(req, notify, uid=None):
    """requests from build.html: rollover_start {stake, odds, hour}, rollover_stop, rollover_now"""
    CUR["uid"] = uid or users.OWNER; CUR["rid"] = req.get("rid")
    s = load(); t = req.get("type")
    if t == "rollover_start":
        keep = s.get("current")
        stake = max(100.0, float(req.get("stake") or 1000)); odds = min(20.0, max(1.5, float(req.get("odds") or 6)))
        hour = int(req.get("hour") if req.get("hour") is not None else 6) % 24
        s.update(active=True, start_stake=stake, stake=stake, odds=odds, hour=hour, day=1, current=None, started=today(), short="skip" if req.get("short") == "skip" else "lower",
                 min_odds=min(odds, max(1.3, float(req.get("min_odds") or 1.8))), level=req.get("level") if req.get("level") in levels_for(CUR["uid"]) else "o25")   # user, 3 Dec: the rollover is Over 2.5 only (all Over 2.5 pickers together)
        if req.get("keep_today") and (keep or {}).get("date") == today():          # settings change only: today's ticket stays, new settings from tomorrow
            s["current"] = keep; save(s)
            notify("Daily rollover updated", f"Stake {naira(stake)}, about {odds:g} odds a day, ticket every day at {hour:02d}:00.\nToday's ticket {keep.get('code')} stays; the new settings start with tomorrow's ticket."); return
        save(s); notify("Daily rollover started", f"Stake {naira(stake)}, about {odds:g} odds a day, ticket every day at {hour:02d}:00.\nToday's ticket is being built now.")
        build_today(s, notify, force=True)
    elif t == "rollover_settings":                                               # change settings only – stake, day and today's ticket untouched (29 Nov)
        if not s.get("active"): notify("No rollover running", "Start one on the builder page first.", "default", "warning"); return
        ch = []
        if req.get("hour") is not None: s["hour"] = int(req["hour"]) % 24; ch.append(f"ticket at {s['hour']:02d}:00")
        if req.get("odds"): s["odds"] = min(20.0, max(1.3, float(req["odds"]))); ch.append(f"about {s['odds']:g} odds")
        if req.get("level") in ("strictest", "strong", "h1") + levels_for(CUR["uid"]): s["level"] = req["level"]; ch.append(LEVEL_NAME[s["level"]])
        save(s); notify("Rollover settings changed", ", ".join(ch) + f". Stake {naira(s.get('stake', 0))}, day {s.get('day', 1)} – unchanged.")
    elif t == "rollover_stop":
        s["active"] = False; save(s); notify("Daily rollover stopped", f"Stopped on day {s.get('day', 1)} with stake {naira(s.get('stake', 0))}.")
    elif t == "rollover_now":
        if not s.get("active"): notify("No rollover running", "Start one on the builder page first.", "default", "warning"); return
        build_today(s, notify, force=True)

def team_rates(leg, g, LX):
    """each team's own rate for this pick from its last 10 (the rollover needs BOTH teams strong, not just the average)"""
    H, A = LX.get(g["hid"], []), LX.get(g["aid"], [])
    if len(H) < 7 or len(A) < 7: return None
    f = lambda L, c: sum(1 for m in L if c(m)) / len(L)
    H1, A1 = [m for m in H if m["h1f"] is not None], [m for m in A if m["h1f"] is not None]
    f1 = lambda L, c: f(L, c) if len(L) >= 7 else None
    mid, oid, spec = leg["mid"], leg["oid"], leg["spec"]
    if mid in ("14", "16") and spec.startswith("hcp="):    # handicaps: the backed side's goal margin must clear the line (home margin from each team's games)
        if mid == "16": v = float(spec.split("=")[1]); need_h = -v if oid == "1714" else None; need_a = v if oid == "1715" else None
        else:
            x, y = [int(t) for t in spec.split("=")[1].split(":")]; need_h = y - x if oid == "1711" else None; need_a = x - y if oid == "1713" else None
        if need_h is not None: return f(H, lambda m: m["gf"] - m["ga"] > need_h), f(A, lambda m: m["ga"] - m["gf"] > need_h)
        if need_a is not None: return f(H, lambda m: m["ga"] - m["gf"] > need_a), f(A, lambda m: m["gf"] - m["ga"] > need_a)
        return None
    if mid == "18" and spec == "total=1.5" or (mid == "450001" and oid == "25"): c = lambda m: m["gf"] + m["ga"] >= 2; return f(H, c), f(A, c)
    if mid == "18" and spec == "total=2.5" and oid == "12": c = lambda m: m["gf"] + m["ga"] >= 3; return f(H, c), f(A, c)
    if mid == "29": c = lambda m: m["gf"] > 0 and m["ga"] > 0; return f(H, c), f(A, c)
    if mid == "860": return f(H, lambda m: m["gf"] > m["ga"] or (m["gf"] > 0 and m["ga"] > 0)), f(A, lambda m: m["gf"] < m["ga"] or (m["gf"] > 0 and m["ga"] > 0))
    if mid == "68" and spec == "total=0.5" and oid == "12": c = lambda m: m["h1f"] + m["h1a"] > 0; return f1(H1, c), f1(A1, c)   # 1st half Over 0.5 only (29 Nov fix: this line used to catch 1st half Under 2.5 too and demanded early GOALS for it)
    if mid == "90": c = lambda m: m["h2f"] + m["h2a"] > 0; return f1(H1, c), f1(A1, c)
    if mid == "18" and oid == "13" and spec in ("total=3.5", "total=4.5", "total=5.5"):
        n = int(float(spec.split("=")[1])); c = lambda m: m["gf"] + m["ga"] <= n; return f(H, c), f(A, c)
    if mid == "19" and oid == "13" and spec == "total=2.5": return f(H, lambda m: m["gf"] <= 2), f(A, lambda m: m["ga"] <= 2)
    if mid == "20" and oid == "13" and spec == "total=2.5": return f(A, lambda m: m["gf"] <= 2), f(H, lambda m: m["ga"] <= 2)
    if mid == "68" and oid == "13" and spec == "total=2.5": c = lambda m: m["h1f"] + m["h1a"] <= 2; return f1(H1, c), f1(A1, c)
    if mid == "75": c = (lambda m: m["h1f"] > 0 and m["h1a"] > 0) if oid == "74" else (lambda m: not (m["h1f"] > 0 and m["h1a"] > 0)); return f1(H1, c), f1(A1, c)
    if mid in ("450004", "450005", "450006", "810002"):
        n = int(oid); top = 5 if mid == "450004" else 3
        ok = (lambda t: t != n) if n < top else (lambda t: t < n)
        if mid == "450004": c = lambda m: ok(m["gf"] + m["ga"]); return f(H, c), f(A, c)
        if mid == "450005": return f(H, lambda m: ok(m["gf"])), f(A, lambda m: ok(m["ga"]))
        if mid == "450006": return f(A, lambda m: ok(m["gf"])), f(H, lambda m: ok(m["ga"]))
        c = lambda m: ok(m["h1f"] + m["h1a"]); return f1(H1, c), f1(A1, c)
    if mid in ("69", "70", "91", "92"):          # a team to score in a half: that team scores, and the rival concedes, in that half
        k = "h1" if mid in ("69", "70") else "h2"
        home_side = mid in ("69", "91")
        T, O = (H1, A1) if home_side else (A1, H1)
        return f1(T, lambda m: m[k + "f"] > 0), f1(O, lambda m: m[k + "a"] > 0)
    if mid == "63": return (f1(H1, lambda m: m["h1f"] >= m["h1a"]), f1(A1, lambda m: m["h1f"] <= m["h1a"])) if oid == "9" else (f1(H1, lambda m: m["h1f"] <= m["h1a"]), f1(A1, lambda m: m["h1f"] >= m["h1a"]))
    if mid in ("1", "60200"):
        return (f(H, lambda m: m["gf"] > m["ga"]), f(A, lambda m: m["gf"] < m["ga"])) if oid == "1" else (f(A, lambda m: m["gf"] > m["ga"]), f(H, lambda m: m["gf"] < m["ga"]))
    if mid == "10" and oid == "11": return f(H, lambda m: m["gf"] <= m["ga"]), f(A, lambda m: m["gf"] >= m["ga"])
    return None

def h2h_halves(h, a):
    """meetings with half-time and full-time scores, from today's home side: (h1 home, h1 away, ft home, ft away)"""
    d = phonebuild.get(f"https://stats.fn.sportradar.com/sportybet/en/Europe:Berlin/gismo/stats_team_versusrecent/{h}/{a}", "https://www.sportybet.com/")
    out = []
    try:
        for m in d["doc"][0]["data"]["matches"][:10]:
            p = (m.get("periods") or {}).get("p1"); r = m.get("result") or {}
            if not p or r.get("home") is None: continue
            hh = m["teams"]["home"]["uid"] == int(h)
            out.append((p["home"], p["away"], r["home"], r["away"]) if hh else (p["away"], p["home"], r["away"], r["home"]))
    except Exception: pass
    return out

def h2h_half_rate(leg, HH):
    if len(HH) < 3: return None
    mid, oid = leg["mid"], leg["oid"]
    if mid == "68" and leg["oid"] == "13": c = lambda a, b, x, y: a + b <= 2
    elif mid == "75": c = (lambda a, b, x, y: a > 0 and b > 0) if oid == "74" else (lambda a, b, x, y: not (a > 0 and b > 0))
    elif mid == "810002":
        n = int(oid); c = (lambda a, b, x, y: a + b != n) if n < 3 else (lambda a, b, x, y: a + b < 3)
    else: c = None
    if c: return sum(1 for z in HH if c(*z)) / len(HH)
    c = {"68": lambda a, b, x, y: a + b > 0, "90": lambda a, b, x, y: (x - a) + (y - b) > 0,
         "69": lambda a, b, x, y: a > 0, "70": lambda a, b, x, y: b > 0, "91": lambda a, b, x, y: x - a > 0, "92": lambda a, b, x, y: y - b > 0,
         "63": (lambda a, b, x, y: a >= b) if oid == "9" else (lambda a, b, x, y: b >= a)}.get(mid)
    return sum(1 for z in HH if c(*z)) / len(HH) if c else None

def h2h_rate(leg, hh):
    if len(hh) < 3: return None
    mid, oid, spec = leg["mid"], leg["oid"], leg["spec"]
    c = {("18", "total=1.5"): lambda a, b: a + b >= 2, ("18", "total=2.5"): lambda a, b: a + b >= 3}.get((mid, spec))
    if mid == "450001": c = lambda a, b: a + b >= 2
    if mid == "29": c = lambda a, b: a > 0 and b > 0
    if mid == "860": c = lambda a, b: a > b or (a > 0 and b > 0)
    if mid in ("1", "60200"): c = (lambda a, b: a > b) if oid == "1" else (lambda a, b: b > a)
    if mid == "10" and oid == "11": c = lambda a, b: b >= a
    if mid == "18" and oid == "13" and spec in ("total=3.5", "total=4.5", "total=5.5"):
        n = int(float(spec.split("=")[1])); c = lambda a, b: a + b <= n
    if mid == "19" and oid == "13": c = lambda a, b: a <= 2
    if mid == "20" and oid == "13": c = lambda a, b: b <= 2
    if mid in ("450004", "450005", "450006"):
        n = int(oid); top = 5 if mid == "450004" else 3; ok = (lambda t: t != n) if n < top else (lambda t: t < n)
        c = {"450004": lambda a, b: ok(a + b), "450005": lambda a, b: ok(a), "450006": lambda a, b: ok(b)}[mid]
    return sum(1 for x in hh if c(*x)) / len(hh) if c else None

LEVELS = {"strictest": dict(team=.85, need_second=True, legs=7), "strong": dict(team=.80, need_second=False, legs=8)}
def pick_safe(target, lo=None, hi=None, level="strong"):  # noqa: the strictest picker
    """the strictest picker on the builder: each leg needs BOTH teams at 85%+ for the pick in their own last 10, at least one
    more source agreeing (head-to-head 75%+, Flashscore home/away form 80%+, or a footybets tip) and nothing against it"""
    now = time.time(); end = dt.datetime.combine(dt.datetime.now(LAGOS).date(), dt.time(23, 59), LAGOS).timestamp()
    phonebuild.ST["L"] = -0.05                      # underlying pickers stricter than "strict"
    G = phonebuild.games_cached(lo or now + 45 * 60, hi or end)
    LX = phonebuild.fetch_teams(G)
    # every market on every game (not just what the other pickers shortlisted): odds from each game's full market list
    from concurrent.futures import ThreadPoolExecutor as _TPE
    def _all(g):
        _, mk = phonebuild.event_game(g["eid"]); out = []
        for k, (mid, spec, oid, lab) in phonebuild.RB.items():
            od = mk.get((mid, spec, oid))
            if od: out.append(dict(key=k, eid=g["eid"], mid=mid, spec=spec, oid=oid, pick=lab.format(h=g["h"], a=g["a"]), odds=od, ts=g["ts"], game=f"{g['h']} vs {g['a']}", lg=g["lg"], why=""))
        for mid in ("69", "70", "91", "92"):          # a team to score in a half
            od = mk.get((mid, "total=0.5", "12"))
            if od:
                side = g["h"] if mid in ("69", "91") else g["a"]; half = "1st" if mid in ("69", "70") else "2nd"
                out.append(dict(eid=g["eid"], mid=mid, spec="total=0.5", oid="12", pick=f"{side} to score in {half} half", odds=od, ts=g["ts"], game=f"{g['h']} vs {g['a']}", lg=g["lg"], why=""))
        return out
    usable = [g for g in G if len(LX.get(g["hid"], [])) >= 7 and len(LX.get(g["aid"], [])) >= 7]
    with _TPE(8) as ex: C = [c for cs in ex.map(_all, usable) for c in cs]
    phonebuild.ST["L"] = 0.1
    GM = {g["eid"]: g for g in G}
    try:
        import extra, scores
        scores.day_list(False)
    except Exception: extra = None
    # league numbers from every team playing in this window: goals a game and how often each goal pick lands
    LG = collections.defaultdict(dict)
    for g in G:
        for t in (g["hid"], g["aid"]):
            for m in LX.get(t, []): LG[g["lg"]][m["id"]] = m
    def league_ok(c, g):
        M = list(LG[g["lg"]].values())
        if len(M) < 20: return True                       # too little league data to judge: team checks decide
        avg = sum(m["gf"] + m["ga"] for m in M) / len(M)
        if avg < 2.5: return False                        # low-scoring league: no goal picks in the rollover
        tr = team_rates(c, g, {g["hid"]: M, g["aid"]: M})
        return tr is None or None in tr or min(tr) >= .8
    GOAL = {"18", "29", "450001", "68", "90", "69", "70", "91", "92", "860"}
    pre = []
    for c in C:
        if c["odds"] < 1.12 or c["odds"] > 1.60 or c["eid"] not in GM: continue      # no coin-flip prices in a rollover
        g = GM[c["eid"]]
        if not phonebuild.fits(c.get("key", ""), phonebuild.profile(g, LX)) or not phonebuild.side_ok(c.get("key", ""), g): continue     # nothing that contradicts the game
        xh, xa = g["x"].get("1", 99), g["x"].get("3", 99)
        if c["mid"] in ("1", "60200") and ((c["oid"] == "1" and xh >= xa) or (c["oid"] == "3" and xa >= xh)): continue   # never the weaker side
        if c["mid"] in ("10", "63") and ((c["oid"] == "11" and xh * 1.5 <= xa) or (c["oid"] == "9" and xa * 1.5 <= xh)): continue
        mid, oid = c["mid"], c["oid"]
        if mid in ("19", "20") and oid == "13" and ((mid == "19" and xh <= xa) or (mid == "20" and xa <= xh)): continue   # weaker team only
        if (mid == "450005" and ((oid == "3" and xh < xa) or (oid == "0" and xh >= 3.1))) or (mid == "450006" and ((oid == "3" and xa < xh) or (oid == "0" and xa >= 3.1))): continue
        if mid in ("450004", "450005", "450006", "810002") or (mid == "75" and oid == "76") or (mid == "63" and oid == "11"): continue   # + 1st half away or draw (24 Nov)   # user, 10 Nov: no excluded goals or 1st half GG No in the rollover
        few_goals = (mid == "18" and oid == "13") or (mid == "450004" and oid == "5") or (mid == "68" and oid == "13") or (mid == "810002" and oid == "3")
        if few_goals and min(xh, xa) < phonebuild.U35_FAV: continue          # blowout risk: a strong favourite (under 1.60) can run up the score
        goals_happen = (mid in ("18", "68") and oid == "12") or mid in ("29", "450001", "90", "69", "70", "91", "92", "860") or (mid == "75" and oid == "74")
        if goals_happen:
            H, A = LX.get(g["hid"], []), LX.get(g["aid"], [])
            if not H or not A or min(sum(m["gf"] + m["ga"] for m in H) / len(H), sum(m["gf"] + m["ga"] for m in A) / len(A)) < 2.5: continue   # a low-scoring team: out
            if not league_ok(c, g): continue
        tr = team_rates(c, g, LX)
        if not tr or None in tr or min(tr) < LEVELS[level]["team"]: continue
        c["tr"] = tr; pre.append(c)
    def sources(c):
        g = GM[c["eid"]]
        if c["mid"] in ("68", "90", "69", "70", "91", "92", "63", "75", "810002"): hr = h2h_half_rate(c, h2h_halves(g["hid"], g["aid"]))
        else: hr = h2h_rate(c, phonebuild.h2h(g["hid"], g["aid"]))
        fr = sup = None; bad = False
        if extra:
            try:
                fid = scores.match_fid(dict(k=c["eid"] + "|x", game=c["game"], ts=c["ts"]))
                F = extra.fs_form(fid) if fid else None
                fr = extra.fs_rate(c, F) if F else None
                sup, bad = extra.fb_verdict(c, extra.fb_for(c))
            except Exception: pass
        try:
            import sources
            msup, mbad = sources.check(c)
        except Exception: msup, mbad = [], []
        try:
            import season
            ss, sb = season.check(c, g); msup += ss
            if sb: mbad = (mbad or []) + sb
        except Exception: pass
        if mbad: bad = True                                              # FotMob / DFP / Vitibet / the season record clearly against it
        c["more"] = msup
        return c, hr, fr, sup, bad
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(8) as ex: S = list(ex.map(sources, pre))
    best = {}
    for c, hr, fr, sup, bad in S:
        if bad or (hr is not None and hr < .75) or (fr is not None and fr < .8): continue      # anything against it: out
        agree = [x for x in (("head-to-head", hr) if hr is not None and hr >= .75 else None, ("Flashscore home/away", fr) if fr is not None and fr >= .8 else None,
                             ("footybets", sup / 100) if sup and sup >= 70 else None) if x]
        if not agree and (LEVELS[level]["need_second"] or hr is not None or fr is not None): continue   # second source must agree when there is one
        c["r"] = min(.97, min(c["tr"]) * .6 + (sum(v for _, v in agree) / len(agree) if agree else min(c["tr"]) - .05) * .4)
        agree += [(m, 1.0) for m in c.get("more", [])][:0]           # (shown below; not part of the rate)
        c["why"] = f"both teams {min(c['tr']):.0%}+ in their own last 10 (home {c['tr'][0]:.0%}, away {c['tr'][1]:.0%})" + ("; " + ", ".join(f"{n} {v:.0%}" for n, v in agree) if agree else "; no head-to-head/Flashscore data, nothing against") + ("; " + ", ".join(c.get("more", [])) if c.get("more") else "")
        c["edge"] = phonebuild.value(c.get("key", ""), c["r"], c["odds"])
        if c["eid"] not in best or c["edge"] > best[c["eid"]]["edge"]: best[c["eid"]] = c      # the game's best-value strong pick
    pool = list(best.values())
    plan = None                                   # for 3..7 legs: the strongest legs priced high enough to reach the target together
    for k in range(2, LEVELS[level]["legs"] + 1):
        floor = target ** (1 / k) * .9
        cand = sorted((c for c in pool if c["odds"] >= floor), key=lambda c: -c["r"])[:k + 6]
        cand.sort(key=lambda c: -c["r"])
        legs = cand[:k]
        while len(legs) == k and math.prod(c["odds"] for c in legs) < target:    # swap the cheapest leg for the next-best pricier one
            rest = [c for c in cand if c not in legs and c["odds"] > min(l["odds"] for l in legs)]
            if not rest: break
            cheap = min(legs, key=lambda c: c["odds"]); legs[legs.index(cheap)] = rest[0]
        if len(legs) == k and math.prod(c["odds"] for c in legs) >= target * .97:
            chance = math.prod(c["r"] for c in legs)
            if plan is None or chance > plan[0]: plan = (chance, legs)
    if not plan:
        legs = sorted(pool, key=lambda c: -math.log(c["odds"]) / -math.log(c["r"]))[:LEVELS[level]["legs"]]
        return legs, math.prod(c["odds"] for c in legs) if legs else 0
    return plan[1], math.prod(c["odds"] for c in plan[1])

# user, 18 Nov: a 5-odds daily rollover from 1st half double chance, 1st half GG No and 1st half Under 2.5 only – each in the price
# range where it really won on the tracker (1st half double chance 1.15-1.30: 86.7% of 98 legs, beating the odds; 1st half GG No
# 1.15 or less: 89.5% of 76; 1st half Under 2.5 1.15 or less: 86.6% of 97). Pricier legs of these markets lost far more.
# 24 Nov (5 losing days in a row, 44 of 53 legs won): "away or draw" dropped (75% vs 82.5% implied), Over 1.5 top tier (~88%) and
# 1st half Over 0.5 top tier (~86%) added; 1st half Under 2.5 no longer with a strong favourite (see phonebuild.safe_enough)
H1_RANGES = {"h1dc_1x": (1.15, 1.30), "h1gg_n": (1.04, 1.15), "h1u25": (1.04, 1.15), "o15": (1.04, 1.15), "h1o05": (1.04, 1.25)}
def pick_h1(target, max_legs=5):    # user, 29 Nov: at most 5 legs (10-12 short legs lost by one leg almost every day)
    """today's strongest 1st-half legs in those ranges, the normal builder's checks (Flashscore, footybets, FotMob, DFP, Vitibet,
    season) on top, one per game, added strongest first until the ticket reaches the target odds"""
    now = time.time(); end = dt.datetime.combine(dt.datetime.now(LAGOS).date(), dt.time(23, 59), LAGOS).timestamp()
    phonebuild.ST["L"] = 0.1
    G = phonebuild.games_cached(now + 45 * 60, end); LX = phonebuild.fetch_teams(G)
    RB = phonebuild.RB
    F = phonebuild.pick_markets(G, LX, ["h1dc", "h1ggn", "h1u25", "o15", "h1"], 300)
    F = [p for p in F if any(RB[k][:3] == (p["mid"], p["spec"], p["oid"]) and lo <= p["odds"] <= hi for k, (lo, hi) in H1_RANGES.items())]
    GM = {g["eid"]: g for g in G}
    def top(p):                                                                  # the two Over markets: top tier only
        g = GM[p["eid"]]; H, A = LX[g["hid"]], LX[g["aid"]]
        if p["mid"] == "18": return phonebuild.o15_top(H, A)
        if p["mid"] == "68" and p["oid"] == "12":
            H1_, A1_ = [m for m in H if m["h1f"] is not None], [m for m in A if m["h1f"] is not None]
            if len(H1_) < 6 or len(A1_) < 6: return False
            hit = lambda L: sum(m["h1f"] + m["h1a"] > 0 for m in L) / len(L)
            lo = min(hit(H1_), hit(A1_)); return lo >= .9 or (lo >= .8 and min(hit(H1_[-5:]), hit(A1_[-5:])) >= 1)
        return True
    F = [p for p in F if top(p)]
    for p in F: p["chance"] = (min(p["rate"], .99) + 1 / (p["odds"] * 1.06)) / 2
    F.sort(key=lambda p: -p["chance"])
    try:
        import extra
        F, _ = extra.confirm(F, len(F))
    except Exception as e: print("rollover h1 checks skipped:", e)
    # the three markets take turns (user, 22 Nov: "it just pushed out double chance"): best double chance, best GG No, best Under 2.5,
    # then the next of each – so a ticket mixes all three while each still has strong legs
    kinds = (lambda p: p["mid"] == "63", lambda p: p["mid"] == "75", lambda p: p["mid"] == "68" and p["oid"] == "13",
             lambda p: p["mid"] == "18", lambda p: p["mid"] == "68" and p["oid"] == "12")
    Q = [[p for p in F if k(p)] for k in kinds]
    F = []
    while any(Q):
        for q in Q:
            if q: F.append(q.pop(0))
    legs, seen = [], set()
    for p in F:
        if p["eid"] in seen: continue
        seen.add(p["eid"]); p["why"] += " (1st-half rollover)"; legs.append(p)
        if math.prod(l["odds"] for l in legs) >= target or len(legs) >= max_legs: break
    return legs, math.prod(l["odds"] for l in legs) if legs else 0

O25_WON = ((1.30, .836), (1.45, .717), (1.60, .603), (9, .559))   # Over 2.5 won on the phone builder's 813 settled legs, by price (11 Dec review)
def o25_won(od): return next(r for c, r in O25_WON if od <= c)
def pick_o25(target, max_legs=7):
    """user, 1 Dec: an Over 2.5-only rollover at about 5 odds. Legs come from the "Over 2.5 – all together" pools (lowest prices,
    goal-fest teams, strong youth & women's sides) for today's games, every source check on top. Among the ways to reach the target
    with 3..max_legs legs, the one with the best chance (product of the prices' own chances, the price being what held up for
    Over 2.5) is taken – so it uses as few legs as it can instead of stacking very short prices."""
    now = time.time(); end = dt.datetime.combine(dt.datetime.now(LAGOS).date(), dt.time(23, 59), LAGOS).timestamp()
    phonebuild.ST["L"] = 0.1
    G = phonebuild.games_cached(now + 45 * 60, end); LX = phonebuild.fetch_teams(G)
    # user, 11 Dec: "infuse [the Over 2.5 bankers] to the rollover so it can pull the highest win rate" – the bankers' legs join the
    # pool, and a leg at 1.30-1.45 must pass the bankers' shots rule (chances worth 3.0+ goals a game: 73% won vs 68.6% on 37k matches)
    import o25bank
    B = o25bank.pick(G, LX); bank = {p["eid"] for p in B}
    P = [p for p in B] + [p for p in phonebuild.pick_o25all(G, LX) if p["eid"] not in bank and (p["odds"] <= o25bank.SURE)]
    P = sorted(P, key=lambda p: p["odds"])
    try:
        import extra
        P, _ = extra.confirm(P, len(P))
    except Exception as e: print("rollover o25 checks skipped:", e)
    seen, pool = set(), []
    for p in sorted(P, key=lambda p: p["odds"]):
        if p["eid"] in seen or p["odds"] > 1.45: continue                          # 1 Dec (user: "risky prices"): Over 2.5 above 1.45 won only 63% – never in this rollover
        seen.add(p["eid"]); p["why"] = p.get("why", "") + " (Over 2.5 rollover)"; pool.append(p)
    best = None
    for k in range(3, max_legs + 1):
        if len(pool) < k: break
        legs_k = pool[:k]                                                      # the k strongest (shortest) prices ...
        while math.prod(p["odds"] for p in legs_k) < target:                    # ... the shortest swapped for the next pricier one until the target is reached
            nxt = next((p for p in pool if p not in legs_k and p["odds"] > min(l["odds"] for l in legs_k)), None)
            if not nxt: break
            legs_k[legs_k.index(min(legs_k, key=lambda l: l["odds"]))] = nxt
        prod = math.prod(p["odds"] for p in legs_k)
        if prod < target * .97: continue
        ch = math.prod(o25_won(p["odds"]) for p in legs_k)                     # judged on what these prices really won, not on the price alone
        if best is None or ch > best[0]: best = (ch, list(legs_k))
    legs = best[1] if best else pool[:max_legs]
    return legs, math.prod(p["odds"] for p in legs) if legs else 0

H1U15_WON = ((1.40, .78), (1.55, .74), (9, .68))   # 1st half Under 1.5 came true by price (h1u15.py test: Strict 77%, Normal 75%, Relaxed 74%)
def pick_h1u15(target, n=3):
    """user, 14 Dec: "change the Over 2.5 to 1st half Under 1.5 with the latest backing rules ... 3 Under 1.5 daily on the rollover,
    even if it amounts to 2 odds altogether". Today's games through the 1st half Under 1.5 – all together picker (few goals expected,
    both teams' quiet 1st halves, no big favourite, shots, every source check); Normal first, Relaxed only to make up 3 legs.
    The 3 with the best chance are taken (shortest price first) – the ticket is about 2-3.5 odds."""
    import h1u15
    now = time.time(); end = dt.datetime.combine(dt.datetime.now(LAGOS).date(), dt.time(23, 59), LAGOS).timestamp()
    G = phonebuild.games_cached(now + 45 * 60, end); LX = phonebuild.fetch_teams(G)
    pool, seen = [], set()
    for L in (0.1, 0.2):
        if len(pool) >= n: break
        phonebuild.ST["L"] = L
        for p in sorted(h1u15.pick(G, LX), key=lambda p: p["odds"]):
            if p["eid"] in seen: continue
            seen.add(p["eid"]); p["why"] = p.get("why", "") + " (1st half Under 1.5 rollover" + (", relaxed" if L > .1 else "") + ")"; pool.append(p)
    phonebuild.ST["L"] = 0.1
    if len(pool) < n and G:
        # user, 14 Dec: "no matter what we must get 3 games daily" – still short: the day's shortest 1st half Under 1.5 prices
        # (most likely by the market itself), never a game with a big favourite (they score early: 57.0% vs 58.4% in the test)
        LP = phonebuild.list_prices("68", max(g["ts"] for g in G))
        fill = []
        for g in G:
            od = LP.get((g["eid"], "total=1.5", "13"))
            if not od or od < 1.10 or g["eid"] in seen or min(g["x"].get("1") or 9, g["x"].get("3") or 9) < 1.5: continue
            fill.append(dict(eid=g["eid"], mid="68", spec="total=1.5", oid="13", pick="1st half Under 1.5", odds=od, ts=g["ts"], game=f"{g['h']} vs {g['a']}",
                             lg=g["lg"], rate=1 / (od * 1.07), why=f"1st half Under 1.5 at {od} – among the day's shortest prices (rollover filler: not enough backed games today)"))
        pool += sorted(fill, key=lambda p: p["odds"])[:n - len(pool)]
    legs = sorted(pool[:n], key=lambda p: p["ts"])
    return legs, math.prod(p["odds"] for p in legs) if legs else 0

def pick_markets_roll(level, target):
    """18 Dec: the other rollover markets (not used by the owner's or Constance's rollover). Today's games through the builder's own
    pickers – GG bankers, double chance (balanced), Over 1.5 (1.15 or less, strong attacks) or all of them together (one leg a game,
    the markets taking turns) – every source check on top. Among the ways to reach the target with 2..max legs, the one with the best
    chance (each leg's stats rate and its price together) is taken, so it uses as few legs as it can."""
    import ggbank, dc, o25bank, h1u15
    now = time.time(); end = dt.datetime.combine(dt.datetime.now(LAGOS).date(), dt.time(23, 59), LAGOS).timestamp()
    phonebuild.ST["L"] = 0.1
    G = phonebuild.games_cached(now + 45 * 60, end); LX = phonebuild.fetch_teams(G)
    o15 = lambda: [p for p in phonebuild.pick_goals(G, LX, "o15") if p["odds"] <= phonebuild.O15_MAX]
    chance = lambda p: (min(p.get("rate") or 1 / (p["odds"] * 1.06), .97) + 1 / (p["odds"] * 1.06)) / 2
    if level == "gg": P, max_legs = ggbank.pick(G, LX), 5
    elif level == "dc": P, max_legs = dc.pick(G, LX), 7
    elif level == "o15": P, max_legs = o15(), 8
    else:                                                                        # mix: the markets take turns, best of each first
        Q = []
        for f in (o25bank.pick, ggbank.pick, dc.pick, h1u15.pick, lambda G, LX: o15()):
            try: Q.append(sorted(f(G, LX), key=lambda p: -chance(p)))
            except Exception as e: print("rollover mix picker skipped:", e); Q.append([])
        P = []
        while any(Q):
            for q in Q:
                if q: P.append(q.pop(0))
        max_legs = 6
    try:
        import extra
        P, _ = extra.confirm(P, len(P))
    except Exception as e: print("rollover checks skipped:", e)
    seen, pool = set(), []
    for p in P:
        if p["eid"] in seen or p["odds"] > 1.60: continue                       # rollover legs stay short-priced
        seen.add(p["eid"]); p["why"] = p.get("why", "") + f" ({LEVEL_NAME[level]} rollover)"; pool.append(p)
    if level not in ("mix", "dc"): pool.sort(key=lambda p: -chance(p))           # mix and double chance keep their turns (balance)
    best = None
    for k in range(2, max_legs + 1):
        cand = sorted(pool[:max(k, 3 * k)], key=lambda p: -p["odds"] * chance(p))   # the strongest few, best value first
        legs_k = sorted(pool[:k], key=lambda p: p["odds"])
        for nxt in cand:                                                          # swap the shortest for a pricier strong leg until the target
            if math.prod(p["odds"] for p in legs_k) >= target: break
            if nxt in legs_k or nxt["odds"] <= legs_k[0]["odds"]: continue
            legs_k[0] = nxt; legs_k.sort(key=lambda p: p["odds"])
        prod = math.prod(p["odds"] for p in legs_k)
        if len(legs_k) < k or prod < target * .97: continue
        ch = math.prod(chance(p) for p in legs_k)
        if best is None or ch > best[0]: best = (ch, list(legs_k))
    # target out of reach today (short-priced markets): the most odds the strongest legs give – the page's "lower odds" rule decides
    legs = best[1] if best else sorted(pool[:3 * max_legs], key=lambda p: -p["odds"] * chance(p))[:max_legs]
    legs = sorted(legs, key=lambda p: p["ts"])
    return legs, math.prod(p["odds"] for p in legs) if legs else 0

def page_note(msg):
    """put a message where the person's page can show it next to the rollover button (matched by the request id)"""
    if not CUR.get("rid"): return
    P = users.paths(CUR["uid"])
    builds = json.load(open(P["builds"])) if os.path.exists(P["builds"]) else []
    builds.insert(0, dict(when=dt.datetime.now(LAGOS).strftime("%a %d %b %H:%M"), at=int(time.time()), req={"type": "rollover", "rid": CUR["rid"]}, ok=False, msg=msg))
    json.dump(builds[:40], open(P["builds"], "w"), indent=0)

def build_today(s, notify, force=False):
    if not s.get("active"): return
    if users.sub_status(CUR.get("uid") or users.OWNER)[0] == "ended":            # 17 Dec: no new rollover ticket once the trial / plan has ended
        if not s.get("ended_note"):
            notify("Rollover paused", f"Your free trial has ended – subscribe ({users.plans_text()}) and your rollover carries on.", "default", "pause_button")
            s["ended_note"] = 1; save(s)
        return
    s.pop("ended_note", None)
    if s.get("current") and s["current"].get("date") == today() and not force: return
    if s.get("current") and s["current"].get("result") is None and s["current"].get("date") == today():
        notify("Rollover ticket already out", f"Today's code is {s['current']['code']}.", "default"); page_note(f"Today's rollover code is already out: {s['current']['code']}"); return
    level = s.get("level", "strong")
    if level in NEW_LEVELS and CUR.get("uid") in KEEP: level = "o25"                   # never on the owner's / Constance's rollover
    legs, prod = pick_markets_roll(level, s["odds"]) if level in NEW_LEVELS else pick_h1u15(s["odds"]) if level == "h1u15" else pick_h1(s["odds"]) if level == "h1" else pick_o25(s["odds"]) if level == "o25" else pick_safe(s["odds"], level=level)
    level_note = ""
    if level == "strictest" and (not legs or prod < max(s.get("min_odds", 1.8), s["odds"] * .85)):
        legs2, prod2 = pick_safe(s["odds"], level="strong")     # strictest can't reach it today: use Strong for today only
        if legs2 and prod2 > prod:
            level_note = "Strictest checks only reached {:.2f} odds today, so today's ticket uses the Strong checks (both teams 80%+).\n".format(prod)
            legs, prod = legs2, prod2
    short = not legs or prod < s["odds"] * .85
    if level == "h1u15" and len(legs) >= 3: short = False                      # user, 14 Dec: 3 legs every day, whatever the odds come to
    lower_note = ""
    if short and s.get("short", "lower") == "lower" and legs and prod >= s.get("min_odds", 1.8):
        short = False; lower_note = f"Only {prod:.2f} odds today: not enough games passed the strict rollover checks to reach {s['odds']:g}.\n"
    if short:
        notify("Rollover: no safe ticket today", f"Not enough games passed the strict rollover checks today ({prod:.2f} odds possible, your minimum {s.get('min_odds', 1.8):g}" + (f", your target {s['odds']:g}" if s.get("short") == "skip" else "") + f"). The rollover waits for tomorrow (stake stays {naira(s['stake'])}).", "default", "warning")
        s["current"] = {"date": today(), "code": None, "result": "skip"}; save(s)
        page_note(f"No safe rollover ticket today ({prod:.2f} odds possible, your minimum {s.get('min_odds', 1.8):g}). Your stake waits for tomorrow."); return
    res = phonebuild.finish([legs], "rollover", {"rollover": f"daily rollover day {s['day']}"}, [], {"type": "rollover"})
    if not res.get("ok"):
        notify("Rollover: booking failed", "SportyBet refused the booking; it will try again in a few minutes.", "default", "warning"); page_note("SportyBet refused the booking; it will try again in a few minutes."); return
    t = res["tickets"][0]
    s["current"] = {"date": today(), "code": t["code"], "odds": t["odds"], "stake": s["stake"], "n": len(t["legs"]), "result": None}
    save(s)
    P = users.paths(CUR["uid"])
    builds = json.load(open(P["builds"])) if os.path.exists(P["builds"]) else []
    builds.insert(0, dict(when=dt.datetime.now(LAGOS).strftime("%a %d %b %H:%M"), at=int(time.time()), req={"type": "rollover", "legs": len(t["legs"]), "rid": CUR.get("rid")}, ok=True,
                          kind=f"daily rollover – day {s['day']}", note=[f"Stake {naira(s['stake'])} → returns {naira(s['stake'] * t['odds'])} if it wins"], tickets=[t]))
    json.dump(builds[:40], open(P["builds"], "w"), indent=0)
    if P["track"]: subprocess.run([sys.executable, os.path.join(SITE, "tracker", "track.py"), "add", f"{dt.datetime.now(LAGOS).strftime('%a %d %b')} - daily rollover day {s['day']}", t["code"]], capture_output=True)
    body = level_note + lower_note + f"Stake {naira(s['stake'])} → {naira(s['stake'] * t['odds'])} if it wins\n{len(t['legs'])} legs, {t['odds']} odds\n\n" + "\n".join(f"{l['t']} {l['game']}: {l['pick']} @ {l['odds']}" for l in t["legs"])
    notify(f"Rollover day {s['day']}: {t['code']}", body)

def tick(notify_for, lock=None):
    """every person's rollover: notify_for(uid) gives the notify function for that person"""
    changed = False
    for uid in users.all_users():
        if os.path.exists(users.paths(uid)["roll"]) and not users.suspended(uid):      # a suspended person's rollover stops
            CUR["uid"] = uid; CUR["rid"] = None
            try: changed |= bool(tick_one(notify_for(uid), lock))
            except Exception as e: print("rollover tick", uid, e, flush=True)
    return changed

def tick_one(notify, lock=None):
    """called every few seconds by the listener: build today's ticket at the set hour; settle it from scores.json"""
    s = load()
    if not s.get("active"): return False
    changed = False
    cur = s.get("current") or {}
    now = dt.datetime.now(LAGOS)
    if cur.get("date") != today() and now.hour >= s.get("hour", 10) and (cur.get("result") is not None or not cur.get("code")):
        if lock:
            with lock: build_today(s, notify)
        else: build_today(s, notify)
        return True
    if cur.get("code") and cur.get("result") is None:
        try: sc = json.load(open(os.path.join(HERE, "scores.json"))).get("legs", {})
        except Exception: sc = {}
        rs = [sc.get(f"{cur['code']}#{i}", {}).get("r", "") for i in range(cur.get("n", 0))]
        if "L" in rs:
            cur["result"] = "lost"; s["history"].insert(0, dict(date=cur["date"], day=s["day"], code=cur["code"], stake=cur["stake"], odds=cur["odds"], result="lost", returned=0))
            notify(f"Rollover lost on day {s['day']}", f"{cur['code']} lost a leg. Starting again tomorrow from {naira(s['start_stake'])}.", "high", "x")
            s["stake"] = s["start_stake"]; s["day"] = 1; changed = True
        elif rs and all(r == "W" for r in rs):
            ret = cur["stake"] * cur["odds"]; cur["result"] = "won"
            s["history"].insert(0, dict(date=cur["date"], day=s["day"], code=cur["code"], stake=cur["stake"], odds=cur["odds"], result="won", returned=round(ret)))
            notify(f"Rollover day {s['day']} WON ✅", f"{cur['code']} won: {naira(cur['stake'])} → {naira(ret)}. Tomorrow's stake: {naira(ret)} (day {s['day'] + 1}).", "high", "white_check_mark")
            s["stake"] = round(ret); s["day"] += 1; changed = True
        if changed: s["history"] = s["history"][:60]; save(s)
    return changed
