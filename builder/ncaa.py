#!/usr/bin/env python3
"""College basketball (NCAA) team ratings (user, 12 Dec: "kenpom, barttorvik, evanmiya, haslametrics, teamrankings – check them out
if we can add to the builder").
- KenPom: Cloudflare "Just a moment" check – not read. Bart Torvik: refuses automated visitors (403). EvanMiya: needs a log-in.
- Haslametrics and TeamRankings: open. Both graded on this season's games (2 Nov - 11 Dec) against DraftKings' closing lines (ESPN):
  against the spread and on totals neither beat the line (Haslametrics 41-50% when it disagreed); on match winners both said the
  same thing – a big favourite (market 75%+) the rating backs by 12+ points won more than its price (Haslametrics 94.6% vs 92.6%,
  411 games; TeamRankings 96.2% vs 92.4%, 290), one the rating is less sure of won less (75.7-76.3% vs 81-82%, 152 each).
  TeamRankings by its projected margin for the market's favourite (70%+): under 10 points 73-74% vs 77-78%, 10-15 87.7% vs 85.5%,
  15-20 96.2% vs 92.4%, 20+ 120 of 120 vs 95.4%.
So a college winner pick needs TeamRankings' predictive rating to make it a 10+ point favourite; 15+ is noted as backing.
Haslametrics only publishes projections after a game, so it isn't used before one.
Ratings: TeamRankings "predictive" (points better than an average team), read once every 12 hours."""
import html, json, os, re, subprocess, time, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__)); CACHE = os.path.join(HERE, "cache", "bb"); os.makedirs(CACHE, exist_ok=True)
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36"
F = os.path.join(CACHE, "tr_ratings.json")
HOME = 3.2                       # home court, points
NEED, BACK = 10, 15
_R = {}

def ratings(fetch=False):
    """{team: rating}; fetch=False reads only the saved copy (never slows a build)"""
    if _R and time.time() - _R["at"] < 600: return _R["r"]
    try: saved = json.load(open(F))
    except Exception: saved = None
    if fetch and (not saved or time.time() - saved["at"] > 12 * 3600):
        x = subprocess.run(["curl", "-sL", "--compressed", "-m", "120", "-A", UA, "https://www.teamrankings.com/ncaa-basketball/ranking/predictive-by-other"],
                           capture_output=True, text=True, errors="ignore").stdout
        rows = re.findall(r'<td[^>]*>\s*\d+\s*</td>\s*<td[^>]*>.*?<a[^>]*>([^<]+)</a>.*?</td>\s*<td[^>]*>\s*(-?[\d.]+)\s*</td>', x, re.S)
        if len(rows) > 300:
            saved = dict(at=time.time(), r={html.unescape(t).strip(): float(v) for t, v in rows})
            tmp = F + ".tmp"; json.dump(saved, open(tmp, "w")); os.replace(tmp, F)
    r = (saved or {}).get("r") or {}
    _R.update(at=time.time(), r=r)
    return r

NAMES = json.load(open(os.path.join(HERE, "ncaa_names.json")))      # ESPN's 365 Division I names (school + nickname) -> TeamRankings name

def _norm(s):
    s = unicodedata.normalize("NFKD", html.unescape(s)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"['`\u00b4\u2019]", "", s)
    s = re.sub(r"\bst\.?\b|\bsaint\b", "state", s)
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", s).split())

_N = {_norm(k): v for k, v in NAMES.items()}
# SportyBet's own spellings of Division I teams (never women's teams such as "Tennessee Lady Volunteers", nor Division II colleges)
ALIAS = {"connecticut huskies": "UConn", "fiu panthers": "Florida Intl", "hawaii rainbow warriors": "Hawai'i", "iupui jaguars": "IU Indy",
         "illinois chicago flames": "Illinois Chicago", "liu sharks": "LIU", "louisiana lafayette ragin cajuns": "Louisiana",
         "louisiana monroe warhawks": "UL Monroe", "nebraska huskers": "Nebraska", "state marys gaels": "Saint Mary's", "state johns red storm": "St John's",
         "tulane green waves": "Tulane", "usc upstate spartans": "SC Upstate", "university at albany great danes": "Albany",
         "state thomas mn tommies": "St Thomas"}

def find(name, R=None):
    """TeamRankings name for a SportyBet name such as 'Syracuse Orange' – the whole name (school + nickname) must match a Division I
    team, so Division II colleges (Colorado State-Pueblo, Belmont Abbey ...) are never mistaken for Colorado State or Belmont"""
    n = _norm(name)
    if n in ALIAS: return ALIAS[n]
    return _N.get(n)

def margin(g):
    """TeamRankings' projected home margin for this game (home court included), None if either team isn't found"""
    R = ratings()
    h, a = find(g["h"], R), find(g["a"], R)
    return (R[h] - R[a] + HOME) if h and a else None

def check(g, leg):
    """(support, against) for a college match-winner leg (219 incl. overtime); other markets untouched (no edge found there)"""
    if leg["mid"] != "219" or "NCAA" not in g.get("lg", ""): return [], []
    m = margin(g)
    if m is None: return [], []
    me = m if leg["oid"] == "4" else -m
    side = g["h"] if leg["oid"] == "4" else g["a"]
    if me < NEED: return [], [f"TeamRankings: {side} only {me:+.0f} pts"]
    return ([f"TeamRankings: {side} by {me:.0f} pts"] if me >= BACK else []), []
