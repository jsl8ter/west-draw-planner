"""Temporary development helper: explore the Montana FWP Harvest Estimates tool endpoints. Removed when done."""
import os, json, requests
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
B = "https://myfwp.mt.gov/fwpPub/"
out = []
def rec(tag, r, n=6000):
    out.append(f"\n##### {tag}\n{r.request.method} {r.url} -> {r.status_code} {r.headers.get('Content-Type')} {r.headers.get('Content-Disposition')} bytes={len(r.content)}\n{r.text[:n]}")
s = requests.Session(); s.headers["User-Agent"] = "Mozilla/5.0 (X11; Linux x86_64)"
try:
    rec("page", s.get(B + "harvestReports", timeout=120), 200)
    rec("div", s.get(B + "harvestReportsDiv", timeout=120), 200)
    for sp in ["EL", "DE", "PA"]:
        f = {"reportNm": "", "speciesCd": sp, "licYearStart": "", "licYearEnd": "", "districtId": ""}
        r = s.post(B + "portalJsonData/licYearStartSelectList.action", data=f, timeout=120); rec(sp + " startYears", r, 3000)
        yrs = []
        try: yrs = [str(x.get("itemVal")) for x in r.json().get("licYearStartList", [])]
        except Exception as e: out.append(f"json err {e}")
        y = max([v for v in yrs if v.isdigit()], default="2024")
        f["licYearStart"] = y
        r = s.post(B + "portalJsonData/licYearEndSelectList.action", data=f, timeout=120); rec(sp + " endYears " + y, r, 2000)
        f["licYearEnd"] = y
        r = s.post(B + "portalJsonData/harvestDistrictSelectList.action", data=f, timeout=120); rec(sp + " districts", r, 6000)
        ds = []
        try: ds = [str(x.get("itemVal")) for x in r.json().get("districtList", [])]
        except Exception as e: out.append(f"json err {e}")
        for d in ds[:3]:
            g = {"fileType": "CSV", "fileName": "fwpHarvestEstimatesReport", "survey": sp, "startYr": y, "endYr": y, "district": d}
            r = s.post(B + "downloadHarvReports.action", data=g, timeout=300); rec(f"{sp} CSV district={d}", r, 12000)
        if sp == "EL" and ds:
            f["districtId"] = ds[0]; f["reportNm"] = "HarvestEstimates"
            r = s.post(B + "reportResultsDiv_input.action", data=f, timeout=300); rec("EL view", r, 8000)
except Exception as e:
    out.append(f"ERROR {e!r}")
d = os.path.join(ROOT, "data", "draw", "probe", "MTH"); os.makedirs(d, exist_ok=True)
open(os.path.join(d, "explore.txt"), "w").write("\n".join(out))
print(len("\n".join(out)))
