#!/usr/bin/env python3
"""More stats for the phone builder: FotMob (league table, goals for/against, form), dailyfootballpredictions (a % per
market) and Vitibet (win/draw/loss % and a predicted score). check(leg) says which of them back a leg and whether any
clearly goes against it. Day lists are warmed in the background by listen.py; FotMob match details and tables are
fetched per shortlisted game and kept a few hours."""
import json, os, re, subprocess, time, html, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import scores
HERE = os.path.dirname(os.path.abspath(__file__)); CACHE = os.path.join(HERE, "cache", "src"); os.makedirs(CACHE, exist_ok=True)
UA = scores.UA; LAGOS = dt.timezone(dt.timedelta(hours=1))

def _curl(url, hdr=(), t=40):
    for i in range(3):
        r = subprocess.run(["curl", "-s", "-L", "--compressed", "-m", str(t), "-A", UA, *sum([["-H", h] for h in hdr], []), url], capture_output=True, text=True, errors="ignore")
        if r.stdout: return r.stdout
        time.sleep(2)
    return ""

def _cached(name, hours, fn):
    f = os.path.join(CACHE, name)
    if os.path.exists(f) and time.time() - os.path.getmtime(f) < hours * 3600:
        try: return json.load(open(f))
        except Exception: pass
    v = fn()
    if v:
        tmp = f"{f}.{os.getpid()}.tmp"
        try: json.dump(v, open(tmp, "w")); os.replace(tmp, f)
        except OSError: pass
    return v

def _days(ts_list):
    return sorted({dt.datetime.fromtimestamp(t, LAGOS).date().isoformat() for t in ts_list})

# ---------------- FotMob ----------------
# 10 Dec: FotMob's data API (api/data/matches, matchDetails) now refuses anything but its own site (401 – 0 games since 7 Dec).
# Its public league pages still carry everything the checks use – fixtures, the table and, in 39 leagues, an xG table (Opta) –
# so each league's page is read instead (fotmob_leagues.json: the 224 leagues with fixtures, from a scan of FotMob's league ids).
# The warm-up reads every league every 6 hours, gently; a build only uses what is saved.
FM_LEAGUES = json.load(open(os.path.join(HERE, "fotmob_leagues.json"))); _FML = {}

def fm_league(lid, fetch=True):
    """fixtures (8 days back to 8 ahead), table and xG table of one FotMob league, from its public page (kept 6 hours)"""
    f = os.path.join(CACHE, f"fm_lg_{lid}.json")
    if not fetch:                                                   # during a build: the saved page, held in memory 10 minutes
        hit = _FML.get(lid)
        if hit and time.time() - hit[0] < 600: return hit[1]
        try: v = json.load(open(f))
        except Exception: v = None
        _FML[lid] = (time.time(), v); return v
    def get():
        x = _curl(f"https://www.fotmob.com/leagues/{lid}/fixtures")
        m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', x, re.S)
        if not m: return None
        try: pp = json.loads(m.group(1))["props"]["pageProps"]
        except Exception: return None
        now = time.time(); fx = []
        for g in (pp.get("fixtures") or {}).get("allMatches") or []:
            try: t = dt.datetime.fromisoformat(g["status"]["utcTime"].replace("Z", "+00:00")).timestamp()
            except Exception: continue
            if abs(t - now) <= 8 * 86400 and not g["status"].get("cancelled"):
                fx.append(dict(id=g["id"], h=g["home"]["name"], a=g["away"]["name"], hid=str(g["home"]["id"]), aid=str(g["away"]["id"]), t=t, lg=lid))
        tab, xg = {}, {}
        for tb in pp.get("table") or []:
            T = (tb.get("data") or {}).get("table") or {}
            for i, r in enumerate(T.get("all") or []):
                try:
                    gf, ga = (int(v) for v in r["scoresStr"].split("-"))
                    tab[str(r["id"])] = dict(pos=r.get("idx") or i + 1, id=str(r["id"]), name=r["name"], pts=r["pts"], w=r["wins"], d=r["draws"], l=r["losses"], gf=gf, ga=ga)
                except Exception: pass
            for r in T.get("xg") or []:
                try: xg[str(r["id"])] = dict(xg=float(r["xg"]), xga=float(r["xgConceded"]), pl=int(r["played"]), xpts=float(r.get("xPoints") or 0))
                except Exception: pass
        return dict(fx=fx, tab=tab, xg=xg, n=len(tab))
    return _cached(f"fm_lg_{lid}.json", 6, get)

