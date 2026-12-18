#!/usr/bin/env python3
"""Ticket requests sent from build.html arrive on ntfy topic REQ_TOPIC. For each one: build it with phonebuild.py,
add the codes to the tracker, record them in builds.json and push the result to the user's phone (ntfy NTFY_TOPIC).
listen.py calls handle() the moment a request arrives; running this file directly handles whatever is waiting once."""
import json, os, re, subprocess, sys, time, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__)); SITE = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import phonebuild
REQ = os.environ.get("REQ_TOPIC", "sportyreq-8b4fc11513"); OUT = os.environ.get("NTFY_TOPIC", "")
B9 = os.environ.get("B9_TOPIC", "")      # the owner's Mac listens here for Bet9ja requests (private, a GitHub secret)
STATE = os.path.join(HERE, "state.json"); BUILDS = os.path.join(HERE, "builds.json")
LAGOS = dt.timezone(dt.timedelta(hours=1))

import users
def set_skip(uid, req, builds):
    """'Skip games from my earlier builds' (req.fresh): phonebuild.AVOID = the games of EVERY build since the person's last Reset
    (up to the last 15 pulls), so pull after pull keeps giving new games until they press Reset; games that have kicked off no longer
    count. Rollover and live builds don't count. OFF unless asked (user, 17 Nov – skipping games cut how many games the builder can use).
    Used by the cloud listener and, for Bet9ja, by b9mac.py (13 Dec: Bet9ja requests went to the Mac before this ran, so the box did
    nothing there). Bet9ja and SportyBet legs share Sportradar ids (sr:match:...), so either book's earlier games are skipped."""
    phonebuild.AVOID["eids"], phonebuild.AVOID["hit"] = set(), set()
    if not req.get("fresh") or req.get("type") in ("live", "bblive", "livemix", "rebuild", "combine"): return
    def _rq(b):
        r = b.get("req") or {}
        if isinstance(r, str):
            try: import ast; r = ast.literal_eval(r)
            except Exception: r = {}
        return r
    since = users.profile(uid).get("skip_from", 0)
    pulls = [b for b in builds if b.get("ok") and (b.get("at") or 0) >= since and str(_rq(b).get("type", "")) not in ("rollover", "live", "bblive", "livemix")][:15]
    phonebuild.AVOID["eids"] = {l.get("eid") for b in pulls for t in (b.get("tickets") or []) for l in t.get("legs") or []
                                if isinstance(l, dict) and float(l.get("ts") or 0) > time.time()}

def notify(title, body, prio="high", tags="soccer", topic=None, click=None):
    topic = topic or OUT
    if not topic: print("NOTIFY", title, body); return
    subprocess.run(["curl", "-s", "-m", "20", "-H", "Title: " + title, "-H", "Priority: " + prio, "-H", "Tags: " + tags,
                    "-H", "Click: " + (click or "https://sportybet.awelebienichi.workers.dev/build.html"), "-d", body[:3900], "https://ntfy.sh/" + topic], capture_output=True)
def notifier(uid):
    """notify() bound to one person's own topic and page"""
    P = users.paths(uid)
    if not P["topic"]: return lambda *a, **k: None                       # not the owner: no notifications at all
    return lambda title, body, prio="high", tags="soccer": notify(title, body, prio, tags, P["topic"], P["page"])

def load_state(): return json.load(open(STATE)) if os.path.exists(STATE) else {"since": "3h", "done": []}

def waiting(state):
    raw = subprocess.run(["curl", "-s", "-m", "30", f"https://ntfy.sh/{REQ}/json?poll=1&since={state['since']}"], capture_output=True, text=True).stdout
    msgs = []
    for l in raw.splitlines():
        try: m = json.loads(l)
        except Exception: continue
        if m.get("event") == "message" and m["id"] not in state["done"]: msgs.append(m)
    return msgs

