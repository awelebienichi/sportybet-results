"""one-off: which bookmakers answer from GitHub's servers (load a code, book a small slip). Deleted after the test."""
import time, convert as C
codes = {"sportybet": "M248FT", "football": "M248FT", "msport": "B2LJUFP", "bet9ja": "65YX2P6", "betking": "652WDA", "betpawa": "S41787Z", "livescore": "u86o2"}
base = [p for p in C.load("sportybet", "M248FT") if p["ts"] > time.time() + 1800]
print("sportybet legs still to play:", len(base), flush=True)
for site, code in codes.items():
    t = time.time()
    try: n = len(C.load(site, code)); err = ""
    except Exception as e: n, err = -1, str(e)[:120]
    print(f"LOAD {site:10} {code}: {n} legs {err} ({time.time()-t:.0f}s)", flush=True)
for site in codes:
    if site == "sportybet": continue
    t = time.time(); miss = []
    try: new, got = C.book(site, base[:6], miss); err = ""
    except Exception as e: new, got, err = None, [], str(e)[:120]
    print(f"BOOK {site:10}: code={new} legs={len(got)} missing={len(miss)} {err} ({time.time()-t:.0f}s)", flush=True)
