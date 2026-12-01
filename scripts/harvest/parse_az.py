"""Arizona harvest success by hunt number.

Source: AZGFD "<year> AZ Elk / Deer / Pronghorn Harvest Summary" PDFs (results of the hunter harvest questionnaire,
draw hunts only) in AZGFD's public S3 bucket. These are the per-hunt tables that used to be printed in the
"Hunt Arizona" booklet (last full edition in the bucket: 2018). The newest file per species is discovered from the
bucket listing; KNOWN is the fallback if listing fails.

Each "HARVEST SUMMARY" row is one hunt number: permits authorized, 1st-choice applicants, permits issued, hunters
(who went afield), hunter days, harvest columns, total harvest, % success. "MULTI-UNIT BREAKDOWN" pages split
multi-unit hunts by unit. Hunt numbers change every year, so rows are joined to our hunt ids through
`nums[<year>]` in data/draw/AZ.json (the draw parser already matched hunts across years by unit + species +
method + season dates). by_unit is the fallback for hunts with no number that year: antlered / either-sex
hunts summed per species|weapon|unit.
"""
import io, json, os, re, sys, datetime, requests
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOG = []
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"}
BUCKET = "https://azgfd-portal-wordpress-pantheon.s3.us-west-2.amazonaws.com/"
KNOWN = {  # species file -> (data year, key); used when the bucket listing is unavailable
    "Elk": (2025, "wp-content/uploads/2026/01/23102434/2025-AZ-Elk-Harvest-Summary.pdf"),
    "Deer": (2025, "wp-content/uploads/2026/03/09102113/2025-AZ-Deer-Harvest-Summary.pdf"),
    "Pronghorn": (2025, "wp-content/uploads/2026/01/23144004/2025-AZ-Pronghorn-Harvest-Summary-1.pdf"),
}
KEY = re.compile(r"/(20\d\d)-AZ-(Elk|Deer|Pronghorn)-Harvest-Summary[^/]*\.pdf$")
ROW = re.compile(r"^(.+?) (\d{4}) (\d[\d,]*(?: [\d.,%-]+)*)$")           # unit text, hunt number, numbers
SUB = re.compile(r"^(\d{4}) (\S+(?: (?:North|South|East|West))?) (\d[\d,]*(?: [\d.,%-]+)*)$")  # hunt number, unit, numbers


def discover():
    """Newest harvest summary per species from the bucket listing (falls back to KNOWN)."""
    best = {}
    try:
        this = datetime.date.today().year
        for y in (this, this - 1):
            tok = None
            for _ in range(60):
                p = {"list-type": "2", "max-keys": "1000", "prefix": f"wp-content/uploads/{y}/"}
                if tok: p["continuation-token"] = tok
                r = requests.get(BUCKET, params=p, headers=UA, timeout=120); r.raise_for_status()
                for k, lm in re.findall(r"<Key>([^<]+)</Key><LastModified>([^<]+)</LastModified>", r.text):
                    m = KEY.search(k)
                    if m and (m.group(2) not in best or (int(m.group(1)), lm) > best[m.group(2)][:2]):
                        best[m.group(2)] = (int(m.group(1)), lm, k)
                m = re.search(r"<NextContinuationToken>([^<]+)<", r.text)
                if not m: break
                tok = m.group(1)
    except Exception as e:
        LOG.append(f"bucket listing failed ({e!r}); using known file list")
    out = {}
    for sp, (ky, kk) in KNOWN.items():
        if sp in best and best[sp][0] >= ky: out[sp] = (best[sp][0], best[sp][2])
        else: out[sp] = (ky, kk)
    return out


def pdf_pages(key):
    import pdfplumber
    r = requests.get(BUCKET + key, headers=UA, timeout=180); r.raise_for_status()
    with pdfplumber.open(io.BytesIO(r.content)) as pdf:
        return [p.extract_text() or "" for p in pdf.pages]


def nums(s):
    out = []
    for t in s.split():
        t = t.replace(",", "").rstrip("%")
        try: out.append(float(t))
        except ValueError: out.append(None)
    return out


def pick(v, toks, fixed, lo, nh):
    """(hunters, days, total, published success, complete row?) from a number list. Success column = the token
    carrying '%' (elk, pronghorn, deer general), counted back from there so a blank leading cell (e.g. no
    1st-choice applicants) cannot shift the columns; else the fixed position from the header (deer
    muzzleloader/archery rows omit '%')."""
    pct = [i for i, t in enumerate(toks) if t.endswith("%") and i >= nh + 3]
    i = pct[0] if pct else fixed
    lo2 = i - nh - 3 if pct else lo
    if i >= len(v) or lo2 < 0 or any(v[j] is None for j in (i, i - 1, lo2, lo2 + 1)): return None
    return v[lo2], v[lo2 + 1], v[i - 1], v[i], lo2 == lo


