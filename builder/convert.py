#!/usr/bin/env python3
"""Convert a booking code from one bookmaker to another (user, 16 Dec: "code converter ... using same code of the original
booking"; then "livescorebet betway betpawa 1xbet msport football.com betking – add these").
Every site's code is read into one common shape – Sportradar match number (sr:match:N, which SportyBet, football.com, MSport
and Bet9ja all carry) plus SportyBet's market numbers (mid, specifier, outcome) – and booked on the other site at its own
current prices. A game the other site doesn't list, a pick it doesn't offer or a game that has started is left out and named.
Runs on the owner's Mac (b9mac.py) because Bet9ja only answers from Nigeria.
  SportyBet, football.com (same system as SportyBet), MSport (same market numbers; header operId: 2), Bet9ja (bet9ja.key/rev),
  BetKing (guests can book: coupon from its selection numbers, then Book/<guid>; games carry the Sportradar number),
  BetPawa (booking-number with its price numbers; games carry the Sportradar number as a widget).
  LiveScore Bet (betslipcodes on its gateway; games carry the Sportradar number as BET_RADAR media; codes are lowercase).
  Not added (bot blocking, not bypassed): Betway (error 520 on every automated request), 1xBet (Cloudflare "Just a moment" on its API)."""
import calendar, json, math, re, subprocess, time
from concurrent.futures import ThreadPoolExecutor
import phonebuild as P

OFF = {"bet9ja", "betking", "livescore"}      # 16 Dec (user): "remove all three for now" – they only answer a Nigerian connection, and conversions don't run on the Mac
NAMES = {"sportybet": "SportyBet", "football": "football.com", "msport": "MSport", "bet9ja": "Bet9ja", "betking": "BetKing", "betpawa": "BetPawa", "livescore": "LiveScore Bet"}

def _curl(url, body=None, headers=()):
    cmd = ["curl", "-s", "--compressed", "-m", "40", "-A", P.UA, "-H", "Accept: application/json", *[x for h in headers for x in ("-H", h)]]
    if body is not None: cmd += ["-X", "POST", "-H", "Content-Type: application/json", "--data", json.dumps(body)]
    try: return json.loads(subprocess.run(cmd + [url], capture_output=True, text=True).stdout)
    except Exception: return None

# ---------- SportyBet-style sites: SportyBet and football.com ----------
SPORTY = {"sportybet": "https://www.sportybet.com", "football": "https://www.football.com"}
def _sporty_load(site, code):
    for i in range(3):
        r = _curl(f"{SPORTY[site]}/api/ng/orders/share/{code}", headers=(f"Referer: {SPORTY[site]}/ng/",))
        if r and (r.get("data") or {}).get("outcomes"): break
        time.sleep(2)
    out = []
    for e in ((r or {}).get("data") or {}).get("outcomes") or []:
        m = e["markets"][0]; o = m["outcomes"][0]
        out.append(dict(eid=e["eventId"], mid=str(m["id"]), spec=m.get("specifier") or "", oid=str(o["id"]), ts=e["estimateStartTime"] / 1000,
                        pick=f"{m.get('desc') or m.get('name') or ''} – {o['desc']}".strip(" –"), game=f"{e['homeTeamName']} vs {e['awayTeamName']}",
                        lg=e["sport"]["category"]["name"] + " - " + e["sport"]["category"]["tournament"]["name"]))
    return out

def _sporty_book(site, legs):
    """(code, {(eid, mid, spec, oid): odds}) or (None, {})"""
    sel = [dict(eventId=p["eid"], marketId=p["mid"], specifier=p["spec"], outcomeId=p["oid"]) for p in legs]
    r = _curl(f"{SPORTY[site]}/api/ng/orders/share", {"selections": sel}, (f"Origin: {SPORTY[site]}", f"Referer: {SPORTY[site]}/ng/"))
    code = ((r or {}).get("data") or {}).get("shareCode")
    if not code: return None, {}
    time.sleep(1)
    return code, _sporty_odds(site, code)

def _sporty_odds(site, code):
    r = _curl(f"{SPORTY[site]}/api/ng/orders/share/{code}", headers=(f"Referer: {SPORTY[site]}/ng/",))
    O = {}
    for e in ((r or {}).get("data") or {}).get("outcomes") or []:
        m = e["markets"][0]; o = m["outcomes"][0]
        O[(e["eventId"], str(m["id"]), m.get("specifier") or "", str(o["id"]))] = float(o["odds"])
    return O

