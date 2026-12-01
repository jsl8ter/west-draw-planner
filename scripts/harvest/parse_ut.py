"""Utah (DWR) big game harvest -> data/harvest/UT.json

Source: DWR "Utah Big Game Harvest" report linked from https://wildlife.utah.gov/biggame/reports (one PDF, every
hunt number: limited entry, premium LE, CWMU, general-season buck deer by unit, antlerless...). One text line per
hunt: Hunt # | Species | Hunt name | Hunt type | Weapon | Sex type | Permits | Hunters | Harvest | Percent success |
Average days | Satisfaction. Utah hunt numbers are the ids used in data/draw/UT.json, so everything goes in by_hunt.

success = DWR's published percent success / 100 (it is harvest / hunters afield before rounding of the survey
estimates); harvest / hunters is used when the percent column is blank. Hunts with 0 hunters afield are skipped.
"""
import datetime, io, json, os, re, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ST = "UT"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) west-draw-planner/1.0"}
INDEX = "https://wildlife.utah.gov/biggame/reports"
# newest first; the index page is also scanned for a newer all-hunts / LE / general-season report
KNOWN = ["https://wildlife.utah.gov/pdf/bg/2025/2025_gs_buck_deer_hr-preliminary.pdf"]
CACHE = os.environ.get("HARVEST_CACHE")   # dev only: directory of pre-extracted text files
LOG = []
SPECIES = {"Deer": "D", "Elk": "E", "Pronghorn": "P"}
NUM = re.compile(r"^\d+(?:\.\d+)?$")


def get(url):
    err = None
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                return r.read()
        except Exception as e:
            err = e
            time.sleep(5 * (i + 1))
    raise err


def pdf_text(url):
    if CACHE:
        return open(os.path.join(CACHE, "all_2025_prelim.txt")).read()
    import pdfplumber
    with pdfplumber.open(io.BytesIO(get(url))) as pdf:
        return "\n".join((p.extract_text(x_tolerance=1.5) or "") for p in pdf.pages)


def candidates():
    """harvest-report PDFs for the newest year on the index page (falls back to KNOWN)"""
    urls = list(KNOWN)
    if CACHE:
        return urls
    try:
        html = get(INDEX).decode("utf-8", "replace")
        found = re.findall(r'href="(/pdf/bg/(20\d\d)/[^"]*?(?:_hr|harvest)[^"]*?\.pdf)"', html, re.I)
        if found:
            top = max(int(y) for _, y in found)
            new = ["https://wildlife.utah.gov" + p for p, y in found if int(y) == top and "antlerless" not in p.lower()]
            if top >= 2025:
                urls = list(dict.fromkeys(new + (urls if top == 2025 else [])))
    except Exception as e:
        LOG.append(f"index page {INDEX} not read ({e}); using known report url")
    return urls


def parse_text(txt, by_hunt, year_hint=None):
    m = re.search(r"\b(20\d\d)\b", txt[:400])
    year = int(m.group(1)) if m else year_hint
    n = bad = 0
    for line in txt.splitlines():
        m = re.match(r"^([A-Z]{2}\d{4}) (.*)$", line.strip())
        if not m:
            continue
        code, rest = m.group(1), m.group(2).split()
        nums = []
        while rest and NUM.match(rest[-1]):
            nums.insert(0, rest.pop())
        # columns: permits, hunters, harvest, percent success, average days, satisfaction (trailing ones may be blank)
        if len(nums) < 3 or "." in "".join(nums[:3]):
            bad += 1
            continue
        hunters, harvest = int(nums[1]), int(nums[2])
        if hunters <= 0:
            bad += 1
            continue
        # report layouts: 2025 = pct then days; 2024 and earlier = days then pct. Tell them apart by which one
        # agrees with harvest / hunters.
        ratio = harvest / hunters
        pct = days = None
        dec = [float(x) for x in nums[3:5]]
        if len(dec) == 2:
            a, b = dec
            if abs(a / 100 - ratio) <= abs(b / 100 - ratio):
                pct, days = a, b
            else:
                pct, days = b, a
        elif len(dec) == 1 and abs(dec[0] / 100 - ratio) < 0.06:
            pct = dec[0]
        success = pct / 100 if pct is not None and abs(pct / 100 - ratio) < 0.06 else ratio
        rec = {"y": year, "hunters": hunters, "harvest": harvest, "success": round(min(1.0, max(0.0, success)), 3)}
        if days is not None and 0 < days < 60:
            rec["days"] = days
        if code not in by_hunt:
            by_hunt[code] = rec
            n += 1
    return year, n, bad


def main():
    draw = json.load(open(os.path.join(ROOT, "data", "draw", f"{ST}.json")))
    hunts = {h["id"]: h for h in draw["hunts"]}
    by_all, sources = {}, []
    for url in candidates():
        try:
            txt = pdf_text(url)
        except Exception as e:
            LOG.append(f"FAIL {url}: {e}")
            continue
        year, n, bad = parse_text(txt, by_all)
        sources.append(url)
        LOG.append(f"{url}: year {year}, {n} hunt rows read, {bad} rows skipped (no hunters afield / blank columns)")
    if not by_all:
        print("UT harvest: no rows parsed; not writing a data file\n" + "\n".join(LOG))
        sys.exit(1)
    by_hunt = {k: v for k, v in by_all.items() if k in hunts}
    LOG.append(f"{len(by_all)} hunt numbers in report (all species); {len(by_hunt)} match hunts in data/draw/UT.json")
    latest = max(max(h["years"]) for h in hunts.values())
    for sp in "DEP":
        cur = [h for h in hunts.values() if h["species"] == sp and latest in h["years"] and h.get("sex") != "female"]
        hit = sum(1 for h in cur if h["id"] in by_hunt)
        LOG.append(f"species {sp}: {hit}/{len(cur)} current ({latest}) antlered/either-sex draw hunts have harvest data")
    LOG.append("success = published percent success (harvest / hunters afield); general-season buck deer is per unit "
               "and weapon by hunt number, so it is in by_hunt too. General any-bull / spike elk (over the counter) "
               "is reported statewide only, not by unit: left out. Report is marked preliminary by DWR.")
    out = {"state": ST, "generated": datetime.date.today().isoformat(), "sources": sources, "log": LOG,
           "by_hunt": dict(sorted(by_hunt.items())), "by_unit": {}}
    os.makedirs(os.path.join(ROOT, "data", "harvest"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "data", "harvest", f"{ST}.json"), "w"), separators=(",", ":"))
    print("\n".join(LOG))


if __name__ == "__main__":
    main()
