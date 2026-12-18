"""Who a request is for. Every person who opens build.html picks a name once; the page then sends their id ("u") with
every request. Each person's tickets, rollover and notifications are kept apart under builder/users/<id>/.
The site owner's codes also go to the main results tracker and to the owner's private ntfy topic (NTFY_TOPIC)."""
import json, os, re, time
HERE = os.path.dirname(os.path.abspath(__file__))
USERS = os.path.join(HERE, "users"); os.makedirs(USERS, exist_ok=True)
OWNER = "owner-j7k2"          # the site owner's personal id (link: build.html?u=owner-j7k2)

def resolve(u):
    """a safe user id; requests without one (old pages) belong to the owner"""
    u = re.sub(r"[^a-z0-9-]", "", str(u or "").lower())[:40]
    return u if len(u) >= 3 else OWNER

def folder(uid):
    d = os.path.join(USERS, uid); os.makedirs(d, exist_ok=True); return d

def paths(uid):
    d = folder(uid)
    return dict(builds=os.path.join(d, "builds.json"), roll=os.path.join(d, "rollover.json"), profile=os.path.join(d, "profile.json"),
                topic=os.environ.get("NTFY_TOPIC", "") if uid == OWNER else "",      # only the owner gets ntfy; everyone else sees codes on the site
                track=uid == OWNER, page=f"https://sportybet.awelebienichi.workers.dev/build.html?u={uid}")

def remember(uid, name):
    p = paths(uid)["profile"]
    try: prof = json.load(open(p))
    except Exception: prof = {"created": int(time.time())}
    if name: prof["name"] = str(name)[:40]
    if uid == OWNER: prof["owner"] = True
    prof["last"] = int(time.time())
    json.dump(prof, open(p, "w"))

def all_users():
    return [d for d in sorted(os.listdir(USERS)) if os.path.isdir(os.path.join(USERS, d))]

def _res30(uid):
    """this person's settled tickets in the last 30 days: [won, lost] (for the owner's dashboard)"""
    try: T = json.load(open(os.path.join(folder(uid), "results.json")))["tickets"]
    except Exception: return [0, 0]
    T = [t for t in T if t.get("at", 0) > time.time() - 30 * 86400]
    return [sum(t.get("status") == "won" for t in T), sum(t.get("status") == "lost" for t in T)]

def write_index():
    """users/index.json: who uses the builder (names, last visit, ticket count) for the owner's All users view"""
    out = []
    for uid in all_users():
        P = paths(uid)
        try: prof = json.load(open(P["profile"]))
        except Exception: prof = {}
        try: n = len(json.load(open(P["builds"])))
        except Exception: n = 0
        wk = [m for m in prof.get("moves", []) if time.time() - m["at"] < 7 * 86400]
        out.append(dict(u=uid, name=prof.get("name", uid), last=prof.get("last", 0), builds=n, owner=bool(prof.get("owner")), suspended=bool(prof.get("suspended")),
                        phone=bool(prof.get("device")), moves=len(wk), waiting=bool(prof.get("pending")),
                        sub=sub_status(uid, prof)[0], sub_until=int(sub_status(uid, prof)[1]),
                        inv=[{k: v.get(k) for k in ("id", "plan", "naira", "status", "at", "expires", "method", "txid", "usdt", "net")} for v in invoices(uid) if v["status"] in ("pending", "claimed")],
                        paid=[dict(at=x["at"], naira=x["naira"]) for x in prof.get("payments", []) if x.get("naira")],
                        created=int(prof.get("created", 0)), res30=_res30(uid)))
    json.dump(sorted(out, key=lambda x: -x["last"]), open(os.path.join(USERS, "index.json"), "w"))

import hashlib
def is_admin(key):
    """the owner's admin key (only its salted fingerprint is stored in the public repo)"""
    try: want = json.load(open(os.path.join(HERE, "admin.json")))["sha256"]
    except Exception: return False
    return bool(key) and hashlib.sha256(("sportybet-admin:" + str(key)).encode()).hexdigest() == want