def parse_pages(pages, sp, year):
    """-> ({hunt number: rec}, {(hunt number, unit): rec}, title). rec = hunters, harvest, success, days, auth."""
    hunts, subs, title, bad = {}, {}, "", []
    for tx in pages:
        lines = tx.split("\n")
        if not title and lines: title = lines[0].strip()
        multi = any("MULTI-UNIT BREAKDOWN" in l for l in lines[:4])
        hdr = next((l for l in lines[:10] if "Hunt No." in l), "")
        # number of harvest columns before "Total": elk Bull/Spike/Cow/Calf (4) or Bull/Spike/Antlerless (3), deer 4, pronghorn 0
        nh = 0 if sp == "Pronghorn" else 4 if sp == "Deer" else len(re.findall(r"\b(Bull|Spike|Cow|Calf|Antlerless)\b", hdr))
        for l in lines:
            l = l.strip()
            if multi:
                m = SUB.match(l)
                if not m: continue
                v, toks = nums(m.group(3)), m.group(3).split()
                got = pick(v, toks, 2 + nh + 1, 0, nh) if len(v) >= 2 + nh + 2 else None
                num, unit = m.group(1), m.group(2)
            else:
                m = ROW.match(l)
                if not m or l.startswith(("Total", "Grand", "GRAND", "Page")): continue
                v, toks = nums(m.group(3)), m.group(3).split()
                got = pick(v, toks, 5 + nh + 1, 3, nh) if len(v) >= 4 + nh + 2 else None
                num, unit = m.group(2), m.group(1)
            if not got: continue  # hunt with no questionnaire returns / no hunters: nothing published
            hunters, days, total, pub, full = got
            if hunters <= 0: continue
            succ = total / hunters
            # AZGFD rounds expanded estimates, so harvest/hunters can differ from the printed % by a few points
            if abs(succ * 100 - pub) > 6 and abs(total - hunters * pub / 100) > 1.5:
                if len(bad) < 30: bad.append(f"{year} {sp} row inconsistent (harvest/hunters {succ:.0%} vs printed {pub:g}%) - skipped: {l}")
                continue
            rec = {"hunters": int(hunters), "harvest": int(total), "success": round(min(succ, 1.0), 3)}
            if days: rec["days"] = round(days / hunters, 1)
            if multi: subs[(num, unit)] = rec
            else:
                rec["auth"] = int(v[0]) if full and v[0] is not None else None
                rec["unit_text"] = unit
                hunts[num] = rec
    LOG.extend(bad)
    return hunts, subs, title


def unit_id(u):
    """'05A' -> '5A', '5B North' -> '5BN', '12A West' -> '12AW' (unit ids as in data/draw/AZ.json)."""
    u = re.sub(r"\s+(North|South|East|West)$", lambda m: m.group(1)[0], u.strip())
    return re.sub(r"^0+(?=\d)", "", u)


