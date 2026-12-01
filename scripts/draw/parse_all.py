"""Run each state's parser (scripts/draw/parse_<st>.py, function parse() -> dict) and write data/draw/<ST>.json.
Usage: parse_all.py [ST ...]"""
import importlib.util, json, os, sys, time, traceback
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
STATUS = []
def run(st):
    p = os.path.join(HERE, f"parse_{st.lower()}.py")
    if not os.path.exists(p): print(st, "no parser"); return
    spec = importlib.util.spec_from_file_location(f"parse_{st.lower()}", p); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    log_p = os.path.join(ROOT, "data", "draw", f"{st}.log.txt")
    try:
        d = m.parse()
        import postprocess; d = postprocess.annotate(st, d)
        d["generated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        out_p = os.path.join(ROOT, "data", "draw", f"{st}.json")
        n = len(d.get("hunts", [])); yrs = sorted({y for h in d.get("hunts", []) for y in h.get("years", {})})
        # guard: a state changing its report format must not wipe good data. Keep the old file when the new
        # parse has far fewer hunts or has lost its newest year, and flag it (the workflow then fails loudly).
        if os.path.exists(out_p) and not os.environ.get("FORCE"):
            old = json.load(open(out_p)); on = len(old.get("hunts", [])); oy = max((y for h in old.get("hunts", []) for y in h.get("years", {})), default="")
            if n < 0.8 * on or (yrs and yrs[-1] < oy) or not yrs:
                raise RuntimeError(f"REJECTED: new parse has {n} hunts, years {yrs[-3:]}; current file has {on} hunts through {oy}. Kept the current file.")
        json.dump(d, open(out_p, "w"), separators=(",", ":"))
        msg = f"{st}: OK {n} hunts, years {yrs}"
        if hasattr(m, "LOG"): msg += "\n" + "\n".join(m.LOG[-300:])
    except Exception:
        msg = f"{st}: FAILED\n" + traceback.format_exc()
    open(log_p, "w").write(msg); print(msg[:3000], flush=True)
    STATUS.append(msg.split("\n")[0] + (" | " + msg.strip().split("\n")[-1][:200] if "FAILED" in msg else ""))
for st in (sys.argv[1:] or ["CO","WY","UT","AZ","NM","NV","OR","ID","MT"]): run(st)
open(os.path.join(ROOT, "data", "draw", "REFRESH_STATUS.txt"), "w").write(time.strftime("%Y-%m-%d") + "\n" + "\n".join(STATUS) + "\n")
open("/tmp/wdp_refresh_status.txt", "w").write("\n".join(STATUS) + "\n")   # read by the workflow's final check