import hmac
_SEEN = set()
def signed_ok(req):
    """owner actions are signed on the owner's phone: sig = HMAC-SHA256(owner key, "ts|type|target|u"), valid 10 minutes, once.
    The key itself never travels (requests go through a public channel); the cloud knows it from the ADMIN_KEY secret."""
    key = os.environ.get("ADMIN_KEY", "")
    try: ts = int(req.get("ts", 0))
    except Exception: return False
    sig = str(req.get("sig", ""))
    if not key or not sig or abs(time.time() - ts / 1000) > 600 or sig in _SEEN: return False
    msg = f"{ts}|{req.get('type', '')}|{req.get('target', '')}|{req.get('u', '')}"
    ok = hmac.compare_digest(hmac.new(key.encode(), msg.encode(), "sha256").hexdigest(), sig)
    if ok: _SEEN.add(sig)
    return ok

def profile(uid):
    try: return json.load(open(paths(uid)["profile"]))
    except Exception: return {}

def suspended(uid): return bool(profile(uid).get("suspended"))

def set_suspended(uid, on):
    p = paths(uid)["profile"]; prof = profile(uid)
    prof["suspended"] = bool(on); prof["suspended_at"] = int(time.time()) if on else None
    json.dump(prof, open(p, "w"))

# 15 Dec (user): "give me access to remove or add markets from my own page – it will affect users' pages".
# users/hidden.json lists ticket types the owner has hidden ("type:<football type>", "bbkind:<basketball type>"); every page
# drops them from its lists and any request for one is refused (old pages, saved forms).
HIDDEN = os.path.join(USERS, "hidden.json")
KEY = re.compile(r"(type|bbkind|blkind|feat):[a-z0-9_]{1,30}")      # feat: whole basketball features (16 Dec)

def hidden():
    try: return list(json.load(open(HIDDEN)))
    except Exception: return []

def set_hidden(key, on):
    if not KEY.fullmatch(key): return False
    H = [k for k in hidden() if k != key] + ([key] if on else [])
    json.dump(sorted(H), open(HIDDEN, "w")); return True

def hidden_msg(req):
    """why this request can't be built (a ticket type the owner has removed), else None"""
    H = set(hidden()); t = str(req.get("type", ""))
    ks = {"bball": ["feat:bbticket", "bbkind:" + str(req.get("kind", ""))], "bblive": ["feat:bblive", "blkind:" + str(req.get("kind", ""))],
          "fbmix": ["feat:fbmix", "type:" + str(req.get("fb_type", "")), "bbkind:" + str(req.get("bb_kind", ""))], "livemix": ["feat:livemix"], "pattern": ["feat:pattern"], "markets": ["type:" + str(req["mk"])] if req.get("mk") else ["feat:markets"] if len(req.get("markets") or []) != 1 else ["type:mk_" + str(req["markets"][0])], "convert": ["feat:convert"]}.get(t, ["type:" + t])
    if any(k in H for k in ks): return "This ticket type has been removed from the builder – please pick another type."
    return None

# ---------- one account, one phone (16 Dec, user: "what I'm not okay with is different users building on the same account") ----------
# Every request from a person's page is signed by a key that lives only in that phone's browser (devsig.py). The account
# belongs to one phone at a time: profile.json keeps that phone's public key ("device"). A request from any other phone is
# refused. Moving to a new phone needs the old phone's approval (it types the new phone's code), at most MOVES_PER_DAY a day;
# a phone unused for STALE_DAYS can be replaced without approval; the site owner can reset an account's phone.
STALE_DAYS, MOVES_PER_DAY = 7, 2
_DSEEN = set()