def build(files_pages):
    """files_pages: {species file: (year, url, pages)} -> output dict."""
    draw = json.load(open(os.path.join(ROOT, "data", "draw", "AZ.json")))
    by_hunt, agg, sources = {}, defaultdict(lambda: [0, 0, 0.0, 0]), []
    cur = [h for h in draw["hunts"] if "2026" in h.get("years", {}) or str(datetime.date.today().year) in h.get("years", {})]
    for spf, (year, url, pages) in files_pages.items():
        hunts, subs, title = parse_pages(pages, spf, year)
        sources.append(url)
        prelim = " (PRELIMINARY per AZGFD)" if "PRELIM" in title.upper() else ""
        want = {"Elk": ("E",), "Deer": ("D", "C"), "Pronghorn": ("P",)}[spf]
        matched = tagdiff = whole = split = 0
        ours = set()
        for h in draw["hunts"]:
            if h["species"] not in want: continue
            n = (h.get("nums") or {}).get(str(year))
            if not n: continue
            ours.add(n)
            r = hunts.get(n)
            if not r: continue
            matched += 1
            tags = ((h.get("years", {}).get(str(year)) or {}).get("T") or {}).get("tags")
            if tags is not None and r["auth"] is not None and tags != r["auth"]:
                tagdiff += 1
                if tagdiff <= 10: LOG.append(f"{year} hunt {n} ({r['unit_text']}): permits authorized {r['auth']} in harvest summary vs {tags} in draw data")
            rec = {"y": year, "hunters": r["hunters"], "harvest": r["harvest"], "success": r["success"]}
            if "days" in r: rec["days"] = r["days"]
            by_hunt[h["id"]] = rec
            if h.get("bag") in ("antlered", "either") and h.get("kind") == "limited":
                units = h["units"]
                parts = []
                if len(units) == 1: parts = [(units[0], r)]
                else:
                    for (sn, su), sr in subs.items():
                        if sn == n and unit_id(su) in units: parts.append((unit_id(su), sr))
                    # the breakdown often misses units (e.g. unit 1 shows no hunters on 1/2B/2C hunts); use it only
                    # when it accounts for the hunt, otherwise the whole hunt's figures stand for each of its units
                    if abs(sum(pr["hunters"] for _, pr in parts) - r["hunters"]) > max(2, 0.15 * r["hunters"]):
                        parts = [(u, r) for u in units]; whole += 1
                    else: split += 1
                for u, pr in parts:
                    a = agg[(year, h["species"], h["weapon"], u)]
                    a[0] += pr["hunters"]; a[1] += pr["harvest"]; a[3] += 1
                    a[2] += pr.get("days", 0) * pr["hunters"]
        LOG.append(f"{url}: \"{title}\"{prelim}, {len(hunts)} hunt rows with results, {len(subs)} multi-unit rows; "
                   f"{matched} joined to our hunt ids via nums[{year}] ({len(ours)} of our hunts have a {year} number; "
                   f"{len(set(hunts) - ours)} report hunts not in our list - youth/CHAMP/Hopi/military etc.); "
                   f"permits-authorized differs from draw data on {tagdiff}; multi-unit antlered hunts for by_unit: {split} split by "
                   f"AZGFD's unit breakdown, {whole} counted whole under each unit (breakdown incomplete)")
    by_unit = {}
    for (year, sp, w, u), (hu, ha, dd, n) in sorted(agg.items()):
        k = f"{sp}|{w}|{u}"
        if k in by_unit and by_unit[k]["y"] > year: continue
        if hu <= 0: continue
        by_unit[k] = {"y": year, "hunters": hu, "harvest": ha, "success": round(min(ha / hu, 1.0), 3)}
        if dd: by_unit[k]["days"] = round(dd / hu, 1)
    tgt = [h for h in cur if h.get("bag") in ("antlered", "either")]
    hit = sum(1 for h in tgt if h["id"] in by_hunt)
    unit_hit = sum(1 for h in tgt if h["id"] not in by_hunt and any(f"{h['species']}|{h['weapon']}|{u}" in by_unit for u in h["units"]))
    LOG.append(f"by_hunt: {len(by_hunt)} hunt ids. Current antlered/either-sex hunts: {hit} of {len(tgt)} matched by hunt, "
               f"{unit_hit} more have a by_unit fallback, {len(tgt) - hit - unit_hit} have neither (new hunts/units)")
    LOG.append(f"by_unit: {len(by_unit)} keys = antlered/either-sex limited draw hunts summed per species|weapon|unit "
               "(weapon as in draw data: any = general firearm; all seasons of that weapon pooled)")
    LOG.append("success = total harvest / hunters afield (AZGFD questionnaire estimates, expanded from returns); days = hunter days / hunters; "
               "deer success counts both mule deer and whitetail taken on the hunt")
    return {"state": "AZ", "generated": datetime.date.today().isoformat(), "sources": sources, "log": LOG,
            "by_hunt": by_hunt, "by_unit": by_unit}


def main():
    files = discover()
    fp = {}
    for spf, (year, key) in files.items():
        try: fp[spf] = (year, BUCKET + key, pdf_pages(key))
        except Exception as e: LOG.append(f"{BUCKET + key}: download/parse failed {e!r}")
    out = build(fp)
    if not out["by_hunt"]:
        print("\n".join(LOG)); sys.exit("AZ harvest: nothing parsed, no file written")
    d = os.path.join(ROOT, "data", "harvest"); os.makedirs(d, exist_ok=True)
    json.dump(out, open(os.path.join(d, "AZ.json"), "w"), separators=(",", ":"))
    print("\n".join(LOG))


if __name__ == "__main__":
    main()