# ---------- MSport ----------
MS = "https://www.msport.com/api/ng"; MSH = ("operId: 2", "Referer: https://www.msport.com/ng/web")
def _ms_load(code):
    r = _curl(f"{MS}/orders/real-sports/order/share/{code}", headers=MSH)
    out = []
    for s in ((r or {}).get("data") or {}).get("bettableBetSlip") or []:
        e, m, o = s["event"], s["market"], s["outcome"]
        if e.get("sportId") != "sr:sport:1": continue
        out.append(dict(eid=e["eventId"], mid=str(m["id"]), spec=m.get("specifiers") or "", oid=str(o["id"]), ts=e["startTime"] / 1000,
                        pick=f"{m.get('description', '')} – {o.get('description', '')}".strip(" –"), game=f"{e['homeTeam']} vs {e['awayTeam']}",
                        lg=f"{e.get('category', '')} - {e.get('tournament', '')}", odds=float(o["odds"]) if o.get("odds") else None))
    return out

def _ms_book(legs):
    sel = [dict(eventId=p["eid"], marketId=p["mid"], specifier=p["spec"], outcomeId=p["oid"]) for p in legs]
    r = _curl(f"{MS}/orders/real-sports/order/share", {"selections": sel}, MSH)
    code = ((r or {}).get("data") or {}).get("shareCode")
    if not code: return None, {}
    time.sleep(1)
    return code, {(p["eid"], p["mid"], p["spec"], p["oid"]): p["odds"] for p in _ms_load(code)}

# ---------- Bet9ja ----------
def _b9_load(code):
    import bet9ja as B
    O = (B.req(f"/CouponAjax/GetBookABetCoupon?couponCode={code}") or {}).get("O") or {}
    rows = list(O.items())
    with ThreadPoolExecutor(6) as ex: EXT = dict(zip([v["E_ID"] for _, v in rows], ex.map(lambda r: B.event_full(r[1]["E_ID"])[1], rows)))
    out = []
    for sid, v in rows:
        k = sid.split("$", 1)[1]; m = B.rev(k); ext = EXT.get(v["E_ID"])
        pick = f"{v.get('M_NAME', '')} – {str(v.get('SGN', '')).strip()}" + (f" {sid.split('@', 1)[1].split('_')[0]}" if "@" in sid else "")
        d = dict(ts=calendar.timegm(time.strptime(v["STARTDATEUTC"], "%Y-%m-%dT%H:%M:%SZ")), game=v["E_NAME"].replace(" - ", " vs "), lg=v.get("GN") or "", pick=pick)
        if not ext: d["why_not"] = "Bet9ja-only game"
        elif not m: d["why_not"] = "a market only Bet9ja has"
        else: d.update(eid=f"sr:match:{ext}", mid=m[0], spec=m[1], oid=m[2])
        out.append(d)
    return out

def _b9_book(legs, miss):
    import bet9ja as B
    B.games(0, 9e9); EV = B._GL["ev"]
    cand = []
    for p in legs:
        k = B.key(p); ev = EV.get(p["eid"])
        if not ev: miss.append(f"{p['game']} (not on Bet9ja)"); continue
        if not k: miss.append(f"{p['game']}: {p['pick']} (no such market on Bet9ja)"); continue
        cand.append((p, ev, k))
    ids = list(dict.fromkeys(ev["ID"] for _, ev, _ in cand))
    with ThreadPoolExecutor(6) as ex: FULL = dict(zip(ids, ex.map(B.event_full, ids)))
    bl, keep = [], []
    for p, ev, k in cand:
        od = FULL[ev["ID"]][0].get(k)
        if not od or od <= 1.01: miss.append(f"{p['game']}: {p['pick']} (Bet9ja isn't offering it now)"); continue
        bl.append((ev, k, od)); keep.append(dict(p, odds=od))
    if not bl: return None, []
    code = B.book(bl); got = B.load(code) if code else {}
    if not code or len(got) != len(bl): return None, []
    return code, keep