def fm_day(day, fetch=False):
    """every FotMob game on a day (Lagos time) from the saved league pages"""
    out = []
    for L in FM_LEAGUES:
        d = fm_league(L["id"], fetch)
        for r in (d or {}).get("fx", []):
            if dt.datetime.fromtimestamp(r["t"], LAGOS).date().isoformat() == day: out.append(r)
    return out

def fm_info(leg):
    """table positions, goals and (where FotMob has it) season xG for this game, from today's home side's point of view"""
    h, a = leg["game"].split(" vs ", 1); best = None
    for r in fm_day(dt.datetime.fromtimestamp(leg["ts"], LAGOS).date().isoformat()):
        if abs(r["t"] - leg["ts"]) > 50 * 60: continue
        s1, s2 = scores.sim(h, r["h"]), scores.sim(a, r["a"]); s = min(s1, s2)
        if s < .72 and max(s1, s2) >= .9 and abs(r["t"] - leg["ts"]) <= 600: s = .73
        if s >= .72 and (best is None or s > best[0]): best = (s, r)
    if not best: return None
    r = best[1]; d = fm_league(r["lg"], False) or {}; out = {}
    T = d.get("tab") or {}
    th, ta = T.get(r["hid"]), T.get(r["aid"])
    if th and ta and min(th["w"] + th["d"] + th["l"], ta["w"] + ta["d"] + ta["l"]) >= 4:
        ph = th["w"] + th["d"] + th["l"]; pa = ta["w"] + ta["d"] + ta["l"]
        out.update(n=len(T), pos_h=th["pos"], pos_a=ta["pos"], ppg_h=th["pts"] / ph, ppg_a=ta["pts"] / pa,
                   gpg_h=(th["gf"] + th["ga"]) / ph, gpg_a=(ta["gf"] + ta["ga"]) / pa, gf_h=th["gf"] / ph, gf_a=ta["gf"] / pa)
    X = d.get("xg") or {}
    xh, xa = X.get(r["hid"]), X.get(r["aid"])
    if xh and xa and min(xh["pl"], xa["pl"]) >= 6:                  # Opta xG a game: for, against
        out.update(xgf_h=xh["xg"] / xh["pl"], xga_h=xh["xga"] / xh["pl"], xgf_a=xa["xg"] / xa["pl"], xga_a=xa["xga"] / xa["pl"])
    return out

def fm_warm():
    """read every league page (3 at a time); returns how many leagues answered"""
    with ThreadPoolExecutor(3) as ex: R = list(ex.map(lambda L: fm_league(L["id"]), FM_LEAGUES))
    return sum(1 for r in R if r)

# ---------------- dailyfootballpredictions ----------------
def dfp_day(day):
    def get():
        n = dt.datetime.now(dt.timezone(dt.timedelta(hours=3)))            # the site's key is Istanbul time to the quarter hour
        api = f"{n.hour:02d}{n.minute // 15 * 15:02d}"
        try: d = json.loads(_curl(f"https://apiv1.dailyfootballpredictions.com/v1/match/list?d={day}&api={api}&gmt=1&lang=en",
                                  ("Origin: https://www.dailyfootballpredictions.com", "Referer: https://www.dailyfootballpredictions.com/")))
        except Exception: return []
        rows = []
        for m in d.get("data") or []:
            pc = {o["prefix"]: o.get("percentage") for g in m.get("odds") or [] for o in g["odds"] if o.get("percentage") is not None}
            if pc: rows.append(dict(h=m["teamHome"]["name"], a=m["teamAway"]["name"], t=m["unixTime"], pc=pc))
        return rows
    return _cached(f"dfp_{day}.json", 3, get) or []

def _match_rows(leg, rows, tkey="t"):
    h, a = leg["game"].split(" vs ", 1); best = None
    for r in rows:
        if abs(r[tkey] - leg["ts"]) > 75 * 60: continue
        s1, s2 = scores.sim(h, r["h"]), scores.sim(a, r["a"]); s = min(s1, s2)
        if s < .72 and max(s1, s2) >= .9 and abs(r[tkey] - leg["ts"]) <= 900: s = .73
        if s >= .72 and (best is None or s > best[0]): best = (s, r)
    return best[1] if best else None