def unwrap(msg):
    """a page message -> request. Signed messages are {"sp": request text, "sg": signature}; the request carries the phone's
    public key ("pk"). Sets req["_dev"] to the phone's id when the signature checks out (fresh, not replayed)."""
    if not (isinstance(msg, dict) and "sp" in msg and "sg" in msg): return msg
    try: req = json.loads(msg["sp"])
    except Exception: return {}
    import devsig
    try: fresh = abs(time.time() - int(req.get("ts", 0)) / 1000) < 600
    except Exception: fresh = False
    if fresh and msg["sg"] not in _DSEEN and devsig.verify(str(req.get("pk", "")), msg["sp"], str(msg["sg"])):
        _DSEEN.add(msg["sg"]); req["_dev"] = devsig.device_id(req["pk"])
    return req

def _save_prof(uid, prof): json.dump(prof, open(paths(uid)["profile"], "w"))

def device_gate(uid, req):
    """None when this phone may act for the account; otherwise why not (shown to the person)"""
    dev = req.get("_dev")
    if not dev: return "The builder was updated – please reload this page and try again."
    prof = profile(uid); d = prof.get("device"); now = int(time.time())
    if not d or (now - d.get("seen", 0)) > STALE_DAYS * 86400:                  # first phone, or the old one unused for a week
        if d: prof.setdefault("moves", []).append(dict(at=now, how="unused phone replaced"))
        prof["device"] = dict(id=dev, pk=req["pk"], at=now, seen=now); prof.pop("pending", None)
        _save_prof(uid, prof); return None
    if d["id"] == dev:
        d["seen"] = now
        if req.get("type") == "device_move": return _move(uid, prof, str(req.get("code", "")))
        _save_prof(uid, prof); return None
    prof["pending"] = dict(id=dev, pk=req["pk"], at=now); _save_prof(uid, prof)    # the new phone waits for the old one's approval
    return "This account is being used on another phone. To move it here, open the builder on that phone and use 'Move to a new phone' with the code shown on this page."

def _move(uid, prof, code):
    code = re.sub(r"[^0-9a-f]", "", code.lower()); p = prof.get("pending"); now = int(time.time())
    if len(code) < 8 or not p or not p["id"].startswith(code) or now - p["at"] > 1800:
        _save_prof(uid, prof); return "That code doesn't match a phone waiting for this account – open the builder on the new phone first and type the code it shows."
    recent = [m for m in prof.get("moves", []) if now - m["at"] < 86400 and m.get("how") == "moved"]
    if len(recent) >= MOVES_PER_DAY:
        _save_prof(uid, prof); return f"This account has already moved phones {MOVES_PER_DAY} times today – try again tomorrow or ask the site owner."
    prof["device"] = dict(id=p["id"], pk=p["pk"], at=now, seen=now); prof.pop("pending", None)
    prof.setdefault("moves", []).append(dict(at=now, how="moved")); prof["moves"] = prof["moves"][-30:]
    _save_prof(uid, prof); return "MOVED"

def reset_device(uid):
    """site owner: the next phone to open the account becomes its phone"""
    prof = profile(uid); prof.pop("device", None); prof.pop("pending", None)
    prof.setdefault("moves", []).append(dict(at=int(time.time()), how="reset by owner")); _save_prof(uid, prof)

# ---------- subscriptions (17 Dec, user: "3 days free, then 2 weeks ₦5,000, one month ₦10,000") ----------
# Free trial: 3 days from sign-up (profile "created"). After that a person needs "paid_until" in the future. Until Paystack is
# set up, the site owner adds time by hand from the Users tab after being paid (admin action add_sub). The owner never pays.
# 18 Dec (user: "a feature to modify my subscription fees"): prices, lengths and the trial come from users/plans.json, which the
# owner edits on the dashboard (admin action set_plans); these are only the defaults
PLANS_FILE = os.path.join(USERS, "plans.json")
DEFAULT_PLANS = dict(trial_days=3, plans=[dict(id="2w", name="2 weeks", days=14, naira=5000), dict(id="1m", name="1 month", days=30, naira=10000)])