# ---------- BetKing ----------
BK = "https://www.betking.com/api/sports/v1/bet"; BKF = "https://sportsapicdn-desktop.betking.com/api/feeds/prematch"
BKH = ("Origin: https://www.betking.com", "Referer: https://www.betking.com/sports/")
# SportyBet (mid, spec "total=" or "", oid) <-> BetKing (market type, line, selection name)
_BK = [("1", "", "1", 110, "1"), ("1", "", "2", 110, "X"), ("1", "", "3", 110, "2"),
       ("10", "", "9", 146, "1X"), ("10", "", "10", 146, "12"), ("10", "", "11", 146, "X2"),
       ("11", "", "4", 147, "1 DNB"), ("11", "", "5", 147, "2 DNB"), ("29", "", "74", 302, "GG"), ("29", "", "76", 302, "NG"),
       ("60", "", "1", 142, "1 HT"), ("60", "", "2", 142, "X HT"), ("60", "", "3", 142, "2 HT"),
       ("63", "", "9", 9588, "1X"), ("63", "", "10", 9588, "12"), ("63", "", "11", 9588, "X2"),
       ("75", "", "74", 9887, "Yes"), ("75", "", "76", 9887, "No"),
       ("105", "from=1|to=10", "2", 9892, "X"), ("900069", "minute=5", "2", 9891, "X")]
_BKT = {"18": 160, "68": 161, "90": 9280, "19": 10283, "20": 10284}                 # Over/Under lines (spec total=N)

def _bk_key(mid, spec, oid):
    if mid in _BKT and spec.startswith("total=") and oid in ("12", "13"): return _BKT[mid], spec[6:], "Over" if oid == "12" else "Under"
    for m, sp, o, t, n in _BK:
        if (m, sp, o) == (mid, spec, oid): return t, "", n
    return None

def _bk_rev(t, sv, name):
    for mid, tt in _BKT.items():
        if t == tt and name in ("Over", "Under") and sv: return mid, f"total={sv}", "12" if name == "Over" else "13"
    for m, sp, o, tt, n in _BK:
        if (tt, n) == (t, name): return m, sp, o
    return None

def _bk_sv(x):
    """a BetKing line as "2.5" (feeds give 2.5, loaded codes "line=2.5"); "" for none"""
    m = re.search(r"-?[\d.]+", str(x or ""))
    try: return "%g" % float(m.group(0)) if m and float(m.group(0)) else ""
    except Exception: return ""

def _bk_sr(item):
    """the Sportradar match number of a BetKing game, from its own game page (a loaded code's ProviderEventId is another
    provider's number for many bigger games)"""
    r = _curl(f"{BKF}/event/en/0/{item}/0") or {}
    def walk(x):
        if isinstance(x, dict):
            if str(x.get("ItemID")) == str(item) and x.get("ExtProvIDItem"): return x["ExtProvIDItem"]
            for v in x.values():
                y = walk(v) if isinstance(v, (dict, list)) else None
                if y: return y
        elif isinstance(x, list):
            for v in x:
                y = walk(v)
                if y: return y
    return walk(r)

def _bk_load(code):
    r = _curl(f"{BK}/Booked/{code}/en", headers=BKH)
    O = [o for o in ((r or {}).get("BookedCoupon") or {}).get("Odds") or [] if o.get("IDSport") in (1, None)]
    with ThreadPoolExecutor(6) as ex: SR = dict(zip([o["MatchId"] for o in O], ex.map(lambda o: _bk_sr(o["MatchId"]), O)))
    out = []
    for o in O:
        o["ProviderEventId"] = SR.get(o["MatchId"])
        ts = calendar.timegm(time.strptime(o["EventDate"][:19], "%Y-%m-%dT%H:%M:%S")) - int(o["EventDate"][19:22] or 0) * 3600
        m = _bk_rev(o["MarketTypeId"], _bk_sv(o.get("SpecialValue")), re.sub(r"\s*\([^)]*\)$", "", o["SelectionName"]))   # "Over (0.50)" -> "Over"
        d = dict(ts=ts, game=o["MatchName"].replace(" - ", " vs "), lg=f"{o.get('EventName', '')} - {o.get('TournamentName', '')}",
                 pick=f"{o.get('MarketName', '')} – {o['SelectionName']}", odds=o.get("OddValue"))
        if not o.get("ProviderEventId"): d["why_not"] = "BetKing-only game"
        elif not m: d["why_not"] = "a market the converter can't match yet"
        else: d.update(eid=f"sr:match:{o['ProviderEventId']}", mid=m[0], spec=m[1], oid=m[2])
        out.append(d)
    return out

