#!/usr/bin/env python3
"""Bet9ja (user, 5 Dec: "bet9ja to pull its own games, not copying games from sportybet" – and it must never affect the SportyBet
builder). Only poll.py calls this, and only for a request with book = "bet9ja"; nothing in phonebuild.py imports it.

How a Bet9ja build works:
- the game list is Bet9ja's own (every football league on sports.bet9ja.com, 1X2 and goal prices from Bet9ja);
- each Bet9ja game carries EXTID = the Sportradar match number, so the same team stats as the SportyBet builder are used
  (games on Bet9ja only included – their teams come from Sportradar's match info);
- the normal builder (phonebuild.main) picks the legs with all its usual rules on that list; for the duration of this one
  build its game list and its booking step are pointed at Bet9ja, then put back (the builder runs one request at a time);
- every leg is re-priced with Bet9ja's own odds and booked on Bet9ja; a market Bet9ja doesn't offer for a game is left out."""
import calendar, json, math, os, re, subprocess, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
import phonebuild as P

HERE = os.path.dirname(os.path.abspath(__file__)); CACHE = os.path.join(HERE, "cache"); os.makedirs(CACHE, exist_ok=True)
API = "https://sports.bet9ja.com/desktop/feapi"
H = ["-H", "Accept: application/json", "-H", "Origin: https://sports.bet9ja.com", "-H", "Referer: https://sports.bet9ja.com/"]

def req(path, data=None, timeout=40):
    cmd = ["curl", "-s", "--compressed", "-m", str(timeout), "-A", P.UA, *H]
    if data is not None: cmd += ["--data", urllib.parse.urlencode(data)]
    for i in range(3):
        try:
            d = json.loads(subprocess.run(cmd + [API + path], capture_output=True, text=True).stdout)
            if d.get("R") == "OK": return d.get("D")
        except Exception: pass
        time.sleep(2 + 2 * i)

# ---------- SportyBet market (mid, spec, oid) -> Bet9ja selection key ----------
def key(leg):
    mid, spec, oid = str(leg["mid"]), leg.get("spec") or "", str(leg["oid"])
    ln = spec[6:] if spec.startswith("total=") else None
    ou = {"12": "O", "13": "U"}.get(oid)
    side = "O" if " Over " in f" {leg.get('pick', '')} " else "U" if " Under " in f" {leg.get('pick', '')} " else None
    simple = _SIMPLE
    if (mid, oid) in simple: return simple[(mid, oid)]
    return _key_lines(mid, ln, ou, side)

_SIMPLE = {("1", "1"): "S_1X2_1", ("1", "2"): "S_1X2_X", ("1", "3"): "S_1X2_2",
              ("10", "9"): "S_DC_1X", ("10", "10"): "S_DC_12", ("10", "11"): "S_DC_X2",
              ("29", "74"): "S_GGNG_Y", ("29", "76"): "S_GGNG_N",
              ("60", "1"): "S_1X21T_1", ("60", "2"): "S_1X21T_X", ("60", "3"): "S_1X21T_2",
              ("63", "9"): "S_DC1T_1X", ("63", "10"): "S_DC1T_12", ("63", "11"): "S_DC1T_X2",
              ("75", "74"): "S_GGNG1T_Y", ("75", "76"): "S_GGNG1T_N",
              ("860", "74"): "S_CHANCEMIX_1orGG",
              ("60200", "1"): "S_1X21_11", ("60200", "3"): "S_1X21_21",
              ("105", "2"): "S_1X21ST10MIN_X", ("900069", "2"): "S_1X21ST5MIN_X"}

def _key_lines(mid, ln, ou, side):
    if ln and ou:
        if mid == "18": return f"S_OU@{ln}_{ou}"
        if mid == "68": return f"S_OU1T@{ln}_{ou}"
        if mid == "90": return f"S_OU2T@{ln}_{ou}"
        if mid == "19": return f"S_HAOU@{ln}_{ou}H"
        if mid == "20": return f"S_HAOU@{ln}_{ou}A"
    if ln and side:                                                   # corners: Over/Under read from the pick
        if mid == "166": return f"S_OUCORNERS@{ln}_{side}"
        if mid == "177": return f"S_C1HTOU@{ln}_{side}"
        if mid == "900300": return f"S_CORNERSHOMEOU@{ln}_HC{side}"
        if mid == "900301": return f"S_CORNERSAWAYOU@{ln}_AC{side}"
    return None                                                       # handicaps, excluded goals, goal bounds, 1st-half team corners