def plan_cfg():
    try:
        c = json.load(open(PLANS_FILE))
        if c.get("plans"): return c
    except Exception: pass
    return DEFAULT_PLANS

def plans():
    """{plan id: (days, naira, name)}"""
    return {p["id"]: (int(p["days"]), int(p["naira"]), p["name"]) for p in plan_cfg()["plans"]}

def plans_text():
    """e.g. '2 weeks ₦5,000 or 1 month ₦10,000'"""
    L = [f"{n} ₦{naira:,}" for d, naira, n in plans().values()]
    return " or ".join([", ".join(L[:-1]), L[-1]]) if len(L) > 1 else L[0]

def set_plans(text):
    """owner: new prices – trial 0-30 days, 1-4 plans of 1-365 days at ₦100-₦10,000,000; anything odd is refused"""
    try:
        c = json.loads(text); trial = int(c["trial_days"]); out, seen = [], set()
        if not 0 <= trial <= 30 or not 1 <= len(c["plans"]) <= 4: return False
        for p in c["plans"]:
            pid = re.sub(r"[^a-z0-9]", "", str(p["id"]).lower())[:6]; name = str(p["name"]).strip()[:24]; days = int(p["days"]); naira = int(p["naira"])
            if not pid or pid in seen or not name or not 1 <= days <= 365 or not 100 <= naira <= 10_000_000: return False
            seen.add(pid); out.append(dict(id=pid, name=name, days=days, naira=naira))
    except Exception: return False
    json.dump(dict(trial_days=trial, plans=out, at=int(time.time())), open(PLANS_FILE, "w")); return True
PAYINFO = os.path.join(USERS, "payinfo.json")

def sub_status(uid, prof=None):
    """("owner" | "paid" | "trial" | "ended", until timestamp)"""
    prof = prof if prof is not None else profile(uid)
    if uid == OWNER or prof.get("owner"): return "owner", 0
    if prof.get("lifetime"): return "lifetime", 0                                   # 18 Dec: family and friends, set by the owner
    now = time.time(); paid = prof.get("paid_until", 0); trial = prof.get("created", 0) + int(plan_cfg().get("trial_days", 3)) * 86400
    if paid > now: return "paid", paid
    if trial > now: return "trial", trial
    return "ended", max(paid, trial)

def add_sub(uid, plan):
    """owner: add a plan's days (on top of any time still left)"""
    if plan not in plans(): return False
    prof = profile(uid); now = int(time.time()); days, naira, name = plans()[plan]
    prof["paid_until"] = max(now, prof.get("paid_until", 0)) + days * 86400
    prof.setdefault("payments", []).append(dict(at=now, plan=plan, naira=naira, how="added by owner"))
    _save_prof(uid, prof); return True

def set_payinfo(text):
    json.dump(dict(text=str(text)[:600], at=int(time.time())), open(PAYINFO, "w"))

SUB_FREE = ("hello", "device_hello", "device_move", "skip_reset", "reset_results", "clear_builds", "rollover_stop", "invoice_new", "invoice_claim")   # always allowed
def sub_gate(uid, req):
    """None when this person may build; otherwise why not"""
    if req.get("type") in SUB_FREE: return None
    st, _ = sub_status(uid)
    if st != "ended": return None
    return f"Your free trial has ended. Subscribe to keep building: {plans_text()} – see 'Your plan' at the top of your page."

# ---------- invoices (18 Dec, user: "use the invoice method, no payment gateway"; open for 24 hours) ----------
# A person taps a plan -> an invoice (INV-YYMM-NNNN) with the owner's payment details; they pay by transfer with the invoice
# number as narration and tap "I've paid"; the owner checks the bank alert and taps Confirm paid -> the plan's days are added.
# users/<id>/invoices.json (newest first). A pending invoice expires after INV_HOURS; one the person says is paid waits for the owner.
INV_HOURS = 24
SEQ = os.path.join(USERS, "inv_seq.json")