_BKD = {}
def _bk_ids(days):
    """{sr:match:N: BetKing game number} for the given dates (BetKing's daily lists, kept 30 minutes)"""
    def day(d):
        if d in _BKD and time.time() - _BKD[d][0] < 1800: return _BKD[d][1]
        M, skip = {}, 0
        while skip < 2000:
            r = _curl(f"{BKF}/GetPagedEvents/en/{d}/531/0/1/{skip}/50") or {}
            items = [it for am in r.get("AreaMatches") or [] for it in am.get("Items") or []]
            M.update({f"sr:match:{it['ExtProvIDItem']}": it["ItemID"] for it in items if it.get("ExtProvIDItem")})
            skip += 50
            if skip >= r.get("TotalNoOfItems", 0) or not items: break
        _BKD[d] = (time.time(), M); return M
    with ThreadPoolExecutor(4) as ex: return {k: v for M in ex.map(day, days) for k, v in M.items()}

def _bk_markets(item):
    """{(type, line, selection name): (selection number, odds)} for one BetKing game"""
    r = _curl(f"{BKF}/event/en/0/{item}/0") or {}
    out = {}
    def walk(x):
        if isinstance(x, dict):
            for oc in x.get("OddsCollection") or []:
                t = oc["OddsType"]["OddsTypeID"]; sv = _bk_sv(oc.get("SpecialBetValue"))
                for m in oc.get("MatchOdds") or []:
                    o = m.get("Outcome") or {}
                    if o.get("OddOutcome") and o.get("ScheduleStatus", 0) == 0: out.setdefault((t, sv, m["OddAttribute"]["OddName"]), (m["MatchOddsID"], o["OddOutcome"]))
            for v in x.values():
                if isinstance(v, (dict, list)): walk(v)
        elif isinstance(x, list):
            for v in x: walk(v)
    walk(r); return out

def _bk_book(legs, miss):
    import datetime as dt, uuid
    days = sorted({dt.datetime.fromtimestamp(p["ts"], dt.timezone(dt.timedelta(hours=1))).date().isoformat() for p in legs})
    ids = _bk_ids(days)
    need = list(dict.fromkeys(ids[p["eid"]] for p in legs if p["eid"] in ids))
    with ThreadPoolExecutor(6) as ex: MK = dict(zip(need, ex.map(_bk_markets, need)))
    sel, keep = [], []
    for p in legs:
        k = _bk_key(p["mid"], p["spec"], p["oid"])
        if p["eid"] not in ids: miss.append(f"{p['game']} (not on BetKing)"); continue
        if not k: miss.append(f"{p['game']}: {p['pick']} (no such market on BetKing)"); continue
        x = MK[ids[p["eid"]]].get(k)
        if not x: miss.append(f"{p['game']}: {p['pick']} (BetKing isn't offering it now)"); continue
        sel.append(x[0]); keep.append(dict(p, odds=x[1]))
    if not sel: return None, []
    q = "&".join(f"selectionIds%5B{i}%5D={s_}" for i, s_ in enumerate(sel))
    c = _curl(f"{BK}/AddSelections/en?{q}", {}, BKH) or {}
    if not c.get("BetCoupon"): return None, []
    r = _curl(f"{BK}/Book/{uuid.uuid4()}", c["BetCoupon"], BKH) or {}
    code = r.get("BookedCouponCode")
    if not code: return None, []
    got = {o["SelectionId"]: o.get("OddValue") for o in ((_curl(f"{BK}/Booked/{code}/en", headers=BKH) or {}).get("BookedCoupon") or {}).get("Odds") or []}
    if len(got) != len(sel): return None, []
    return code, [dict(p, odds=got.get(s_) or p["odds"]) for p, s_ in zip(keep, sel)]

# ---------- BetPawa ----------
BP = "https://www.betpawa.ng/api/sportsbook"; BPH = ("x-pawa-brand: betpawa-nigeria", "x-pawa-language: en", "Origin: https://www.betpawa.ng")
_BP = [("1", "", "1", "3743", "1"), ("1", "", "2", "3743", "X"), ("1", "", "3", "3743", "2"),
       ("10", "", "9", "4693", "1X"), ("10", "", "10", "4693", "12"), ("10", "", "11", "4693", "X2"),
       ("11", "", "4", "4703", "1"), ("11", "", "5", "4703", "2"), ("29", "", "74", "3795", "Yes"), ("29", "", "76", "3795", "No"),
       ("60", "", "1", "3668", "1"), ("60", "", "2", "3668", "X"), ("60", "", "3", "3668", "2"),
       ("63", "", "9", "4673", "1X"), ("63", "", "10", "4673", "12"), ("63", "", "11", "4673", "X2"),
       ("75", "", "74", "3789", "Yes"), ("75", "", "76", "3789", "No")]
