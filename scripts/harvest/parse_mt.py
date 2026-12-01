"""Montana (FWP) elk / deer / antelope harvest success by hunting district.

Source: FWP "Harvest Estimates Search" (https://myfwp.mt.gov/fwpPub/harvestReports). The page's "Generate CSV"
button posts to /fwpPub/downloadHarvReports.action with
    fileType=CSV fileName=fwpHarvestEstimatesReport survey=EL|DE|PA startYr=<y> endYr=<y> district=ALL
and returns one row per year / hunting district / residency (N, R, SUM):
    License Year, Hunting District, [Deer Species,] Residency, Hunters, Days, Days per Hunter, Total Harvest, ...
Available years come from /fwpPub/portalJsonData/licYearStartSelectList.action.

FWP estimates hunters per district, not per permit or weapon, so the output is by_unit with weapon "any":
    "<E|D|P>|any|<district>"  ->  hunters = SUM-row Hunters (everyone who hunted the species in the district, all
    licenses and permits, both sexes), harvest = Total Harvest, success = harvest / hunters, days = Days / Hunters.
Deer: FWP reports one hunter count per district for all deer hunters; the D record uses the all_deer row (mule deer
+ white-tailed) and adds "mule_harvest" (mule deer taken) so the mule deer share is visible.
The newest year whose rows carry hunter counts is used per species (FWP posts harvest before hunter estimates;
a year with harvest but zero hunters everywhere is skipped and logged).
Region rows are written as unit "00<region>" (our id for region-wide licences, e.g. 007 = Region 7, "scope": "region"),
the statewide row as unit "General" ("scope": "state"). Districts FWP reports in two parts (411E / 411W) are kept
as reported and also summed under the whole district ("split": true; a hunter who used both parts is counted
twice, so success there is a floor).
"""
import csv, datetime, io, json, os, re, sys
import requests

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BASE = "https://myfwp.mt.gov/fwpPub/"
PAGE = BASE + "harvestReports"
LOG = []
SPECIES = {"E": "EL", "D": "DE", "P": "PA"}


def num(v):
    try:
        return float(str(v).replace(",", "").strip() or 0)
    except ValueError:
        return 0.0


def years(s, code):
    f = {"reportNm": "", "speciesCd": code, "licYearStart": "", "licYearEnd": "", "districtId": ""}
    r = s.post(BASE + "portalJsonData/licYearStartSelectList.action", data=f, timeout=120)
    r.raise_for_status()
    ys = [int(x["itemVal"]) for x in r.json().get("licYearStartList") or [] if str(x.get("itemVal", "")).isdigit()]
    return sorted(ys, reverse=True)


def fetch(s, code, y):
    g = {"fileType": "CSV", "fileName": "fwpHarvestEstimatesReport", "survey": code,
         "startYr": str(y), "endYr": str(y), "district": "ALL"}
    r = s.post(BASE + "downloadHarvReports.action", data=g, timeout=300)
    r.raise_for_status()
    rows = list(csv.reader(io.StringIO(r.text)))
    if not rows or "Hunting District" not in ",".join(rows[0]):
        raise RuntimeError(f"unexpected response ({r.headers.get('Content-Type')}, {len(r.content)} bytes)")
    head = [h.strip() for h in rows[0]]
    return [dict(zip(head, [c.strip() for c in row])) for row in rows[1:] if len(row) >= 5]


