#!/usr/bin/env python3
"""Today's strongest picks for the app's Home feed (18 Dec, user: "mix them and integrate them in the builder").
Every FEED_EVERY minutes the listener runs four of the builder's tested pickers at Normal – Over 2.5 bankers, GG bankers,
full-time draws (all together) and 1st half Under 1.5 – on the next 36 hours, puts them through the same stats-site checks as a
build (extra.confirm) and writes users/feed.json: the strongest few of each, soonest first. The page books a slip of them through
the site's own /_book (instant). Runs under the listener's lock (the pickers share the builder's strictness setting)."""
import json, os, time
import phonebuild as P

HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, "users", "feed.json")
FEED_EVERY = 45
EACH = 6
KINDS = (("o25bank", "🎯", "Over 2.5 bankers"), ("ggbank", "🥅", "GG bankers"), ("ftdrawall", "🤝", "Full-time draws"), ("h1u15", "🧊", "1st half Under 1.5"))

def _pick(kind, G, LX):
    if kind == "o25bank": return __import__("o25bank").pick(G, LX)
    if kind == "ggbank": return __import__("ggbank").pick(G, LX)
    if kind == "ftdrawall": return __import__("draws").pick_ft(G, LX)
    return __import__("h1u15").pick(G, LX)

def make(lock=None):
    """lock: the listener's build lock – held only while the pickers run (they share the builder's strictness setting); loading
    team data and the slow stats-site checks run outside it, so a person's build never waits long behind the feed"""
    import contextlib, extra
    now = time.time(); G = P.games_cached(now + 30 * 60, now + 36 * 3600); LX = P.fetch_teams(G)
    raw = []
    with (lock or contextlib.nullcontext()):
        saved = P.ST.get("L")
        try:
            P.ST["L"] = 0.1
            for kind, icon, label in KINDS:
                try: raw.append((kind, icon, label, _pick(kind, G, LX)[:EACH * 2]))
                except Exception as e: print("feed:", kind, e, flush=True)
        finally: P.ST["L"] = saved if saved is not None else 0.1
    keep = []
    for kind, icon, label, L in raw:
        try:
            if kind != "h1u15": L, _ = extra.confirm(L, EACH)                               # h1u15 checks its sources itself
        except Exception as e: print("feed checks skipped:", kind, e, flush=True)
        for p in L[:EACH]:
            keep.append(dict(eid=p["eid"], mid=p["mid"], spec=p.get("spec", ""), oid=p["oid"], pick=p["pick"], odds=p["odds"], ts=p["ts"],
                             game=p["game"], lg=p.get("lg", ""), kind=kind, icon=icon, label=label,
                             conf=round(min(.99, p.get("rate") or 1 / (p["odds"] * 1.06)), 3), why=(p.get("why") or "")[:220]))
    keep.sort(key=lambda p: p["ts"])
    tmp = OUT + ".tmp"; json.dump(dict(at=int(now), picks=keep), open(tmp, "w")); os.replace(tmp, OUT)
    return len(keep)