# ---------------- Zulubet ----------------
def zb_day(day):
    """Zulubet's 1X2 percentages for a day's games. Tested on 1,093 finished games (1-14 Nov 2026): its percentages were honest
    (said 60-70% -> 67%, 80%+ -> 88%), and when it was 10+ points more confident than the odds it was right 65% vs 53% implied;
    when both it and the odds said 60%+, 82% came true vs 73% implied. When it was LESS confident than the odds, the odds were
    still right – so it only ever backs a leg, never blocks one."""
    def get():
        d = dt.date.fromisoformat(day)
        x = _curl(f"http://www.zulubet.com/tips-{d:%d-%m-%Y}.html")
        x = re.sub(r"<script.*?</script>|<style.*?</style>", "", x, flags=re.S)
        x = re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", "|", x))); x = re.sub(r"(\|\s*)+", "|", x)
        out = []
        for m in re.finditer(r"\|(\d\d)-(\d\d), (\d\d):(\d\d)\|([^|]{2,60}?) - ([^|]{2,60}?)\|1: (\d+)%\|X: (\d+)%\|2: (\d+)%", x):
            dd, mo, hh, mm, h, a, p1, px, p2 = m.groups()
            try: t = dt.datetime(d.year, int(mo), int(dd), int(hh), int(mm), tzinfo=LAGOS).timestamp()   # Central European time = Lagos time in winter
            except ValueError: continue
            out.append(dict(h=h.strip(), a=a.strip(), t=t, p1=int(p1), px=int(px), p2=int(p2)))
        return out
    return _cached(f"zb_{day}.json", 3, get) or []

# ---------------- Vitibet ----------------
def vb_day(day):
    def get():
        x = _curl(f"https://www.vitibet.com/index.php?clanek=quicktips&sekce=fotbal&lang=en&date={day}")
        x = re.sub(r"<script.*?</script>|<style.*?</style>", "", x, flags=re.S)
        x = re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", "|", x))); x = re.sub(r"(\|\s*)+", "|", x)
        out = []
        for m in re.finditer(r"\|(\d\d):(\d\d)\|([^|]{2,60})\|([^|]{2,60})\|INDEX\|([+-]?[\d.]+)\|1\|(\d+)%\|X\|(\d+)%\|2\|(\d+)%\|Tip\|(\d+)-(\d+)\|", x):
            hh, mm, h, a, idx, p1, px, p2, sh, sa = m.groups()
            d0 = dt.datetime.fromisoformat(day).replace(tzinfo=LAGOS)          # Vitibet times are Central European = Lagos time in winter
            t = d0.replace(hour=int(hh), minute=int(mm)).timestamp()
            out.append(dict(h=h.strip(), a=a.strip(), t=t, p1=int(p1), px=int(px), p2=int(p2), sh=int(sh), sa=int(sa), idx=float(idx)))
        return out
    return _cached(f"vb_{day}.json", 3, get) or []

def warm(ts_list):
    days = _days(ts_list)[:4]
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(dfp_day, days)); list(ex.map(vb_day, days)); list(ex.map(zb_day, days))
    fm_warm()
    return {d: (len(fm_day(d)), len(dfp_day(d)), len(vb_day(d)), len(zb_day(d))) for d in days}