def _inv_path(uid): return os.path.join(folder(uid), "invoices.json")
def invoices(uid):
    try: L = json.load(open(_inv_path(uid)))
    except Exception: return []
    now = time.time()
    for v in L:
        if v["status"] == "pending" and now > v["expires"]: v["status"] = "expired"
    return L
def _save_inv(uid, L): json.dump(L[:50], open(_inv_path(uid), "w"), indent=0)

def new_invoice(uid, plan):
    """the person's open invoice for this plan, or a new one"""
    if plan not in plans(): return None
    L = invoices(uid)
    for v in L:
        if v["plan"] == plan and v["status"] in ("pending", "claimed"): return v
    try: seq = json.load(open(SEQ)).get("n", 0) + 1
    except Exception: seq = 1
    json.dump(dict(n=seq), open(SEQ, "w"))
    now = int(time.time()); days, naira, name = plans()[plan]
    v = dict(id=f"INV-{time.strftime('%y%m', time.gmtime(now))}-{seq:04d}", plan=plan, item=f"Ticket Builder – {name}", naira=naira, days=days,
             name=profile(uid).get("name", uid), at=now, expires=now + INV_HOURS * 3600, status="pending")
    c = crypto_cfg()
    if c.get("enabled"): v.update(usdt=usdt_for(naira), net=c["network"], addr=c["address"])                # 18 Dec: USDT option
    _save_inv(uid, [v] + L); return v

def claim_invoice(uid, inv, txid=None):
    """the person says they have paid (by bank, or USDT with its TXID): it now waits for the owner or the chain check (no longer expires)"""
    L = invoices(uid)
    for v in L:
        if v["id"] == inv and v["status"] == "pending":
            if txid:
                txid = str(txid).strip()
                if not v.get("net") or not re.fullmatch(NETS[v["net"]][1], txid) or txid.lower() in _used(): return "bad_txid"
                v["method"], v["txid"] = "usdt", txid
            else: v["method"] = "bank"
            v["status"] = "claimed"; v["claimed_at"] = int(time.time()); _save_inv(uid, L); return v
    return None

def settle_invoice(uid, inv, paid):
    """owner: Confirm paid (adds the plan's days) or Cancel"""
    L = invoices(uid)
    for v in L:
        if v["id"] == inv and v["status"] in ("pending", "claimed", "expired"):
            if paid:
                prof = profile(uid); now = int(time.time())
                prof["paid_until"] = max(now, prof.get("paid_until", 0)) + v["days"] * 86400
                prof.setdefault("payments", []).append(dict(at=now, plan=v["plan"], naira=v["naira"], how="invoice " + v["id"])); _save_prof(uid, prof)
                v["status"] = "paid"; v["paid_at"] = now; v["until"] = prof["paid_until"]
            else: v["status"] = "cancelled"
            _save_inv(uid, L); return v
    return None

def gift(uid, plan):
    """owner: free time (family, friends) – not counted as money. plan: a plan id, or "14d" / "30d" (days, whatever the prices are)"""
    m = re.fullmatch(r"(\d{1,3})d", str(plan))
    days = int(m.group(1)) if m else plans()[plan][0] if plan in plans() else 0
    if not 1 <= days <= 365: return False
    prof = profile(uid); now = int(time.time())
    prof["paid_until"] = max(now, prof.get("paid_until", 0)) + days * 86400
    prof.setdefault("payments", []).append(dict(at=now, plan=plan, naira=0, how="gift")); _save_prof(uid, prof); return True

def set_lifetime(uid, on):
    """owner: lifetime access on / off for one person"""
    prof = profile(uid); prof["lifetime"] = bool(on); prof["lifetime_at"] = int(time.time())
    prof.setdefault("payments", []).append(dict(at=int(time.time()), plan="lifetime" if on else "lifetime-off", naira=0, how="owner"))
    _save_prof(uid, prof)