def build(sp, y, rows):
    out, skipped = {}, []
    mule = {r["Hunting District"]: num(r["Total Harvest"]) for r in rows
            if r.get("Residency") == "SUM" and r.get("Deer Species") == "md"}
    for r in rows:
        if r.get("Residency") != "SUM" or str(r.get("License Year")) != str(y):
            continue
        if sp == "D" and r.get("Deer Species") != "all_deer":
            continue
        d = r["Hunting District"]
        hunters, harvest, days = num(r["Hunters"]), num(r["Total Harvest"]), num(r["Days"])
        if hunters <= 0:
            continue
        if harvest > hunters or not d or "X" in d.upper():   # "1XX" = region unknown-district bucket
            skipped.append(f"{d}: hunters={hunters:g} harvest={harvest:g}"); continue
        rec = {"y": y, "hunters": int(round(hunters)), "harvest": int(round(harvest)),
               "success": round(harvest / hunters, 3)}
        if days > 0:
            rec["days"] = round(days / hunters, 1)
        if sp == "D":
            rec["mule_harvest"] = int(round(mule.get(d, 0)))
        out[f"{sp}|any|{d}"] = rec
    # Region and statewide rows -> the unit ids our draw data uses for region-wide / general licences;
    # districts FWP splits (411E + 411W) are also given under the whole district.
    parts = {}
    for k in list(out):
        d = k.split("|")[2]
        m = re.fullmatch(r"Reg_(\d)", d)
        if m:
            out[f"{sp}|any|00{m.group(1)}"] = dict(out.pop(k), scope="region")
        elif d == "State":
            out[f"{sp}|any|General"] = dict(out.pop(k), scope="state")
        elif re.fullmatch(r"\d{3}[NSEW]", d):
            parts.setdefault(d[:3], []).append(out[k])
    for d, ps in parts.items():
        if len(ps) > 1 and f"{sp}|any|{d}" not in out:
            h, k = sum(p["hunters"] for p in ps), sum(p["harvest"] for p in ps)
            rec = {"y": y, "hunters": h, "harvest": k, "success": round(k / h, 3), "split": True}
            if all("days" in p for p in ps):
                rec["days"] = round(sum(p["days"] * p["hunters"] for p in ps) / h, 1)
            out[f"{sp}|any|{d}"] = rec
    return out, skipped


def parse():
    s = requests.Session(); s.headers["User-Agent"] = "Mozilla/5.0 (X11; Linux x86_64)"
    by_unit = {}
    try:
        s.get(PAGE, timeout=120); s.get(BASE + "harvestReportsDiv", timeout=120)   # session cookie
    except Exception as e:
        LOG.append(f"page error {PAGE}: {e}")
    for sp, code in SPECIES.items():
        try:
            ys = years(s, code)
        except Exception as e:
            LOG.append(f"{sp}: year list error: {e}"); continue
        for y in ys[:4]:
            try:
                rows = fetch(s, code, y)
                recs, skipped = build(sp, y, rows)
            except Exception as e:
                LOG.append(f"{sp} {y}: FAILED: {e}"); continue
            if len(recs) < 10:
                LOG.append(f"{sp} {y}: {len(rows)} csv rows but only {len(recs)} districts with hunter estimates "
                           f"(FWP has not posted hunter numbers for this year yet), trying the previous year")
                continue
            by_unit.update(recs)
            LOG.append(f"{sp} {y}: {len(rows)} csv rows (survey={code}, district=ALL) -> {len(recs)} districts; "
                       f"{len(skipped)} skipped {skipped[:12]}")
            break
    LOG.append("all hunters / both sexes / all weapons per district (source has no split by permit, sex or weapon); "
               "deer = mule deer + white-tailed combined, mule_harvest = mule deer only")
    try:
        hunts = json.load(open(os.path.join(ROOT, "data", "draw", "MT.json")))["hunts"]
        cur = [h for h in hunts if max(h["years"]) >= "2025"]
        for label, sel in (("all current hunts", cur),
                           ("antlered/either-sex hunts", [h for h in cur if h.get("sex") in ("male", "either")])):
            units = {(h["species"], u) for h in sel for u in h["units"]}
            hit = {k for k in units if f"{k[0]}|any|{k[1]}" in by_unit}
            nh = sum(any(f"{h['species']}|any|{u}" in by_unit for u in h["units"]) for h in sel)
            LOG.append(f"matched {len(hit)}/{len(units)} species-districts of {label} ({nh}/{len(sel)} hunts)")
            if label.startswith("antlered"):
                LOG.append(f"  unmatched: {sorted(units - hit)[:60]}")
    except Exception as e:
        LOG.append(f"match check failed: {e}")
    return {"state": "MT", "generated": datetime.date.today().isoformat(), "sources": [PAGE], "log": LOG,
            "by_hunt": {}, "by_unit": by_unit}


if __name__ == "__main__":
    out = parse()
    if not out["by_unit"]:
        print("\n".join(LOG)); sys.exit("MT harvest: nothing parsed, no file written")
    d = os.path.join(ROOT, "data", "harvest"); os.makedirs(d, exist_ok=True)
    json.dump(out, open(os.path.join(d, "MT.json"), "w"), separators=(",", ":"))
    print("\n".join(LOG))