# ---------- Bet9ja's own game list ----------
_GL = {"at": 0, "list": [], "ev": {}}
def _teams(extid):
    """Sportradar team numbers of a match (kept for good: they never change)"""
    f = os.path.join(CACHE, "b9teams.json")
    try: T = json.load(open(f))
    except Exception: T = {}
    if extid in T: return T[extid]
    d = P.get(f"https://stats.fn.sportradar.com/sportybet/en/Europe:Berlin/gismo/match_info/{extid}", "https://www.sportybet.com/")
    try: m = d["doc"][0]["data"]["match"]; r = [str(m["teams"]["home"]["uid"]), str(m["teams"]["away"]["uid"])]
    except Exception: return None
    T[extid] = r
    try: json.dump(T, open(f, "w"))
    except OSError: pass
    return r

def warm():
    _GL["at"] = 0; return len(games(0, 9e9))

def games(lo, hi):
    """Bet9ja's football games kicking off in [lo, hi], in the builder's own shape (eid = sr:match:EXTID)"""
    if time.time() - _GL["at"] > 100 * 60 or not _GL["list"]:     # the listener refreshes it every 90 minutes; prices are re-read at booking
        pal = (req("/PalimpsestAjax/GetSports?DISP=0") or {}).get("PAL", {}).get("1", {})
        gids = [gid for sg in pal.get("SG", {}).values() for gid in sg.get("G", {})]
        def league(gid):
            d = req(f"/PalimpsestAjax/GetEventsInGroupV2?GROUPID={gid}&DISP=0&GROUPMARKETID=1") or {}
            E = d.get("E") or []
            return E if isinstance(E, list) else list(E.values())
        with ThreadPoolExecutor(4) as ex: E = [e for L in ex.map(league, gids) for e in L]
        sb = {g["eid"]: g for g in P.games_cached(time.time(), time.time() + 7 * 86400)}   # SportyBet's list: team numbers for the shared games
        out, ev = [], {}
        def one(e):
            ext = str(e.get("EXTID") or "")
            if not ext.isdigit() or " - " not in e.get("DS", ""): return None
            if "Simulated" in str(e.get("SG")) or "SRL" in str(e.get("GN")) or re.search(r"\bsrl\b", e["DS"], re.I): return None   # virtual games (same rule as SportyBet's list)
            eid = "sr:match:" + ext; s = sb.get(eid)
            tm = [s["hid"], s["aid"]] if s else _teams(ext)
            if not tm: return None
            O = e.get("O") or {}
            f = lambda k: float(O[k]) if k in O else None
            h, a = e["DS"].split(" - ", 1)
            g = dict(eid=eid, ts=calendar.timegm(time.strptime(e["STARTDATEUTC"], "%Y-%m-%dT%H:%M:%SZ")), h=h, a=a,
                     lg=f"{e.get('SG', '')} - {e.get('GN', '')}", hid=tm[0], aid=tm[1], b9=e["ID"], b9c=e.get("C"),
                     x={k: v for k, v in (("1", f("S_1X2_1")), ("2", f("S_1X2_X")), ("3", f("S_1X2_2"))) if v},
                     ou={(f"total={ln}", oid): v for ln in ("1.5", "2.5", "3.5") for oid, sg in (("12", "O"), ("13", "U")) if (v := f(f"S_OU@{ln}_{sg}"))})
            return g, e
        with ThreadPoolExecutor(6) as ex:
            for r in ex.map(one, E):
                if r and r[0]["x"]: out.append(r[0]); ev[r[0]["eid"]] = r[1]
        if out: _GL.update(at=time.time(), list=out, ev=ev)
        print(f"bet9ja: {len(out)} games read ({len(E)} listed)", flush=True)
    return [g for g in _GL["list"] if lo <= g["ts"] <= hi]