# ---------- USDT payments (18 Dec, user: "integrate crypto USDT as another means of payment") ----------
# The owner sets a wallet (TRC20 / BEP20 / ERC20) and a rate (₦ per USDT) on the dashboard; each new invoice then also shows the
# USDT amount. The person pays and gives the transaction ID (TXID) with "I've paid". On TRC20 the builder checks the Tron chain
# itself (TronGrid, no key): USDT, to the owner's wallet, at least the invoice amount, sent after the invoice was made, TXID never
# used before – then the plan switches on by itself. BEP20 / ERC20 wait for the owner's Confirm paid (explorer link on the dashboard).
import math
CRYPTO_FILE = os.path.join(USERS, "crypto.json"); USED_TX = os.path.join(USERS, "used_txids.json")
USDT_TRC20 = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
NETS = {"TRC20": (r"T[1-9A-HJ-NP-Za-km-z]{33}", r"[0-9a-fA-F]{64}"), "BEP20": (r"0x[0-9a-fA-F]{40}", r"0x[0-9a-fA-F]{64}"), "ERC20": (r"0x[0-9a-fA-F]{40}", r"0x[0-9a-fA-F]{64}")}

def crypto_cfg():
    try: return json.load(open(CRYPTO_FILE))
    except Exception: return dict(enabled=False)

def set_crypto(text):
    """owner: USDT on/off, network, wallet address, ₦ per USDT – anything that doesn't look right is refused"""
    try:
        c = json.loads(text); on = bool(c.get("enabled")); net = str(c.get("network", "TRC20")).upper(); addr = str(c.get("address", "")).strip(); rate = float(c.get("rate", 0))
        if net not in NETS: return False
        if on and (not re.fullmatch(NETS[net][0], addr) or not 100 <= rate <= 100000): return False
    except Exception: return False
    json.dump(dict(enabled=on, network=net, address=addr, rate=rate, at=int(time.time())), open(CRYPTO_FILE, "w")); return True

def usdt_for(naira):
    c = crypto_cfg()
    return math.ceil(naira / c["rate"] * 100) / 100 if c.get("enabled") and c.get("rate") else None

def _used():
    try: return set(json.load(open(USED_TX)))
    except Exception: return set()

def verify_usdt():
    """TRC20 invoices someone says they paid with a TXID: confirm them from the Tron chain. -> [(uid, invoice), ...] confirmed now"""
    import subprocess
    c = crypto_cfg(); done = []
    if not c.get("enabled") or c.get("network") != "TRC20": return done
    todo = [(uid, v) for uid in all_users() for v in invoices(uid) if v["status"] == "claimed" and v.get("txid") and v.get("net") == "TRC20"
            and not v.get("checked_out") and time.time() - v.get("claimed_at", 0) < 6 * 3600]
    if not todo: return done
    r = subprocess.run(["curl", "-s", "-m", "30", f"https://api.trongrid.io/v1/accounts/{c['address']}/transactions/trc20?only_to=true&limit=200&contract_address={USDT_TRC20}"], capture_output=True, text=True).stdout
    try: T = {t["transaction_id"].lower(): t for t in json.loads(r).get("data", [])}
    except Exception: return done
    used = _used()
    for uid, v in todo:
        t = T.get(v["txid"].lower())
        if not t or v["txid"].lower() in used: continue
        ok = (t.get("to") == c["address"] and (t.get("token_info") or {}).get("address") == USDT_TRC20 and int(t.get("value", 0)) / 1e6 + 1e-9 >= float(v.get("usdt") or 1e9)
              and t.get("block_timestamp", 0) / 1000 >= v["at"] - 600)
        if not ok: continue
        used.add(v["txid"].lower()); json.dump(sorted(used), open(USED_TX, "w"))
        s = settle_invoice(uid, v["id"], True)
        if s: s["via"] = "TRC20 auto"; done.append((uid, s))
    return done