_BPT = {"18": "5000", "68": "4958", "90": "4976", "19": "5006", "20": "5003"}

def _bp_key(mid, spec, oid):
    if mid in _BPT and spec.startswith("total=") and oid in ("12", "13"): return _BPT[mid], "%g" % float(spec[6:]), "Over" if oid == "12" else "Under"
    for m, sp, o, t, n in _BP:
        if (m, sp, o) == (mid, spec, oid): return t, "", n
    return None

def _bp_rev(t, hc, name):
    for mid, tt in _BPT.items():
        if t == tt and name in ("Over", "Under") and hc: return mid, f"total={hc}", "12" if name == "Over" else "13"
    for m, sp, o, tt, n in _BP:
        if (tt, n) == (t, name): return m, sp, o
    return None

def _bp_hc(x):
    try: return "%g" % float(x) if x not in (None, "") else ""
    except Exception: return ""

def _bp_event(eid):
    return _curl(f"{BP}/v4/events/{eid}", headers=BPH) or {}

def _bp_sr(e):
    return next((f"sr:match:{w['id']}" for w in e.get("widgets") or [] if w.get("type") == "SPORTRADAR"), None)

def _bp_load(code):
    r = _curl(f"{BP}/v3/booking-number/{code}", headers=BPH) or {}
    items = [it for it in r.get("items") or [] if (it.get("eventInfo", {}).get("category") or {}).get("id") == "2"]
    with ThreadPoolExecutor(6) as ex: SR = dict(zip([it["eventInfo"]["id"] for it in items], ex.map(lambda it: _bp_sr(_bp_event(it["eventInfo"]["id"])), items)))
    out = []
    for it in items:
        ev = it["eventInfo"]; sel = it["selections"][0]; mk, si = sel["market"], sel["selectionInfo"]
        P_ = {p["position"]: p["name"] for p in ev.get("participants") or []}
        ts = calendar.timegm(time.strptime(ev["startTime"][:19], "%Y-%m-%dT%H:%M:%S"))
        m = _bp_rev(mk["typeId"], _bp_hc(si.get("handicap")), si["name"])
        d = dict(ts=ts, game=f"{P_.get(1, '')} vs {P_.get(2, '')}", lg=f"{(ev.get('region') or {}).get('name', '')} - {(ev.get('competition') or {}).get('name', '')}",
                 pick=f"{mk.get('displayName') or mk.get('name', '')} – {si.get('displayName') or si['name']}" + (f" {si['handicap']}" if si.get("handicap") else ""), odds=(it.get("odds") or {}).get("price"))
        sr = SR.get(ev["id"])
        if not sr: d["why_not"] = "BetPawa-only game"
        elif not m: d["why_not"] = "a market the converter can't match yet"
        else: d.update(eid=sr, mid=m[0], spec=m[1], oid=m[2])
        out.append(d)
    return out

_BPL = {"at": 0, "map": {}}
def _bp_ids(until):
    """{sr:match:N: BetPawa event id} for upcoming football up to `until` (kept 30 minutes)"""
    import urllib.parse
    if time.time() - _BPL["at"] < 1800 and _BPL.get("until", 0) >= until: return _BPL["map"]
    M, skip = {}, 0
    while skip < 6000:
        q = urllib.parse.quote(json.dumps({"queries": [{"query": {"eventType": "UPCOMING", "categories": ["2"], "zones": {}, "hasOdds": True}, "view": {"marketTypes": ["3743"]}, "skip": skip, "take": 100}]}))
        r = _curl(f"{BP}/v4/events/lists/by-queries?q={q}", headers=BPH) or {}
        R = ((r.get("responses") or [{}])[0]).get("responses") or []
        for e in R:
            sr = _bp_sr(e)
            if sr: M[sr] = e["id"]
        skip += 100
        if len(R) < 100 or (R and R[-1]["startTime"][:19] > time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(until))): break
    _BPL.update(at=time.time(), map=M, until=until); return M