def event_full(b9id):
    """(every Bet9ja price of one game {selection key: odds}, its Sportradar match number)"""
    d = req(f"/PalimpsestAjax/GetEvent?EVENTID={b9id}") or {}
    return {k: float(v) for k, v in (d.get("O") or {}).items()}, str(d.get("EXTID") or "")
def event_odds(b9id): return event_full(b9id)[0]

def rev(k):
    """a Bet9ja selection key back to the builder's market (mid, spec, oid) so live scores can settle it; None if unknown"""
    for (mid, oid), v in _SIMPLE.items():
        if v == k: return mid, "", oid
    m = re.fullmatch(r"(S_OU|S_OU1T|S_OU2T|S_OUCORNERS|S_C1HTOU)@([\d.]+)_([OU])", k)
    if m: return {"S_OU": "18", "S_OU1T": "68", "S_OU2T": "90", "S_OUCORNERS": "166", "S_C1HTOU": "177"}[m.group(1)], f"total={m.group(2)}", "12" if m.group(3) == "O" else "13"
    m = re.fullmatch(r"S_HAOU@([\d.]+)_([OU])([HA])", k)
    if m: return ("19" if m.group(3) == "H" else "20"), f"total={m.group(1)}", "12" if m.group(2) == "O" else "13"
    m = re.fullmatch(r"S_CORNERS(HOME|AWAY)OU@([\d.]+)_[HA]C([OU])", k)
    if m: return ("900300" if m.group(1) == "HOME" else "900301"), f"total={m.group(2)}", "12" if m.group(3) == "O" else "13"
    return None

# ---------- booking ----------
def book(legs):
    """legs: [(bet9ja event dict, key, odds)] -> booking code or None"""
    odds = {f"{e['ID']}${k}": od for e, k, od in legs}
    tot = 1.0
    for v in odds.values(): tot *= v
    evs = {}
    for e, k, od in legs:
        sid = f"{e['ID']}${k}"; mk = k.rsplit("_", 1)[0]
        evs[sid] = dict(id=sid, eventId=e["ID"], eventCode=e.get("C"), eventName=e["DS"].replace(" - ", " v "), market=mk.split("@")[0], sid=k,
                        sign=k.rsplit("_", 1)[1], GN=e.get("GN"), leagueName=e.get("GN"), SG=e.get("SG"), startdate=e["STARTDATE"].replace("-", "/"),
                        oddValue=od, hnd=mk.split("@")[1] if "@" in mk else "", sportName="Soccer")
    bs = {"BETS": [{"BSTYPE": 1, "TAB": 1, "NUMLINES": len(legs), "COMB": 1, "TYPE": len(legs), "STAKE": 100, "POTWINMIN": round(100 * tot, 2),
                    "POTWINMAX": round(100 * tot, 2), "BONUSMIN": 0, "BONUSMAX": 0, "ODDMIN": round(tot, 2), "ODDMAX": round(tot, 2), "ODDS": odds, "FIXED": {}}],
          "EVS": evs, "IMPERSONIZE": 0}
    d = req("/PlacebetAjax/BookABetV2", {"BETSLIP": json.dumps(bs), "IS_PASSBET": 0}, 60)
    try: return d[0]["RIS"]
    except Exception: return None

def load(code):
    """{selection id: odds} of a Bet9ja booking code (the reload check)"""
    d = req(f"/CouponAjax/GetBookABetCoupon?couponCode={code}") or {}
    return {k: float(v["V"]) for k, v in (d.get("O") or {}).items()}