def handle(msgs, state):
    for m in msgs:
        state["done"] = (state["done"] + [m["id"]])[-200:]; state["since"] = m["id"]
        try: req = users.unwrap(json.loads(m.get("message", "{}")))                 # phone-signed requests (16 Dec)
        except Exception: continue
        if time.time() - m.get("time", time.time()) > 3 * 3600: continue        # stale request
        uid = users.resolve(req.get("u")); P = users.paths(uid); say = notifier(uid)
        if req.get("type") == "admin":                                          # owner tools: suspend / restore a person
            if not users.signed_ok(req): continue                               # not signed with the owner key: ignored
            if req.get("action") in ("hide", "show"):                            # owner's Ticket types list: hide / bring back a type for everyone
                if users.set_hidden(str(req.get("target", "")), req["action"] == "hide"): print("ticket type", req["action"], req["target"], flush=True)
                continue
            if req.get("action") == "lifetime":                                   # owner: lifetime access on / off (target "uid|on" / "uid|off")
                who, _, onoff = str(req.get("target", "")).partition("|"); who = users.resolve(who)
                if who != users.OWNER: users.set_lifetime(who, onoff == "on"); users.write_index()
                continue
            if req.get("action") in ("add_sub", "gift"):                          # owner: free time (target "uid|plan"); not counted as money
                who, _, plan = str(req.get("target", "")).partition("|"); who = users.resolve(who)
                if who != users.OWNER and users.gift(who, plan): users.write_index()
                continue
            if req.get("action") in ("invoice_paid", "invoice_cancel"):          # owner: Confirm paid / Cancel (target "uid|INV-...")
                who, _, inv = str(req.get("target", "")).partition("|"); who = users.resolve(who)
                v = users.settle_invoice(who, inv, req["action"] == "invoice_paid") if who != users.OWNER else None
                if v:
                    users.write_index()
                    if v["status"] == "paid":
                        notifier(users.OWNER)(f"{v['name']}: {v['id']} paid", f"₦{v['naira']:,} – {v['item']}, active until {dt.datetime.fromtimestamp(v['until'], LAGOS):%a %d %b %H:%M}.", "default", "moneybag")
                continue
            if req.get("action") == "set_crypto":                                 # owner: USDT wallet, network and rate (target = JSON)
                ok = users.set_crypto(str(req.get("target", "")))
                notifier(users.OWNER)("USDT settings saved" if ok else "USDT settings not saved", "" if ok else "The wallet address or rate didn't look right for that network – nothing changed.", "default", "coin")
                continue
            if req.get("action") == "set_plans":                                  # owner: subscription prices (target = the plans as JSON)
                ok = users.set_plans(str(req.get("target", "")))
                notifier(users.OWNER)("Prices saved" if ok else "Prices not saved", users.plans_text() if ok else "Something in the new prices didn't look right – nothing changed.", "default", "moneybag")
                continue
            if req.get("action") == "set_payinfo":                                # owner: how people pay (shown in everyone's plan box)
                users.set_payinfo(req.get("target", "")); continue
            tgt = users.resolve(req.get("target"))
            if tgt != users.OWNER and req.get("action") == "reset_device":          # owner: this person's next phone becomes their phone
                users.reset_device(tgt); users.write_index()
                notifier(users.OWNER)(f"{users.profile(tgt).get('name', tgt)}: phone reset", "The next phone they open the builder on becomes their phone.", "default", "iphone")
                continue
            if tgt != users.OWNER and req.get("action") in ("suspend", "restore"):
                users.set_suspended(tgt, req["action"] == "suspend"); users.write_index()
                if req["action"] == "suspend": notifier(tgt)("Access paused", "The site owner has paused your access to the ticket builder.", "default", "no_entry")
                notifier(users.OWNER)(f"{users.profile(tgt).get('name', tgt)}: {'suspended' if req['action'] == 'suspend' else 'restored'}", "Done from your All users list.", "default", "lock")
            continue
        if uid == users.OWNER and not users.signed_ok(req):                      # nobody can act as the owner without the owner key
            print("refused: owner request without a valid key", flush=True); continue
        if users.suspended(uid):                                                 # suspended people can't book anything
            if req.get("type") != "hello": say("Access paused", "The site owner has paused your access to the ticket builder.", "default", "no_entry")
            continue
        if uid != users.OWNER:                                                  # one account, one phone (users.device_gate)
            gate = users.device_gate(uid, req)
            if gate == "MOVED":
                say("Account moved to your new phone", "This phone can no longer build on the account.", "default", "iphone"); users.write_index()
                B = json.load(open(P["builds"])) if os.path.exists(P["builds"]) else []
                B.insert(0, dict(when=dt.datetime.now(LAGOS).strftime("%a %d %b %H:%M"), at=int(time.time()), req=dict(type="device_move", rid=req.get("rid")), ok=False,
                                 msg="Done – your account is now on the new phone, and this phone can no longer build on it."))
                json.dump(B[:40], open(P["builds"], "w"), indent=0); continue
            if gate:
                print("refused (phone):", uid, req.get("type"), flush=True)
                if req.get("type") in ("hello", "device_hello"): continue            # the waiting page shows its own message
                B = json.load(open(P["builds"])) if os.path.exists(P["builds"]) else []
                B.insert(0, dict(when=dt.datetime.now(LAGOS).strftime("%a %d %b %H:%M"), at=int(time.time()), req={k: v for k, v in req.items() if k not in ("pk", "_dev", "sig", "key")}, ok=False, msg=gate))
                json.dump(B[:40], open(P["builds"], "w"), indent=0)
                if re.fullmatch(r"[A-Za-z0-9_-]{6,40}", str(req.get("rid", ""))):
                    subprocess.run(["curl", "-s", "-m", "20", "-d", json.dumps(dict(ok=False, msg=gate, note=[], tickets=[])), f"https://ntfy.sh/sportylive-{req['rid']}"], capture_output=True)
                continue
        if uid != users.OWNER:                                                  # 17 Dec: 3-day trial, then a paid plan
            gate = users.sub_gate(uid, req)
            if gate:
                print("refused (plan ended):", uid, req.get("type"), flush=True)
                B = json.load(open(P["builds"])) if os.path.exists(P["builds"]) else []
                B.insert(0, dict(when=dt.datetime.now(LAGOS).strftime("%a %d %b %H:%M"), at=int(time.time()), req={k: v for k, v in req.items() if k not in ("pk", "_dev", "sig", "key")}, ok=False, msg=gate))
                json.dump(B[:40], open(P["builds"], "w"), indent=0)
                if re.fullmatch(r"[A-Za-z0-9_-]{6,40}", str(req.get("rid", ""))):
                    subprocess.run(["curl", "-s", "-m", "20", "-d", json.dumps(dict(ok=False, msg=gate, note=[], tickets=[])), f"https://ntfy.sh/sportylive-{req['rid']}"], capture_output=True)
                users.remember(uid, req.get("name")); continue
        for _k in ("pk", "_dev"): req.pop(_k, None)                             # the phone's key isn't kept in the request lists
        users.remember(uid, req.get("name"))
        if req.get("type") == "invoice_new":                                    # 18 Dec: a person asks for an invoice for a plan
            v = users.new_invoice(uid, str(req.get("plan", "")))
            if v: users.write_index(); notifier(users.OWNER)(f"New invoice {v['id']}", f"{v['name']} – {v['item']}, ₦{v['naira']:,}. Waiting for payment.", "low", "receipt")
            continue
        if req.get("type") == "invoice_claim":                                  # the person says they have paid it
            v = users.claim_invoice(uid, str(req.get("inv", "")), req.get("txid"))
            if v == "bad_txid":
                B = json.load(open(P["builds"])) if os.path.exists(P["builds"]) else []
                B.insert(0, dict(when=dt.datetime.now(LAGOS).strftime("%a %d %b %H:%M"), at=int(time.time()), req=dict(type="invoice_claim", rid=req.get("rid")), ok=False,
                                 msg="That transaction ID doesn't look right for this network, or it has been used already – check it and try again."))
                json.dump(B[:40], open(P["builds"], "w"), indent=0); continue
            if v:
                users.write_index()
                if v.get("method") == "usdt":
                    notifier(users.OWNER)(f"{v['name']} paid {v['id']} in USDT", f"{v.get('usdt')} USDT ({v['net']}) · TXID {v['txid'][:12]}… " + ("– checking the Tron chain, it confirms by itself." if v["net"] == "TRC20" else "– check it on the explorer, then tap Confirm paid."), "high", "moneybag")
                else: notifier(users.OWNER)(f"{v['name']} says they paid {v['id']}", f"₦{v['naira']:,} – check your bank alert for narration {v['id']}, then tap Confirm paid on your Users tab.", "high", "moneybag")
            continue
        if req.get("type") in ("hello", "device_hello", "device_move"): continue    # first visit / phone check-in: nothing to build
        gone = users.hidden_msg(req)
        if gone:                                                                # a ticket type the owner has removed
            say("Ticket request could not be built", gone, "default", "warning")
            B = json.load(open(P["builds"])) if os.path.exists(P["builds"]) else []
            B.insert(0, dict(when=dt.datetime.now(LAGOS).strftime("%a %d %b %H:%M"), at=int(time.time()), req={k: v for k, v in req.items() if k not in ("key", "sig", "ts")}, ok=False, msg=gone))
            json.dump(B[:40], open(P["builds"], "w"), indent=0)
            if re.fullmatch(r"[A-Za-z0-9_-]{6,40}", str(req.get("rid", ""))):    # live pages wait for their answer here
                subprocess.run(["curl", "-s", "-m", "20", "-d", json.dumps(dict(ok=False, msg=gone, note=[], tickets=[])), f"https://ntfy.sh/sportylive-{req['rid']}"], capture_output=True)
            continue
        if req.get("book") == "bet9ja":                                          # 16 Dec (user): "remove Bet9ja for now" – SportyBet only
            msg = "Bet9ja has been taken off the builder for now – please reload the page and build on SportyBet."
            say("Ticket request could not be built", msg, "default", "warning")
            B = json.load(open(P["builds"])) if os.path.exists(P["builds"]) else []
            B.insert(0, dict(when=dt.datetime.now(LAGOS).strftime("%a %d %b %H:%M"), at=int(time.time()), req={k: v for k, v in req.items() if k not in ("key", "sig", "ts")}, ok=False, msg=msg))
            json.dump(B[:40], open(P["builds"], "w"), indent=0)
            if re.fullmatch(r"[A-Za-z0-9_-]{6,40}", str(req.get("rid", ""))):
                subprocess.run(["curl", "-s", "-m", "20", "-d", json.dumps(dict(ok=False, msg=msg, note=[], tickets=[])), f"https://ntfy.sh/sportylive-{req['rid']}"], capture_output=True)
            continue
        if False and req.get("book") == "bet9ja":                               # (Bet9ja on the owner's Mac – off for now)
            # 5 Dec: Bet9ja refuses the cloud (US servers), so Bet9ja tickets are built on the owner's Mac (builder/b9mac.py).
            # The request has passed every check above; it is only handed to the Mac's private channel – nothing is built here.
            fwd = {k: v for k, v in req.items() if k not in ("key", "sig", "ts")}
            if B9 and subprocess.run(["curl", "-s", "-m", "20", "-d", json.dumps(fwd), f"https://ntfy.sh/{B9}"], capture_output=True).returncode == 0:
                print("bet9ja request passed to the Mac", uid, flush=True)
            else: say("Bet9ja not available", "Bet9ja tickets are built on the owner's Mac and it isn't set up right now – use SportyBet.", "default", "warning")
            continue
        if req.get("type") == "skip_reset":                                     # "Reset" by 'Skip games from my earlier builds': builds from now on start fresh
            prof = users.profile(uid); prof["skip_from"] = int(time.time()); json.dump(prof, open(P["profile"], "w")); continue
        if req.get("type") == "reset_results":                                  # "Reset" on Results: this person's results start again from now
            import results; results.reset(uid); continue
        if req.get("type") == "clear_builds":                                   # "Clear" on Recent tickets: empty this person's list
            json.dump([], open(P["builds"], "w")); continue
        if str(req.get("type", "")).startswith("rollover"):
            import rollover
            try: rollover.handle(req, say, uid)
            except Exception as e: say("Rollover error", str(e), "default", "warning")
            continue
        for _k in ("key", "sig", "ts"): req.pop(_k, None)                        # nothing secret goes into the public lists
        builds = json.load(open(P["builds"])) if os.path.exists(P["builds"]) else []
        print("building", uid, req, flush=True); t0 = time.time()
        set_skip(uid, req, builds)
        try: res = phonebuild.main(req)
        except Exception as e: res = dict(ok=False, msg=f"Builder error: {e}")
        phonebuild.AVOID["eids"], phonebuild.AVOID["hit"] = set(), set()
        when = dt.datetime.now(LAGOS).strftime("%a %d %b %H:%M")
        if not res.get("ok"):
            msg = res.get("msg") or "; ".join(res.get("note", [])) or "No ticket passed the checks."
            say("Ticket request could not be built", msg, "default", "warning")
            builds.insert(0, dict(when=when, at=int(time.time()), req=req, ok=False, msg=msg))
        else:
            codes = [t["code"] for t in res["tickets"]]
            if P["track"] and not any(t.get("book") == "Bet9ja" for t in res["tickets"]):      # only the owner's SportyBet codes go to the main results tracker (it reads codes from SportyBet)
                name = f"{dt.datetime.now(LAGOS).strftime('%a %d %b')} - phone: {res['kind']} {len(res['tickets'][0]['legs'])} legs"
                subprocess.run([sys.executable, os.path.join(SITE, "tracker", "track.py"), "add", name, *codes], capture_output=True)
            for t in res["tickets"]:
                body = f"{len(t['legs'])} legs - {res['kind']} - total odds {t['odds']:,}\nFirst game {t['legs'][0]['t']}\n\n" + \
                       "\n".join(f"{l['t']} {l['game']}: {l['pick']} @ {l['odds']}" for l in t["legs"])
                if res.get("note"): body += "\n\n" + " ".join(res["note"])
                say(f"Ticket ready: {t['code']}  ({t['odds']:,} odds)", body)
            print(f"done {uid} {codes} in {time.time()-t0:.0f}s", flush=True)
            builds.insert(0, dict(when=when, at=int(time.time()), req=req, ok=True, kind=res["kind"], note=res.get("note", []), tickets=res["tickets"]))
        if req.get("type") in ("live", "bblive", "livemix") and re.fullmatch(r"[A-Za-z0-9_-]{6,40}", str(req.get("rid", ""))):   # live: straight back to the page (no wait for the site to update)
            out = builds[0]
            subprocess.run(["curl", "-s", "-m", "20", "-d", json.dumps(dict(ok=out["ok"], msg=out.get("msg"), note=out.get("note", []), tickets=out.get("tickets", []))),
                            f"https://ntfy.sh/sportylive-{req['rid']}"], capture_output=True)
        json.dump(builds[:40], open(P["builds"], "w"), indent=0)
    json.dump(state, open(STATE, "w"))

def save():
    """commit the new codes (tracker + builds list) so the website and the Mac see them"""
    g = lambda *a: subprocess.run(["git", "-C", SITE, *a], capture_output=True, text=True)
    try: users.write_index()
    except Exception: pass
    g("add", "builder/state.json", "builder/users", "tracker/tracker.json")
    if g("diff", "--cached", "--quiet").returncode == 0: return
    g("commit", "-qm", "Phone tickets " + dt.datetime.now(LAGOS).strftime("%a %d %b %H:%M"))
    for i in range(5):
        g("pull", "--rebase", "-q", "-X", "theirs")
        if g("push", "-q").returncode == 0: return
        time.sleep(5)

if __name__ == "__main__":
    st = load_state(); ms = waiting(st); print("new requests:", len(ms))
    if ms: handle(ms, st); save()
