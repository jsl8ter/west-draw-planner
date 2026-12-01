"""Nevada (NDOW) hunt statistics -> data/harvest/NV.json

Source: NDOW "Nevada Big Game Hunt Data" workbook linked from https://www.ndow.org/blog/hunt-statistics/
(sheet "<year> Hunt Summary": one row per hunt x residency x weapon x unit group x season with Tags Issued,
Hunters Afield, Successful Hunters, Hunter Success, Hunt Days).

Nevada has no hunt numbers. Our draw ids (scripts/draw/parse_nv.py) are built from species, hunt type, weapon, unit
group and season, so report rows are matched to draw hunts on (species, hunt type, weapon, set of unit numbers in
the unit group) and then on the season start date of that year. Resident and nonresident rows of the same hunt are
added together: hunters = Hunters Afield (survey respondents who hunted), harvest = Successful Hunters,
success = harvest / hunters, days = Hunt Days averaged over hunters afield. Everything is by_hunt.
"""
import collections, datetime, io, json, os, re, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ST = "NV"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) west-draw-planner/1.0"}
INDEX = "https://www.ndow.org/blog/hunt-statistics/"
MEDIA = "https://www.ndow.org/wp-json/wp/v2/media?search=Big%20Game%20Hunt%20Data&per_page=100&_fields=source_url"
KNOWN = "https://www.ndow.org/wp-content/uploads/2026/03/2025-Nevada-Big-Game-Hunt-Data.xlsx"
CACHE = os.environ.get("HARVEST_CACHE")   # dev only: directory with the sheet saved as tab-separated text
LOG = []
SP = {"mule deer": "D", "elk": "E", "antelope": "P"}
WEAPON = {"ALW": "any", "AR": "archery", "M": "muzzleloader", "WR": "other"}
SKIP = re.compile(r"junior|landowner|depredation|incentive|private lands|heritage|silver state|dream|piw", re.I)
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def get(url):
    err = None
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180) as r:
                return r.read()
        except Exception as e:
            err = e
            time.sleep(5 * (i + 1))
    raise err


def find_url():
    """newest '<year>-Nevada-Big-Game-Hunt-Data*.xlsx' from the statistics page, else the media API, else KNOWN"""
    found = {}
    for src in (INDEX, MEDIA):
        try:
            txt = get(src).decode("utf-8", "replace").replace("\\/", "/")
        except Exception as e:
            LOG.append(f"could not read {src}: {e}")
            continue
        for u, y in re.findall(r'(https://[^"\'\s<>]*?/(20\d\d)-Nevada-Big-Game-Hunt-Data[^"\'\s<>]*?\.xlsx)', txt):
            found.setdefault(int(y), u)
        if found:
            break
    m = re.search(r"/(20\d\d)-Nevada", KNOWN)
    found.setdefault(int(m.group(1)), KNOWN)
    y = max(found)
    return found[y]


def sheet_rows(url):
    """list of dicts keyed by lower-case header"""
    if CACHE:
        grid = [l.split("\t") for l in open(os.path.join(CACHE, "hunt_data_2025.txt")).read().split("\n")]
    else:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(get(url)), read_only=True, data_only=True)
        ws = next((w for w in wb.worksheets if "summary" in w.title.lower()), wb.worksheets[0])
        grid = [["" if c is None else str(c) for c in row] for row in ws.iter_rows(values_only=True)]
    rows, head = [], None
    for g in grid:
        norm = [re.sub(r"\s+", " ", c.replace("\n", " ")).strip().lower() for c in g]
        if head is None:
            if "hunters afield" in norm and "unit group" in norm:
                head = norm
            continue
        if len(g) < len(head) or g[0].startswith("====="):
            if g and g[0].startswith("====="):
                break
            continue
        rows.append(dict(zip(head, [c.strip() for c in g])))
    return rows


def unit_nums(s):
    """set of 3-digit unit numbers named in a unit group ('101 - 104, 108' / 'South portion of 108')"""
    s = re.sub(r"\([^)]*\)", "", s)
    out = set()
    for part in s.split(","):
        m = re.fullmatch(r"\s*(\d{3})\s*-\s*(\d{3})\s*", part)
        if m and 0 <= int(m.group(2)) - int(m.group(1)) < 30:
            out |= {f"{i:03d}" for i in range(int(m.group(1)), int(m.group(2)) + 1)}
        else:
            out |= set(re.findall(r"(?<!\d)\d{3}(?!\d)", part))
    return frozenset(out)


def typecode(name):
    if "guided" in name.lower():
        return "AntleredNRGuided"
    return re.sub(r"[^A-Za-z]+", "", name.replace("Mule Deer", "").replace("Elk", "").replace("Antelope", ""))


def start_doy(season):
    m = re.match(r"\s*([A-Za-z]{3})[a-z]*\.? (\d{1,2})", season or "")
    if not m or m.group(1).lower() not in MONTHS:
        return None
    return (MONTHS[m.group(1).lower()] - 1) * 31 + int(m.group(2))


def fnum(s):
    try:
        return float(str(s).replace(",", ""))
    except ValueError:
        return None


