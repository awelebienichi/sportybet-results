#!/usr/bin/env python3
"""Convert a booking code from one bookmaker to another (user, 16 Dec: "code converter ... using same code of the original
booking"; then "livescorebet betway betpawa 1xbet msport football.com betking – add these").
Every site's code is read into one common shape – Sportradar match number (sr:match:N, which SportyBet, football.com, MSport
and Bet9ja all carry) plus SportyBet's market numbers (mid, specifier, outcome) – and booked on the other site at its own
current prices. A game the other site doesn't list, a pick it doesn't offer or a game that has started is left out and named.
Runs on the owner's Mac (b9mac.py) because Bet9ja only answers from Nigeria.
  SportyBet, football.com (same system as SportyBet), MSport (same market numbers; header operId: 2), Bet9ja (bet9ja.key/rev)."""
import calendar, json, math, re, subprocess, time
from concurrent.futures import ThreadPoolExecutor
import phonebuild as P

NAMES = {"sportybet": "SportyBet", "football": "football.com", "msport": "MSport", "bet9ja": "Bet9ja"}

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

# ---------- the conversion ----------
def load(site, code):
    return _b9_load(code) if site == "bet9ja" else _ms_load(code) if site == "msport" else _sporty_load(site, code)

def book(site, legs, miss):
    """book legs on site; a pick the site won't take is found (each tried on its own) and left out. -> (code, legs with odds)"""
    if site == "bet9ja": return _b9_book(legs, miss)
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
    code = re.sub(r"[^A-Za-z0-9]", "", str(req.get("code", ""))).upper()
    src = req.get("from") if req.get("from") in NAMES else "sportybet"
    to = req.get("to") if req.get("to") in NAMES else "bet9ja"
    if src == to: return dict(ok=False, msg="Pick two different bookmakers.")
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