# ---------------- verdict for one leg ----------------
def check(leg):
    """(list of supporting notes, list of notes that go against it). Only full-time result and goal markets are judged."""
    mid, oid, spec = leg["mid"], leg["oid"], leg.get("spec") or ""
    ln = float(spec.split("=")[1]) if spec.startswith("total=") else None
    day = dt.datetime.fromtimestamp(leg["ts"], LAGOS).date().isoformat()
    sup, bad = [], []
    side = "h" if (mid in ("1", "60200") and oid == "1") else "a" if (mid in ("1", "60200") and oid == "3") else None
    if mid == "10": side = {"9": "h", "11": "a"}.get(oid)                 # double chance leaning to a side
    over = None
    if mid == "18" and ln is not None: over = oid == "12"
    if mid == "450001" and oid == "25": over, ln = True, 1.5
    if mid == "29": over, ln = (oid == "74"), None
    try: F = fm_info(leg)
    except Exception: F = None
    if F and "pos_h" in F:
        n = F["n"]; ph, pa = F["pos_h"], F["pos_a"]
        if side:
            mine, theirs = (ph, pa) if side == "h" else (pa, ph); my_ppg, their_ppg = (F["ppg_h"], F["ppg_a"]) if side == "h" else (F["ppg_a"], F["ppg_h"])
            if mid == "10":                                               # double chance: only "clearly the weaker side" is against it
                if mine - theirs >= max(6, n // 3) and their_ppg - my_ppg >= .7: bad.append(f"FotMob table: {mine}{_th(mine)} vs {theirs}{_th(theirs)}")
            elif theirs - mine >= 3 and my_ppg >= their_ppg: sup.append(f"FotMob: {mine}{_th(mine)} vs {theirs}{_th(theirs)} of {n}")
            elif mine - theirs >= 3 and their_ppg > my_ppg: bad.append(f"FotMob table: {mine}{_th(mine)} vs {theirs}{_th(theirs)}")
        if over is not None and mid != "29":
            g = (F["gpg_h"] + F["gpg_a"]) / 2
            if over and ln is not None:
                if g >= ln + 0.9: sup.append(f"FotMob: {g:.1f} goals a game")
                elif g <= ln - 0.2: bad.append(f"FotMob: only {g:.1f} goals a game")
            elif not over and ln is not None:
                if g <= ln - 0.6: sup.append(f"FotMob: {g:.1f} goals a game")
                elif g >= ln + 0.4: bad.append(f"FotMob: {g:.1f} goals a game")
        if mid == "29" and min(F.get("gf_h", 0), F.get("gf_a", 0)) >= 1.3 and over: sup.append("FotMob: both score 1.3+ a game")
    if F and "xgf_h" in F and over is not None:                     # FotMob's Opta xG (39 leagues): backing only, like Zulubet
        xg = (F["xgf_h"] + F["xga_a"] + F["xgf_a"] + F["xga_h"]) / 2      # each side's chances made and allowed, both games' views
        if mid == "29" and over:
            if min((F["xgf_h"] + F["xga_a"]) / 2, (F["xgf_a"] + F["xga_h"]) / 2) >= 1.3: sup.append(f"FotMob xG: both sides ~1.3+ a game")
        elif ln is not None and over and xg >= ln + .6: sup.append(f"FotMob xG {xg:.1f} a game")
        elif ln is not None and not over and xg <= ln - .6: sup.append(f"FotMob xG {xg:.1f} a game")
    try: D = _match_rows(leg, dfp_day(day))
    except Exception: D = None
    if D:
        pc = D["pc"]; key = None
        if side and mid in ("1", "60200"): key = "ms1" if side == "h" else "ms2"
        if mid == "10": key = {"9": "ct_1x", "11": "ct_x2", "10": "ct_12"}.get(oid)
        if mid == "29": key = "kg_var" if oid == "74" else "kg_yok"
        if mid == "18" and ln is not None:
            suf = {0.5: "_05", 1.5: "_15", 2.5: "", 3.5: "_35", 4.5: "_45", 5.5: "_55"}.get(ln)
            if suf is not None: key = ("ust" if oid == "12" else "alt") + suf
        if mid == "450001" and oid == "25": key = "ust_15"
        v = pc.get(key) if key else None
        if v is not None:
            if v >= 65: sup.append(f"DFP {v:.0f}%")
            elif v <= 35: bad.append(f"DFP only {v:.0f}%")
    try: V = _match_rows(leg, vb_day(day))
    except Exception: V = None
    if V:
        if side and mid in ("1", "60200"):
            mine, theirs = (V["p1"], V["p2"]) if side == "h" else (V["p2"], V["p1"])
            if mine >= 55: sup.append(f"Vitibet {mine}%")
            elif theirs > mine + 10: bad.append(f"Vitibet favours the other side ({theirs}%)")
        if mid == "10":
            other = V["p2"] if oid == "9" else V["p1"] if oid == "11" else None
            if other is not None and other >= 60: bad.append(f"Vitibet: other side {other}%")
        if over is not None and mid in ("18", "450001") and ln is not None:
            tot = V["sh"] + V["sa"]
            if over and tot > ln + 0.5: sup.append(f"Vitibet tip {V['sh']}-{V['sa']}")
            if over and ln >= 2.5 and tot <= 1: bad.append(f"Vitibet tip {V['sh']}-{V['sa']}")
            if not over and tot < ln - 0.5: sup.append(f"Vitibet tip {V['sh']}-{V['sa']}")
            if not over and tot >= ln + 1.5: bad.append(f"Vitibet tip {V['sh']}-{V['sa']}")
    try: Z = _match_rows(leg, zb_day(day))
    except Exception: Z = None
    if Z:                                                                   # Zulubet: backing only (see zb_day)
        if side and mid in ("1", "60200"):
            mine = Z["p1"] if side == "h" else Z["p2"]
            if mine >= 60: sup.append(f"Zulubet {mine}%")
        if mid == "10":
            dc = {"9": Z["p1"] + Z["px"], "11": Z["px"] + Z["p2"], "10": Z["p1"] + Z["p2"]}.get(oid)
            if dc is not None and dc >= 80: sup.append(f"Zulubet {dc}%")
    return sup, bad

def _th(n): return "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
