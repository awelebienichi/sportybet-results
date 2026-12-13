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
    refresh()                                                                  # this person's latest Recent tickets (SportyBet and Bet9ja)
    try: builds = json.load(open(users.paths(uid)["builds"]))
    except Exception: builds = []
    poll.set_skip(uid, req, builds)                                            # 'Skip games from my earlier builds' (13 Dec: was ignored here)
    try: res = bet9ja.build(req)
    except Exception as e: traceback.print_exc(); res = dict(ok=False, msg=f"Bet9ja builder error: {e}")
    finally:
        import phonebuild; phonebuild.AVOID["eids"], phonebuild.AVOID["hit"] = set(), set()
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

def warm():
    """keeps Bet9ja's list and the stats a build needs ready, like the cloud listener does (5 Dec: without it a Bet9ja build
    took ~7 minutes fetching team form, footybets and the other sources from scratch); runs beside the request loop"""
    import bet9ja, phonebuild
    while True:
        try:
            t0 = time.time()
            G = bet9ja.games(time.time(), time.time() + 7 * 86400) if bet9ja.warm() else []
            phonebuild.fetch_teams([x for x in G if x["ts"] < time.time() + 3 * 86400])
            import extra, scores
            print("warm: footybets tips", extra.warm_footybets(), "| flashscore games", len(scores.day_list(True)), flush=True)
            import sources
            print("warm: fotmob / dfp / vitibet per day", sources.warm([x["ts"] for x in G]), flush=True)
            import cstats
            print("warm: compactstats games listed", cstats.warm(), flush=True)
            import shots
            print("warm: shot histories", shots.warm([x for x in G if x["ts"] < time.time() + 2 * 86400]), flush=True)
            print(f"warm: {len(G)} Bet9ja games, stats ready in {time.time() - t0:.0f}s", flush=True)
        except Exception: traceback.print_exc()
        time.sleep(90 * 60)

def main():
    if not B9: sys.exit("B9_TOPIC not set")
    refresh()
    try: st = json.load(open(STATE))
    except Exception: st = {"since": "10m", "done": []}
    import threading; threading.Thread(target=warm, daemon=True).start()
    while True:
        try:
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