def _bp_book(legs, miss):
    ids = _bp_ids(max(p["ts"] for p in legs) + 3600)
    need = list(dict.fromkeys(ids[p["eid"]] for p in legs if p["eid"] in ids))
    with ThreadPoolExecutor(6) as ex: EV = dict(zip(need, ex.map(_bp_event, need)))
    sel, keep = [], []
    for p in legs:
        k = _bp_key(p["mid"], p["spec"], p["oid"])
        if p["eid"] not in ids: miss.append(f"{p['game']} (not on BetPawa)"); continue
        if not k: miss.append(f"{p['game']}: {p['pick']} (no such market on BetPawa)"); continue
        x = next(((pr["id"], pr["odds"]) for m in EV[ids[p["eid"]]].get("markets") or [] if m["marketType"]["id"] == k[0]
                  for r in m["row"] for pr in r["prices"] if pr["name"] == k[2] and _bp_hc(pr.get("handicap")) == k[1] and not pr.get("suspended")), None)
        if not x: miss.append(f"{p['game']}: {p['pick']} (BetPawa isn't offering it now)"); continue
        sel.append(x[0]); keep.append(dict(p, odds=x[1]))
    if not sel: return None, []
    r = _curl(f"{BP}/v3/booking-number", {"selections": {"selections": [{"type": "COMBO", "selections": [int(x) for x in sel]}]}}, BPH) or {}
    code = r.get("code")
    if not code: return None, []
    got = {s_: (it.get("odds") or {}).get("price") for it in (_curl(f"{BP}/v3/booking-number/{code}", headers=BPH) or {}).get("items") or [] for s_ in (it.get("odds") or {}).get("selections") or []}
    if len(got) != len(sel): return None, []
    return code, [dict(p, odds=got.get(s_) or p["odds"]) for p, s_ in zip(keep, sel)]

# ---------- LiveScore Bet ----------
LS = "https://gateway-ng.livescorebet.com/sportsbook/gateway"
LSH = ("client-app-version: 2.75.5266", "client-os-version: default", "client-language: en", "client-id: web", "Client-Device-Type: desktop",
       "Origin: https://www.livescorebet.com")

def _ls_get(path):
    import uuid
    return _curl(f"{LS}{path}{'&' if '?' in path else '?'}lang=en-ng", headers=LSH + (f"request-id: {uuid.uuid4()}",))

def _ls_sel(m, x, h, a):
    """a LiveScore Bet market + selection -> SportyBet (mid, spec, oid), or None"""
    n, k = m.get("name", ""), x.get("outcomeType")
    three = {"HOME": "1", "TIE": "2", "AWAY": "3"}; dc = {"1X": "9", "12": "10", "X2": "11"}; yn = {"YES": "74", "NO": "76"}
    if n == "Full Time" and k in three: return "1", "", three[k]
    if n == "Half Time" and k in three: return "60", "", three[k]
    if n == "Double Chance" and k in dc: return "10", "", dc[k]
    if n == "Double Chance - 1st Half" and k in dc: return "63", "", dc[k]
    if n == "Draw No Bet" and k in ("HOME", "AWAY"): return "11", "", "4" if k == "HOME" else "5"
    if n == "Both Teams To Score" and k in yn: return "29", "", yn[k]
    if n == "Both Teams To Score - 1st Half" and k in yn: return "75", "", yn[k]
    mm = re.fullmatch(r"(Over|Under) ([\d.]+)", x.get("name", ""))
    if mm and k in ("OVER", "UNDER"):
        mid = {"Total Goals": "18", "Total Goals - 1st Half": "68", "Total Goals - 2nd Half": "90", f"Total Goals by {h}": "19", f"Total Goals by {a}": "20"}.get(n)
        if mid: return mid, "total=%g" % float(mm.group(2)), "12" if k == "OVER" else "13"
    return None

def _ls_event(eid):
    d = _ls_get(f"/v1/view/event?eventid={eid}") or {}
    def walk(x):
        if isinstance(x, dict):
            if x.get("id") == eid and "markets" in x: return x
            for v in x.values():
                y = walk(v) if isinstance(v, (dict, list)) else None
                if y: return y
        elif isinstance(x, list):
            for v in x:
                y = walk(v)
                if y: return y
    return walk(d) or {}

