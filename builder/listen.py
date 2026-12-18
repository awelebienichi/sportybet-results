#!/usr/bin/env python3
"""Always-on listener (one GitHub Actions run at a time, each up to ~5h45m, the next one queued behind it).
- checks for build.html requests every few seconds and builds them straight away
- a background thread keeps the 7-day game list and every team's last-10 form warm, so a build only has to do the
  final checks (head-to-head) and the booking"""
import os, sys, time, threading, traceback, subprocess
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import poll, phonebuild
END = time.time() + int(os.environ.get("RUN_SECONDS", "20700"))
LOCK = threading.Lock()

def warm():
    while time.time() < END - 600:
        try:
            t0 = time.time()
            # fresh 7-day list, fetched OUTSIDE the lock (4 Dec: right after a restart a rebuild waited minutes for it) and swapped in
            far = time.time() + 7 * 86400; L = phonebuild.games(time.time() + 5 * 60, far)
            with LOCK:
                if L: phonebuild._GAMES.update(at=time.time(), hi=far, list=L)
                G = phonebuild.games_cached(time.time(), far)
            phonebuild.fetch_teams(G)                                                           # cached files < 6h old are reused
            import extra, scores
            print("warm: footybets tips", extra.warm_footybets(), "| flashscore games", len(scores.day_list(True)), flush=True)
            import sources
            print("warm: fotmob / dfp / vitibet per day", sources.warm([g["ts"] for g in G]), flush=True)
            import cstats
            print("warm: compactstats games listed", cstats.warm(), flush=True)
            import bball
            print("warm: basketball games", bball.warm(), flush=True)
            import bbsources
            print("warm: basketball injuries / ratings / flashscore", bbsources.warm(), flush=True)
            import corners                                                                       # last, and gently (3 at a time): never in the way of a build
            print("warm: corner histories (next 2 days)", corners.warm([g for g in G if g["ts"] < time.time() + 2 * 86400]), flush=True)
            import shots                                                                         # shots for the xG check on Over/Under (gently, last)
            print("warm: shot histories (next 2 days)", shots.warm([g for g in G if g["ts"] < time.time() + 2 * 86400]), flush=True)
            print(f"warm: {len(G)} games, team form ready in {time.time()-t0:.0f}s", flush=True)
        except Exception: traceback.print_exc()
        time.sleep(90 * 60)

def live_scores():
    import scores
    while time.time() < END:
        try:
            doc = scores.run_once(); scores.publish(doc)
            import results
            with LOCK: changed = results.update(doc)                                # each person's results list (results.json)
            if changed:
                with LOCK: poll.save()
        except Exception: traceback.print_exc()
        time.sleep(75)

def handoff():
    """start the next run ourselves ~15 minutes before this one ends, so it is already queued and takes over the moment this one
    stops (user, 24 Nov: "it should run anytime i want" – GitHub's 20-minute timer often fired hours late, leaving no listener).
    The concurrency group keeps it waiting until this run finishes; the timer stays as a backup."""
    while time.time() < END - 15 * 60: time.sleep(60)
    for _ in range(5):
        r = subprocess.run(["gh", "workflow", "run", "build.yml", "-R", os.environ.get("GITHUB_REPOSITORY", "awelebienichi/sportybet-results")],
                           capture_output=True, text=True)
        print("handoff: next run requested" if r.returncode == 0 else f"handoff failed: {r.stderr.strip()[:200]}", flush=True)
        if r.returncode == 0: return
        time.sleep(60)

def feed_loop():
    """Home feed: today's strongest picks (feed.py), every FEED_EVERY minutes once the first warm-up has filled the caches"""
    import feed
    time.sleep(8 * 60)
    while time.time() < END - 600:
        try:
            t0 = time.time()
            n = feed.make(LOCK)
            with LOCK: poll.save()
            print(f"feed: {n} picks in {time.time()-t0:.0f}s", flush=True)
        except Exception: traceback.print_exc()
        time.sleep(feed.FEED_EVERY * 60)

threading.Thread(target=warm, daemon=True).start()
threading.Thread(target=feed_loop, daemon=True).start()
threading.Thread(target=live_scores, daemon=True).start()
threading.Thread(target=handoff, daemon=True).start()
state = poll.load_state(); _last_usdt = 0
import users
while time.time() < END:
    try:
        ms = poll.waiting(state)
        if ms:
            with LOCK: poll.handle(ms, state); poll.save()
        if time.time() - _last_usdt > 90:                                  # 18 Dec: TRC20 USDT payments confirm themselves from the chain
            _last_usdt = time.time()
            try:
                with LOCK:
                    for uid, v in users.verify_usdt():
                        users.write_index()
                        poll.notifier(users.OWNER)(f"{v['name']}: {v['id']} paid in USDT ✓", f"{v.get('usdt')} USDT confirmed on the Tron chain – plan on until {time.strftime('%a %d %b', time.localtime(v['until']))}.", "default", "moneybag")
                    poll.save()
            except Exception: traceback.print_exc()
        import rollover
        if rollover.tick(poll.notifier, LOCK):
            with LOCK: poll.save()
    except Exception: traceback.print_exc()
    time.sleep(6)
print("listener run finished; the next queued run takes over", flush=True)