def finish(T, kind, names, note, req_):
    """stands in for phonebuild.finish during a Bet9ja build: each ticket re-priced with Bet9ja's odds, booked and reloaded"""
    if req_.get("_legs_only"): return dict(ok=bool(T and T[0]), legs=(T[0] if T else []), note=note, kind=names.get(kind, kind))
    res, missing = [], 0
    EV = _GL["ev"]                                                    # this build's list (the warm-up may swap in a newer one meanwhile)
    for t in T:
        t = [p for p in t if p["eid"] in EV]
        t.sort(key=lambda p: p["ts"])
        eids = list(dict.fromkeys(p["eid"] for p in t))
        with ThreadPoolExecutor(6) as ex: OD = dict(zip(eids, ex.map(lambda eid: event_odds(EV[eid]["ID"]), eids)))
        legs, keep = [], []
        for p in t:
            k = key(p); od = OD.get(p["eid"], {}).get(k) if k else None
            if not od: missing += 1; continue
            legs.append((EV[p["eid"]], k, od)); keep.append(dict(p, odds=od))
        if not legs: continue
        code = book(legs)
        got = load(code) if code else {}
        if not code or len(got) != len(legs):
            note.append("Bet9ja refused one booking."); continue
        res.append(dict(code=code, book="Bet9ja", odds=round(math.prod(got.values()), 2),
                        legs=[dict(t=P.hm(p["ts"]), game=p["game"], lg=p["lg"], pick=p["pick"], odds=p["odds"], why=p["why"], ts=p["ts"], eid=p["eid"],
                                   mid=p["mid"], spec=p["spec"], oid=p["oid"], k=f"{p['eid'].split(':')[-1]}|{p['mid']}|{p['spec']}|{p['oid']}") for p in keep]))
    if missing: note.append(f"{missing} leg(s) left out: Bet9ja doesn't offer that market for the game.")
    if res: note.insert(0, "Booked on Bet9ja – games and prices from Bet9ja; load the code(s) on bet9ja.com or the Bet9ja app.")
    for r_ in res:
        ch = 1.0
        for l in r_["legs"]: ch *= min(.97, 1 / (l["odds"] * 1.05))
        r_["chance"] = round(ch, 4)
    return dict(ok=bool(res), kind=names.get(kind, kind) + " (Bet9ja)", req=req_, tickets=res, note=note,
                first=min((l["ts"] for r_ in res for l in r_["legs"]), default=None))

def _leg(p, ext):
    """a combined leg in the builder's shape: Sportradar match number and builder market when known (live scores and results
    use them), otherwise marked as Bet9ja-only so nothing is looked up against the wrong match"""
    m = rev(p["key"]) if ext else None
    eid = f"sr:match:{ext}" if ext else f"b9:{p['e']['ID']}"
    mid, spec, oid = m or ("b9", "", p["key"])
    d = dict(t=P.hm(p["ts"]), game=p["game"], lg=p["lg"], pick=p["pick"], odds=p["odds"], why=f"from {p['src']}", ts=p["ts"], eid=eid, mid=mid, spec=spec, oid=oid)
    if m: d["k"] = f"{ext}|{mid}|{spec}|{oid}"                         # only settleable legs get a key (scores.py settles by it)
    return d

