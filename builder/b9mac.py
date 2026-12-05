#!/usr/bin/env python3
"""Bet9ja builder on the owner's Mac (5 Dec: Bet9ja refuses the cloud's US servers, it answers a Nigerian connection).
The cloud listener checks every request as usual (owner key, paused people) and passes Bet9ja ones to the private ntfy
topic B9_TOPIC; this service, running from its own clone of the repo (~/ticket_tracker/b9runner), builds them with
bet9ja.py and saves the result to that person's Recent tickets: fresh copy of the repo first, one entry added, pushed –
so nothing the cloud saved in between is ever overwritten. It never touches SportyBet builds.
Env: B9_TOPIC (required), NTFY_TOPIC (owner's phone alerts). Run by launchd (KeepAlive)."""
import datetime as dt, json, os, subprocess, sys, time, traceback
HERE = os.path.dirname(os.path.abspath(__file__)); SITE = os.path.dirname(HERE); sys.path.insert(0, HERE)
B9 = os.environ.get("B9_TOPIC", ""); STATE = os.path.join(HERE, "cache", "b9mac_state.json")
LAGOS = dt.timezone(dt.timedelta(hours=1))
g = lambda *a: subprocess.run(["git", "-C", SITE, *a], capture_output=True, text=True)

def refresh():
    """this clone = GitHub's latest (it is only ever used by this service)"""
    g("fetch", "-q", "origin", "main"); g("reset", "-q", "--hard", "origin/main")

def save(uid, entry):
    import users
    for i in range(6):
        refresh()
        f = users.paths(uid)["builds"]
        try: builds = json.load(open(f))
        except Exception: builds = []
        json.dump([entry] + builds[:39], open(f, "w"), indent=0)
        g("add", os.path.relpath(f, SITE))
        g("commit", "-qm", "Bet9ja ticket " + dt.datetime.now(LAGOS).strftime("%a %d %b %H:%M"))
        if g("push", "-q", "origin", "HEAD:main").returncode == 0: return True
        time.sleep(3 + 3 * i)
    return False

def handle(req):
    import users, poll, bet9ja
    uid = users.resolve(req.get("u")); say = poll.notifier(uid)
    print("bet9ja build", uid, req, flush=True); t0 = time.time()
    try: res = bet9ja.build(req)
    except Exception as e: traceback.print_exc(); res = dict(ok=False, msg=f"Bet9ja builder error: {e}")
    when = dt.datetime.now(LAGOS).strftime("%a %d %b %H:%M")
    if not res.get("ok"):
        msg = res.get("msg") or "; ".join(res.get("note", [])) or "No ticket passed the checks."
        say("Bet9ja ticket could not be built", msg, "default", "warning")
        entry = dict(when=when, at=int(time.time()), req=req, ok=False, msg=msg)
    else:
        for t in res["tickets"]:
            body = f"{len(t['legs'])} legs - {res['kind']} - total odds {t['odds']:,}\nFirst game {t['legs'][0]['t']}\n\n" + \
                   "\n".join(f"{l['t']} {l['game']}: {l['pick']} @ {l['odds']}" for l in t["legs"])
            if res.get("note"): body += "\n\n" + " ".join(res["note"])
            say(f"Bet9ja ticket ready: {t['code']}  ({t['odds']:,} odds)", body)
        entry = dict(when=when, at=int(time.time()), req=req, ok=True, kind=res["kind"], note=res.get("note", []), tickets=res["tickets"])
    print("saved" if save(uid, entry) else "COULD NOT SAVE", uid, f"{time.time() - t0:.0f}s", flush=True)

def main():
    if not B9: sys.exit("B9_TOPIC not set")
    refresh()
    try: st = json.load(open(STATE))
    except Exception: st = {"since": "10m", "done": []}
    last_warm = 0
    while True:
        try:
            if time.time() - last_warm > 90 * 60:                  # Bet9ja's list kept ready (Bet9ja only)
                import bet9ja; print("warm: bet9ja games", bet9ja.warm(), flush=True); last_warm = time.time()
            raw = subprocess.run(["curl", "-s", "-m", "30", f"https://ntfy.sh/{B9}/json?poll=1&since={st['since']}"], capture_output=True, text=True).stdout
            for l in raw.splitlines():
                try: m = json.loads(l)
                except Exception: continue
                if m.get("event") != "message" or m["id"] in st["done"]: continue
                st["done"] = (st["done"] + [m["id"]])[-200:]; st["since"] = m["id"]
                json.dump(st, open(STATE, "w"))
                if time.time() - m.get("time", time.time()) > 3 * 3600: continue
                try: req = json.loads(m.get("message", "{}"))
                except Exception: continue
                if req.get("book") == "bet9ja": handle(req)
        except Exception: traceback.print_exc()
        time.sleep(5)

if __name__ == "__main__": main()