def _ls_info(e):
    """(sr:match:N or None, home, away, kick-off, league) of a LiveScore Bet event"""
    sr = next((f"sr:match:{m['eventId']}" for m in e.get("media") or [] if m.get("provider") == "BET_RADAR"), None)
    P_ = {p.get("venueRole"): p["name"] for p in e.get("participants") or []}
    ts = calendar.timegm(time.strptime(e["startTime"], "%Y-%m-%d %H:%M:%S")) if e.get("startTime") else 0
    lg = next((c["name"] for c in e.get("categories") or [] if c.get("type") == "Competition"), "")
    return sr, P_.get("Home", ""), P_.get("Away", ""), ts, lg

def _ls_load(code):
    r = _ls_get(f"/v2/betslipcodes/{code}") or {}
    S = [x for b in (r.get("data") or {}).get("betSlips") or [] for x in b.get("selections") or []]
    ids = list(dict.fromkeys(x["eventId"] for x in S))
    with ThreadPoolExecutor(6) as ex: EV = dict(zip(ids, ex.map(_ls_event, ids)))
    out = []
    for x in S:
        e = EV.get(x["eventId"]) or {}
        if not e: continue
        sr, h, a, ts, lg = _ls_info(e)
        hit = next(((m, y) for m in e.get("markets") or [] for y in m.get("selections") or [] if y["id"] == x["selectionId"]), None)
        if not hit: continue
        m, y = hit; k = _ls_sel(m, y, h, a)
        d = dict(ts=ts, game=f"{h} vs {a}", lg=lg, pick=f"{m['name']} – {y['name']}", odds=y.get("odds"))
        if not sr: d["why_not"] = "LiveScore Bet-only game"
        elif not k: d["why_not"] = "a market the converter can't match yet"
        else: d.update(eid=sr, mid=k[0], spec=k[1], oid=k[2])
        out.append(d)
    return out

_LSL = {"at": 0, "map": {}}
def _ls_ids():
    """{sr:match:N: LiveScore Bet event id} for every football game it lists (kept 30 minutes)"""
    if time.time() - _LSL["at"] < 1800 and _LSL["map"]: return _LSL["map"]
    d = _ls_get("/v3/view/events/matches?interval=ALL&categoryid=SBTC1_1") or {}
    M = {}
    def walk(x):
        if isinstance(x, dict):
            if str(x.get("id", "")).startswith("SBTE") and x.get("state") == "NOTSTARTED":
                sr = _ls_info(x)[0]
                if sr: M[sr] = x["id"]
            for v in x.values():
                if isinstance(v, (dict, list)): walk(v)
        elif isinstance(x, list):
            for v in x: walk(v)
    walk(d)
    if M: _LSL.update(at=time.time(), map=M)
    return M

def _ls_book(legs, miss):
    import uuid
    ids = _ls_ids()
    need = list(dict.fromkeys(ids[p["eid"]] for p in legs if p["eid"] in ids))
    with ThreadPoolExecutor(6) as ex: EV = dict(zip(need, ex.map(_ls_event, need)))
    sel, keep = [], []
    for p in legs:
        if p["eid"] not in ids: miss.append(f"{p['game']} (not on LiveScore Bet)"); continue
        e = EV[ids[p["eid"]]]; _, h, a, _, _ = _ls_info(e)
        x = next(((y["id"], y.get("odds")) for m in e.get("markets") or [] for y in m.get("selections") or []
                  if not y.get("suspended") and _ls_sel(m, y, h, a) == (p["mid"], p["spec"], p["oid"])), None)
        if not x: miss.append(f"{p['game']}: {p['pick']} (LiveScore Bet isn't offering it now)"); continue
        sel.append((x[0], ids[p["eid"]])); keep.append(dict(p, odds=x[1]))
    if not sel: return None, []
    r = _curl(f"{LS}/v2/betslipcodes/generate?lang=en-ng", {"betSlips": [{"type": "MULTIPLE", "selections": [{"selectionId": s_} for s_, _ in sel]}]},
              LSH + (f"request-id: {uuid.uuid4()}",)) or {}
    code = (r.get("data") or {}).get("betslipCode")
    if not code: return None, []
    got = [x["selectionId"] for b in ((_ls_get(f"/v2/betslipcodes/{code}") or {}).get("data") or {}).get("betSlips") or [] for x in b.get("selections") or []]
    if len(got) != len(sel): return None, []
    return code, keep