def main():
    draw = json.load(open(os.path.join(ROOT, "data", "draw", f"{ST}.json")))
    url = find_url()
    try:
        rows = sheet_rows(url)
    except Exception as e:
        print(f"NV harvest: could not read {url}: {e}; not writing a data file")
        sys.exit(1)
    years = collections.Counter(r.get("year") for r in rows)
    year = int(float(years.most_common(1)[0][0]))
    LOG.append(f"{url}: {len(rows)} rows, year {year}")

    # report hunts: R + NR pooled per (species, type, weapon, unit numbers, season)
    rep = collections.OrderedDict()
    skipped = collections.Counter()
    for r in rows:
        sp = SP.get(r.get("species", "").lower())
        name = r.get("hunt", "")
        if not sp:
            continue
        if SKIP.search(name):
            skipped[name] += 1
            continue
        w = WEAPON.get(r.get("weapon", ""))
        afield, succ = fnum(r.get("hunters afield")), fnum(r.get("successful hunters"))
        if not w or afield is None:
            skipped[f"{name} ({r.get('weapon')})"] += 1
            continue
        key = (sp, typecode(name), w, unit_nums(r.get("unit group", "")), r.get("season", ""))
        a = rep.setdefault(key, {"hunters": 0, "harvest": 0, "days": 0.0, "dn": 0, "ug": r.get("unit group"), "name": name})
        a["hunters"] += int(afield)
        a["harvest"] += int(succ or 0)
        d = fnum(r.get("hunt days"))
        if d is not None and afield:
            a["days"] += d * afield
            a["dn"] += int(afield)
    LOG.append(f"{len(rep)} report hunts for deer/elk/antelope after pooling residencies; skipped special hunt types: "
               + ", ".join(f"{k} x{v}" for k, v in sorted(skipped.items())))

    # draw hunts that ran in `year`
    cands = collections.defaultdict(list)
    for h in draw["hunts"]:
        if str(year) not in h["years"]:
            continue
        parts = h["id"].split("-")
        nums = frozenset(n for u in h["units"] for n in re.findall(r"(?<!\d)\d{3}(?!\d)", u))
        s = h.get("season") or {}
        doy = None
        if s.get("y") == year and s.get("r"):
            mo, d = s["r"][0][1].split("-")
            doy = (int(mo) - 1) * 31 + int(d)
        cands[(h["species"], parts[1], h["weapon"], nums)].append((doy, h["id"]))

    by_hunt, unmatched, taken = {}, [], set()
    groups = collections.defaultdict(list)
    for key, a in rep.items():
        groups[key[:4]].append((start_doy(key[4]), key, a))
    for gk, items in groups.items():
        cs = cands.get(gk, [])
        for doy, key, a in items:
            hid = None
            exact = [c for c in cs if c[0] is not None and doy is not None and abs(c[0] - doy) <= 3 and c[1] not in taken]
            if exact:
                hid = min(exact, key=lambda c: abs(c[0] - doy))[1]
            elif len(cs) == 1 and len(items) == 1 and cs[0][1] not in taken:
                hid = cs[0][1]      # only one hunt of this type/weapon/unit group on both sides
            if hid is None or a["hunters"] <= 0:
                if a["hunters"] > 0:
                    unmatched.append(f"{key[0]} {a['name']} {key[2]} [{a['ug']}] {key[4]}")
                continue
            taken.add(hid)
            rec = {"y": year, "hunters": a["hunters"], "harvest": a["harvest"],
                   "success": round(min(1.0, a["harvest"] / a["hunters"]), 3)}
            if a["dn"]:
                rec["days"] = round(a["days"] / a["dn"], 1)
            by_hunt[hid] = rec
    LOG.append(f"{len(by_hunt)} draw hunts matched; {len(unmatched)} report hunts with hunters not matched to a "
               f"{year} draw hunt: " + "; ".join(unmatched[:60]))
    for sp in "DEP":
        cur = [h for h in draw["hunts"] if h["species"] == sp and str(year) in h["years"] and h.get("sex") != "female"]
        hit = sum(1 for h in cur if h["id"] in by_hunt)
        miss = [h["id"] for h in cur if h["id"] not in by_hunt]
        LOG.append(f"species {sp}: {hit}/{len(cur)} antlered/either-sex draw hunts of {year} have harvest data"
                   + (f"; without: {miss[:40]}" if miss else ""))
    LOG.append("hunters = Hunters Afield (hunt survey respondents who hunted; NDOW survey rate is ~95-100%), "
               "harvest = Successful Hunters, resident + nonresident pooled; NR guided deer hunts kept separate.")
    if not by_hunt:
        print("NV harvest: nothing matched; not writing a data file\n" + "\n".join(LOG))
        sys.exit(1)
    out = {"state": ST, "generated": datetime.date.today().isoformat(), "sources": [url], "log": LOG,
           "by_hunt": dict(sorted(by_hunt.items())), "by_unit": {}}
    os.makedirs(os.path.join(ROOT, "data", "harvest"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "data", "harvest", f"{ST}.json"), "w"), separators=(",", ":"))
    print("\n".join(LOG))


if __name__ == "__main__":
    main()
