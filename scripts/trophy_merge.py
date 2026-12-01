"""Merge researched trophy ratings (one JSON per state, see scripts/TROPHY_BRIEF.md) into data/trophy.json.
Usage: python3 scripts/trophy_merge.py <dir with ST.json files>
Existing ratings are kept; new ones add "basis" (unit | region) and "conf" (high | med | low).
Only unit ids the draw data actually uses are accepted; scores must be 1-5 with a source URL."""
import json, os, sys, glob
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = sys.argv[1]
T = json.load(open(os.path.join(ROOT, "data", "trophy.json")))
U = T["units"]
for f in sorted(glob.glob(os.path.join(src, "??.json"))):
    st = os.path.basename(f)[:2]
    try: R = json.load(open(f))
    except Exception as e: print(st, "UNREADABLE", e); continue
    known = {}
    for h in json.load(open(os.path.join(ROOT, "data", "draw", f"{st}.json")))["hunts"]:
        for u in h["units"]: known.setdefault(h["species"], set()).add(str(u))
    add = skip = bad = 0
    for sp, units in (R.get("ratings") or {}).items():
        for u, r in units.items():
            if u in U.get(st, {}).get(sp, {}): skip += 1; continue
            ok = isinstance(r, dict) and isinstance(r.get("s"), int) and 1 <= r["s"] <= 5 and str(r.get("src", "")).startswith("http") and u in known.get(sp, set())
            if not ok: bad += 1; continue
            U.setdefault(st, {}).setdefault(sp, {})[u] = {"s": r["s"], "why": str(r.get("why", ""))[:160], "src": r["src"],
                "basis": "region" if r.get("basis") == "region" else "unit", "conf": r.get("conf") if r.get("conf") in ("high", "med", "low") else "low"}
            add += 1
    print(st, "added", add, "already rated", skip, "rejected", bad, "| no evidence:", {k: len(v) for k, v in (R.get("no_evidence") or {}).items()})
T["generated"] = __import__("time").strftime("%Y-%m-%d")
json.dump(T, open(os.path.join(ROOT, "data", "trophy.json"), "w"), indent=0)