def combine(req_):
    """Bet9ja codes combined into the tickets asked for – same rules as the SportyBet combine (started games out, a game on two
    codes keeps the first code's pick, legs by kick-off, staggered shares when tickets x legs is more than there are); every leg
    re-priced from Bet9ja, booked and reloaded"""
    codes = []
    for c in re.split(r"[^A-Za-z0-9]+", " ".join(req_.get("codes") or [])):
        c = c.upper()
        if len(c) >= 5 and c not in codes: codes.append(c)
    with ThreadPoolExecutor(4) as ex: L = list(ex.map(lambda c: (req(f"/CouponAjax/GetBookABetCoupon?couponCode={c}") or {}).get("O") or {}, codes))
    now = time.time(); legs, seen, note, started, clash, bad = [], set(), [], 0, 0, []
    for code, O in zip(codes, L):
        if not O: bad.append(code); continue
        for sid, v in O.items():
            ts = calendar.timegm(time.strptime(v["STARTDATEUTC"], "%Y-%m-%dT%H:%M:%SZ"))
            if ts <= now + 60: started += 1; continue
            if v["E_ID"] in seen: clash += 1; continue
            seen.add(v["E_ID"])
            legs.append(dict(e=dict(ID=v["E_ID"], C=v.get("E_C"), DS=v["E_NAME"], GN=v.get("GN"), SG="", STARTDATE=v["STARTDATE"]), key=sid.split("$", 1)[1],
                             ts=ts, game=v["E_NAME"].replace(" - ", " vs "), lg=v.get("GN") or "", pick=f"{v.get('M_NAME', '')} – {str(v.get('SGN', '')).strip()}" + (f" {sid.split('@', 1)[1].split('_')[0]}" if "@" in sid else ""), src=code))
    if bad: note.append("Could not load: " + ", ".join(bad) + " (check they are Bet9ja codes).")
    if started: note.append(f"{started} leg(s) had already started and were left out.")
    if clash: note.append(f"{clash} game(s) were on more than one code with different picks; the first pick was kept (one game can only be once on a slip).")
    if not legs: return dict(ok=False, msg=" ".join(note) or "No legs left to combine.")
    legs.sort(key=lambda p: p["ts"]); n = len(legs)
    try: L_ = max(0, min(int(req_.get("legs") or 0), 100))
    except Exception: L_ = 0
    try: N_ = max(0, min(int(req_.get("tickets") or 0), 20))
    except Exception: N_ = 0
    if not L_ and not N_: T = [legs]
    else:
        if L_ and L_ > n: note.append(f"Only {n} legs were available, so each ticket has {n} legs instead of {L_}."); L_ = n
        both = bool(L_ and N_)
        if not L_: L_ = max(1, -(-n // N_))
        if not N_: N_ = -(-n // L_)
        if not both or N_ * L_ <= n:
            T = [[] for _ in range(N_)]; k = 0
            for p in legs:
                while len(T[k % N_]) >= L_: k += 1
                T[k % N_].append(p); k += 1
                if all(len(t) >= L_ for t in T): break
            left = n - sum(len(t) for t in T)
            if left: note.append(f"{left} leg(s) were not needed for {N_} tickets of {L_} and were left out.")
        else:
            T = [[legs[(round(i * n / N_) + j) % n] for j in range(L_)] for i in range(N_)]
            note.append(f"{N_} tickets × {L_} legs needs {N_ * L_} legs but the codes have {n}, so some games are on more than one ticket.")
        T = [t for t in T if t]
    ids = list(dict.fromkeys(p["e"]["ID"] for p in legs))
    with ThreadPoolExecutor(6) as ex: FULL = dict(zip(ids, ex.map(event_full, ids)))
    OD = {i: f[0] for i, f in FULL.items()}; EXT = {i: f[1] for i, f in FULL.items()}
    res, gone = [], 0
    for t in T:
        bl, keep = [], []
        for p in t:
            od = OD.get(p["e"]["ID"], {}).get(p["key"])
            if not od: gone += 1; continue
            bl.append((p["e"], p["key"], od)); keep.append(dict(p, odds=od))
        if not bl: continue
        code = book(bl); got = load(code) if code else {}
        if not code or len(got) != len(bl): note.append("Bet9ja refused one booking."); continue
        res.append(dict(code=code, book="Bet9ja", odds=round(math.prod(got.values()), 2),
                        legs=[_leg(p, EXT.get(p["e"]["ID"])) for p in keep]))
    if gone: note.append(f"{gone} leg(s) left out: Bet9ja no longer offers that pick.")
    if res: note.insert(0, "Booked on Bet9ja – every leg at Bet9ja's current price; load the code(s) on bet9ja.com or the Bet9ja app.")
    for r_ in res:
        ch = 1.0
        for l in r_["legs"]: ch *= min(.97, 1 / (l["odds"] * 1.05))
        r_["chance"] = round(ch, 4)
    return dict(ok=bool(res), kind="combined " + " + ".join(codes) + " (Bet9ja)", req=req_, tickets=res, note=note,
                first=min((l["ts"] for r_ in res for l in r_["legs"]), default=None))

# ---------- convert a code between SportyBet and Bet9ja (16 Dec, user: "code converter ... using same code of the original booking") ----------
def convert(req_):
    """the same games and picks, booked on the other site at its own current prices. Games are matched by their Sportradar
    match number (both sites carry it), markets by the same table the Bet9ja builder uses; a pick the other site doesn't
    offer, a game it doesn't list or a game that has started is left out and named in the note."""
    code = re.sub(r"[^A-Za-z0-9]", "", str(req_.get("code", ""))).upper()
    to = "sportybet" if req_.get("to") == "sportybet" else "bet9ja"
    if len(code) < 5: return dict(ok=False, msg="Enter the booking code.")
    now = time.time(); note, miss, started = [], [], 0
    if to == "bet9ja":                                                            # SportyBet -> Bet9ja
        outs = P.load(code)
        if not outs: return dict(ok=False, msg=f"Could not load {code} from SportyBet (check it is a SportyBet code).")
        games(0, 9e9); EV = _GL["ev"]
        cand = []
        for e in outs:
            m = e["markets"][0]; o = m["outcomes"][0]; ts = e["estimateStartTime"] / 1000
            game = f"{e['homeTeamName']} vs {e['awayTeamName']}"
            if ts <= now + 60: started += 1; continue
            leg = dict(mid=m["id"], spec=m.get("specifier") or "", oid=o["id"], pick=f"{m.get('desc') or m.get('name') or ''} – {o['desc']}".strip(" –"))
            k = key(leg); ev = EV.get(e["eventId"])
            if not ev: miss.append(f"{game} (not on Bet9ja)"); continue
            if not k: miss.append(f"{game}: {leg['pick']} (no such market on Bet9ja)"); continue
            cand.append(dict(e=ev, key=k, ts=ts, game=game, lg=e["sport"]["category"]["name"] + " - " + e["sport"]["category"]["tournament"]["name"], pick=leg["pick"], src=code))
        ids = list(dict.fromkeys(c["e"]["ID"] for c in cand))
        with ThreadPoolExecutor(6) as ex: FULL = dict(zip(ids, ex.map(event_full, ids)))
        bl, keep = [], []
        for c in sorted(cand, key=lambda c: c["ts"]):
            od = FULL[c["e"]["ID"]][0].get(c["key"])
            if not od or od <= 1.01: miss.append(f"{c['game']}: {c['pick']} (Bet9ja isn't offering it now)"); continue
            bl.append((c["e"], c["key"], od)); keep.append(dict(c, odds=od))
        if not bl: return dict(ok=False, msg=f"None of the games on {code} could be put on Bet9ja." + (" Left out: " + "; ".join(miss[:12]) if miss else ""))
        new = book(bl); got = load(new) if new else {}
        if not new or len(got) != len(bl): return dict(ok=False, msg="Bet9ja refused the booking – try again in a minute.")
        T = [dict(code=new, book="Bet9ja", odds=round(math.prod(got.values()), 2), legs=[_leg(p, FULL[p["e"]["ID"]][1]) for p in keep])]
    else:                                                                         # Bet9ja -> SportyBet
        O = (req(f"/CouponAjax/GetBookABetCoupon?couponCode={code}") or {}).get("O") or {}
        if not O: return dict(ok=False, msg=f"Could not load {code} from Bet9ja (check it is a Bet9ja code).")
        rows = []
        for sid, v in O.items():
            ts = calendar.timegm(time.strptime(v["STARTDATEUTC"], "%Y-%m-%dT%H:%M:%SZ")); game = v["E_NAME"].replace(" - ", " vs ")
            if ts <= now + 60: started += 1; continue
            rows.append((sid, v, ts, game))
        with ThreadPoolExecutor(6) as ex: EXT = dict(zip([r[1]["E_ID"] for r in rows], ex.map(lambda r: event_full(r[1]["E_ID"])[1], rows)))
        legs = []
        for sid, v, ts, game in rows:
            k = sid.split("$", 1)[1]; m = rev(k); ext = EXT.get(v["E_ID"])
            pick = f"{v.get('M_NAME', '')} – {str(v.get('SGN', '')).strip()}" + (f" {sid.split('@', 1)[1].split('_')[0]}" if "@" in sid else "")
            if not ext: miss.append(f"{game} (Bet9ja-only game)"); continue
            if not m: miss.append(f"{game}: {pick} (no such market on SportyBet)"); continue
            legs.append(dict(eid=f"sr:match:{ext}", mid=m[0], spec=m[1], oid=m[2], pick=pick, ts=ts, game=game, lg=v.get("GN") or ""))
        sel = lambda L: [dict(eventId=p["eid"], marketId=p["mid"], specifier=p["spec"], outcomeId=p["oid"]) for p in L]
        new = P.post(sel(legs)) if legs else None; o = P.load(new) if new else []
        if legs and len(o) != len(legs):                                          # one pick SportyBet won't take: find which, book the rest
            with ThreadPoolExecutor(6) as ex: ok_ = list(ex.map(lambda p: bool(P.post(sel([p]))), legs))
            miss += [f"{p['game']}: {p['pick']} (SportyBet isn't offering it now)" for p, y in zip(legs, ok_) if not y]
            legs = [p for p, y in zip(legs, ok_) if y]
            new = P.post(sel(legs)) if legs else None; o = P.load(new) if new else []
        if not legs or len(o) != len(legs): return dict(ok=False, msg=f"None of the games on {code} could be put on SportyBet." + (" Left out: " + "; ".join(miss[:12]) if miss else ""))
        OD = {(e["eventId"], e["markets"][0]["id"], e["markets"][0].get("specifier") or "", e["markets"][0]["outcomes"][0]["id"]): float(e["markets"][0]["outcomes"][0]["odds"]) for e in o}
        T = [dict(code=new, odds=round(math.prod(OD.values()), 2), legs=[dict(t=P.hm(p["ts"]), game=p["game"], lg=p["lg"], pick=p["pick"], why=f"from Bet9ja {code}", ts=p["ts"],
                  odds=OD.get((p["eid"], p["mid"], p["spec"], p["oid"])), eid=p["eid"], mid=p["mid"], spec=p["spec"], oid=p["oid"],
                  k=f"{p['eid'].split(':')[-1]}|{p['mid']}|{p['spec']}|{p['oid']}") for p in sorted(legs, key=lambda p: p["ts"])])]
    n = len(T[0]["legs"]); total = n + len(miss) + started
    site = "Bet9ja" if to == "bet9ja" else "SportyBet"
    note.append(f"{n} of the {total} legs on {code} are on the new {site} code{' (every one)' if n == total else ''}, at {site}'s current prices." + (" Load it on bet9ja.com or the Bet9ja app." if to == "bet9ja" else ""))
    if started: note.append(f"{started} leg(s) had already started and were left out.")
    if miss: note.append("Left out: " + "; ".join(miss[:15]) + (f" and {len(miss) - 15} more." if len(miss) > 15 else "."))
    for r_ in T:
        ch = 1.0
        for l in r_["legs"]: ch *= min(.97, 1 / ((l["odds"] or 2) * 1.05))
        r_["chance"] = round(ch, 4)
    return dict(ok=True, kind=f"{code} converted to {'Bet9ja' if to == 'bet9ja' else 'SportyBet'}", req=req_, tickets=T, note=note, first=min(l["ts"] for l in T[0]["legs"]))

NOT_HERE = ("rebuild", "live", "bball", "bblive", "fbmix", "livemix", "pattern")
def build(req_):
    """a normal build on Bet9ja's own games – the builder's list and booking step point at Bet9ja for this one request only"""
    if req_.get("type") == "combine": return combine(req_)
    if req_.get("type") == "convert": return convert(req_)
    if req_.get("type") in NOT_HERE:
        return dict(ok=False, msg="Bet9ja works with the normal ticket types and Combine for now (not rebuild, live, basketball or pattern tickets).")
    G = games(time.time(), time.time() + 7 * 86400)
    if not G: return dict(ok=False, msg="Couldn't read Bet9ja's games just now – try again in a minute.")
    saved = (dict(P._GAMES), P.finish)
    try:
        P._GAMES.update(at=time.time(), hi=time.time() + 7 * 86400, list=G)
        P.finish = finish
        return P.main(req_)
    finally:
        P._GAMES.clear(); P._GAMES.update(saved[0]); P.finish = saved[1]