# ---------- the conversion ----------
def load(site, code):
    return _b9_load(code) if site == "bet9ja" else _bk_load(code) if site == "betking" else _bp_load(code) if site == "betpawa" else _ls_load(code) if site == "livescore" else _ms_load(code) if site == "msport" else _sporty_load(site, code)

def book(site, legs, miss):
    """book legs on site; a pick the site won't take is found (each tried on its own) and left out. -> (code, legs with odds)"""
    if site == "bet9ja": return _b9_book(legs, miss)
    if site == "betking": return _bk_book(legs, miss)
    if site == "betpawa": return _bp_book(legs, miss)
    if site == "livescore": return _ls_book(legs, miss)
    one = (lambda L: _ms_book(L)) if site == "msport" else (lambda L: _sporty_book(site, L))
    code, O = one(legs)
    if not code or len(O) != len(legs):
        with ThreadPoolExecutor(6) as ex: ok = list(ex.map(lambda p: bool(one([p])[0]), legs))
        miss += [f"{p['game']}: {p['pick']} ({NAMES[site]} isn't offering it)" for p, y in zip(legs, ok) if not y]
        legs = [p for p, y in zip(legs, ok) if y]
        if not legs: return None, []
        code, O = one(legs)
        if not code: return None, []
    return code, [dict(p, odds=O.get((p["eid"], p["mid"], p["spec"], p["oid"]))) for p in legs]

def convert(req):
    src = req.get("from") if req.get("from") in NAMES else "sportybet"
    code = re.sub(r"[^A-Za-z0-9]", "", str(req.get("code", "")))
    code = code.lower() if src == "livescore" else code.upper()                   # LiveScore Bet codes are lowercase
    to = req.get("to") if req.get("to") in NAMES else "bet9ja"
    if src == to: return dict(ok=False, msg="Pick two different bookmakers.")
    if {src, to} & OFF: return dict(ok=False, msg="Bet9ja, BetKing and LiveScore Bet have been taken out of the converter for now – pick SportyBet, football.com, MSport or BetPawa.")
    if len(code) < 5: return dict(ok=False, msg="Enter the booking code.")
    L = load(src, code)
    if not L: return dict(ok=False, msg=f"Could not load {code} from {NAMES[src]} (check it is a {NAMES[src]} code).")
    now = time.time(); miss = []; started = sum(1 for p in L if p["ts"] <= now + 60)
    legs = []
    for p in L:
        if p["ts"] <= now + 60: continue
        if p.get("why_not"): miss.append(f"{p['game']}: {p['pick']} ({p['why_not']})"); continue
        legs.append(p)
    new, got = book(to, sorted(legs, key=lambda p: p["ts"]), miss) if legs else (None, [])
    if not new: return dict(ok=False, msg=f"None of the games on {code} could be put on {NAMES[to]}." + (" Left out: " + "; ".join(miss[:12]) if miss else ""))
    out = []
    for p in got:
        l = dict(t=P.hm(p["ts"]), game=p["game"], lg=p["lg"], pick=p["pick"], odds=p.get("odds"), why=f"from {NAMES[src]} {code}", ts=p["ts"],
                 eid=p["eid"], mid=p["mid"], spec=p["spec"], oid=p["oid"], k=f"{p['eid'].split(':')[-1]}|{p['mid']}|{p['spec']}|{p['oid']}")
        out.append(l)
    T = dict(code=new, odds=round(math.prod(l["odds"] or 1 for l in out), 2), legs=out)
    if to != "sportybet": T["book"] = NAMES[to]
    ch = 1.0
    for l in out: ch *= min(.97, 1 / ((l["odds"] or 2) * 1.05))
    T["chance"] = round(ch, 4)
    n, total = len(out), len(L)
    note = [f"{n} of the {total} legs on {code} are on the new {NAMES[to]} code{' (every one)' if n == total else ''}, at {NAMES[to]}'s current prices."]
    if started: note.append(f"{started} leg(s) had already started and were left out.")
    if miss: note.append("Left out: " + "; ".join(miss[:15]) + (f" and {len(miss) - 15} more." if len(miss) > 15 else "."))
    return dict(ok=True, kind=f"{code} converted from {NAMES[src]} to {NAMES[to]}", req=req, tickets=[T], note=note, first=min(l["ts"] for l in out))
