"""Oregon (ODFW) big game harvest -> data/harvest/OR.json

Source: ODFW harvest summary PDFs listed on https://myodfw.com/articles/big-game-hunting-harvest-statistics
("<year> Any Legal Weapon / Archery / Muzzleloader Buck Deer Harvest", same three for elk, "Antlerless Deer
Harvest", "Pronghorn Harvest"), estimates from mandatory harvest reporting. Each PDF lists, per zone and wildlife
management unit, one line per hunt hunted there: [unit] <hunt number> <hunt name> Total Hunters, Days Hunted,
harvest columns, Harvest Total, Success %.

by_hunt: a controlled hunt can span several units, so its unit lines are added up (hunters, harvest, days) per
hunt number; the number is the id used in data/draw/OR.json. success = harvest / hunters of the summed lines.
by_unit: "<species>|<any|archery|muzzleloader>|<unit>": per unit, all general-season lines plus the controlled
hunts of that weapon file that are antlered / either-sex hunts in the draw data (antlerless and youth hunts left
out). Unit = the draw data's unit name when the WMU name matches one, else the WMU name as ODFW prints it.
"""
import collections, datetime, io, json, os, re, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ST = "OR"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) west-draw-planner/1.0"}
INDEX = "https://myodfw.com/articles/big-game-hunting-harvest-statistics"
BASE = "https://myodfw.com/sites/default/files/2026-04/"
# name, link-text pattern on the index page, species, weapon, in by_unit?, known url (2025 season)
FILES = [
    ("Buck_Deer_Any_Legal_Weapon_Harvest_Summary", r"any legal weapon buck deer harvest", "D", "any", True),
    ("Buck_Deer_Archery_Harvest_Summary", r"archery buck deer harvest", "D", "archery", True),
    ("Buck_Deer_Muzzleloader_Harvest_Summary", r"muzzleloader buck deer harvest", "D", "muzzleloader", True),
    ("Antlerless_Deer_Harvest_Summary", r"^\d{4} antlerless deer harvest", "D", "any", False),
    ("Elk_Any_Legal_Weapon_Harvest_Summary", r"any legal weapon elk harvest", "E", "any", True),
    ("Elk_Archery_Harvest_Summary", r"archery elk harvest", "E", "archery", True),
    ("Elk_Muzzleloader_Harvest_Summary", r"muzzleloader elk harvest", "E", "muzzleloader", True),
    ("Pronghorn_Harvest_Summary", r"pronghorn harvest", "P", "any", True),
]
CACHE = os.environ.get("HARVEST_CACHE")   # dev only: directory of pre-extracted text files
LOG = []
FIRST_DIGIT = {"D": "16", "E": "2", "P": "4"}
CODE = re.compile(r"^\d{3}[A-Z]{0,2}\d?$")
ZONES = {"northwest", "southwest", "central", "columbia", "northeast", "southeast", "south central"}
# where a general-season name starts on a line without a hunt number
GENERAL = re.compile(r"\b((?:Western |Eastern )?General\b|Coast \d|West Cascade|Rocky Mtn|Eastern Elk|Western Elk|Early Bow|Late Bow|Bow Deer|"
                     r"Bow Elk|Any Legal Weapon Western|Western Deer|\d(?:st|nd) season)")


def get(url):
    err = None
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url.replace(" ", "%20"), headers=UA), timeout=180) as r:
                return r.read()
        except Exception as e:
            err = e
            time.sleep(5 * (i + 1))
    raise err


def find_urls():
    """{name: url} for the newest year on the index page; known 2025-season urls as fallback"""
    urls = {f[0]: BASE + f[0] + ".pdf" for f in FILES}
    if CACHE:
        return urls
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(get(INDEX), "html.parser")
        links = []
        for a in soup.find_all("a", href=True):
            t = re.sub(r"\s+", " ", a.get_text(" ", strip=True))
            m = re.match(r"(20\d\d) ", t)
            if m and a["href"].lower().endswith(".pdf") and "public vs private" not in t.lower():
                links.append((int(m.group(1)), t.lower(), urllib.request.urljoin(INDEX, a["href"])))
        if links:
            top = max(y for y, _, _ in links)
            n = 0
            for name, pat, *_ in FILES:
                hit = [u for y, t, u in links if y == top and re.search(pat, t)]
                if hit:
                    urls[name] = hit[0]
                    n += 1
            LOG.append(f"{INDEX}: newest harvest year {top}, {n}/{len(FILES)} summary links found")
    except Exception as e:
        LOG.append(f"index page not read ({e}); using known urls")
    return urls


def pdf_text(name, url):
    if CACHE:
        return open(os.path.join(CACHE, name + ".txt")).read()
    import pdfplumber
    with pdfplumber.open(io.BytesIO(get(url))) as pdf:
        return "\n".join((p.extract_text(x_tolerance=1.5) or "") for p in pdf.pages)


def columns(header):
    """numeric column names, in order, from the table header line"""
    h = header.split("Season/Tag/Hunt", 1)[1]
    h = re.sub(r"Days ?Hunted", " DAYS ", h)
    h = re.sub(r"Harvest ?Total", " HARV ", h)
    h = re.sub(r"Total ?(Bull|Buck)(?!s)", " MALE ", h)
    h = re.sub(r"Success ?%", " ", h)
    h = re.sub(r"\d\+? ?pt\+?", " PT ", h)
    h = re.sub(r"\bTotal\b", " HUNTERS ", h)
    return h.split()


def norm(u):
    u = u.lower().replace("mountains", "mtns").replace("mountain", "mtn").replace("mount ", "mt ").replace("creek", "cr")
    return re.sub(r"[^a-z0-9]", "", u)


def parse_file(txt, sp):
    """-> year, rows [(unit object, code or None, hunt name, hunters, days, harvest)], unparsed lines"""
    m = re.search(r"\b(20\d\d) Estimated", txt)
    year = int(m.group(1)) if m else None
    cols, rows, bad = None, [], []
    unit, after_break = None, True
    for line in txt.splitlines():
        line = line.strip()
        if not line or line.startswith("=====") or line.startswith("URL:"):
            continue
        if "Season/Tag/Hunt" in line:
            if cols is None:
                cols = columns(line)
            continue
        t = line.split()
        if not re.fullmatch(r"\d+%", t[-1]):
            low = line.lower()
            if low in ("controlled", "general"):
                after_break = True
            elif re.fullmatch(r"[A-Za-z][A-Za-z .-]*", line) and cols and not re.match(r"(Name|Type|Table|Reports|Survey)\b", line):
                if after_break and low in ZONES:
                    after_break = False        # zone heading
                elif unit is not None and not after_break:
                    unit["parts"].append(line)  # wrapped unit name ("Saddle" / "Mountain")
            continue
        if cols is None:
            continue
        if "Total" in line and re.search(r"Zone Total|Grand Total", line):
            after_break = True
            unit = None
            continue
        n = len(cols)
        nums = []
        for x in reversed(t[:-1]):
            if not re.fullmatch(r"\d+", x):
                break
            nums.insert(0, x)
        if len(nums) < n:
            # blank cells: usable only for a 0% line (harvest 0) when hunters and days are the first two columns
            k = len(nums)
            if k and len(t) - 2 - k >= 0 and t[len(t) - 2 - k] == "No.":
                nums = nums[1:]            # the number of "... No. 2" belongs to the hunt name
            if t[-1] != "0%" or cols[:2] != ["HUNTERS", "DAYS"] or len(nums) < 2:
                bad.append(line)
                continue
            head = t[:len(t) - 1 - len(nums)]
            vals = [int(nums[0]), int(nums[1])] + [0] * (n - 2)
        else:
            vals = [int(x) for x in nums[-n:]]
            head = t[:len(t) - 1 - n]
        ci = next((i for i, x in enumerate(head) if CODE.match(x) and x[0] in FIRST_DIGIT[sp] and i + 1 < len(head)
                   and not re.fullmatch(r"\d+", head[i + 1]) and (i == 0 or head[i - 1] != "w/")), None)
        if ci is not None:
            uname, code, hname = " ".join(head[:ci]), head[ci], " ".join(head[ci + 1:])
        else:
            hs = " ".join(head)
            g = GENERAL.search(hs)
            if not g:
                if hs:
                    bad.append(line)
                continue
            uname, code, hname = hs[:g.start()].strip(), None, hs[g.start():]
        if uname:
            unit = {"parts": [uname]}
        if unit is None:
            bad.append(line)
            continue
        after_break = False
        rows.append((unit, code, hname, vals[cols.index("HUNTERS")], vals[cols.index("DAYS")], vals[cols.index("HARV")]))
    return year, rows, bad


def unit_name(u):
    s = " ".join(u["parts"])
    return re.sub(r"- (?=[a-z])", "", s)      # "Upper De- schutes" -> "Upper Deschutes"


def finish(a, year):
    if a["hunters"] <= 0:
        return None
    r = {"y": year, "hunters": a["hunters"], "harvest": a["harvest"],
         "success": round(min(1.0, a["harvest"] / a["hunters"]), 3)}
    if a["days"] >= a["hunters"]:   # a few lines print fewer days than hunters (ODFW data gap): no days then
        r["days"] = round(a["days"] / a["hunters"], 1)
    return r


def main():
    draw = json.load(open(os.path.join(ROOT, "data", "draw", f"{ST}.json")))
    hunts = {h["id"]: h for h in draw["hunts"]}
    draw_units = {}
    for h in draw["hunts"]:
        for u in h["units"]:
            draw_units.setdefault(norm(u), u)
    urls = find_urls()
    acc_h = collections.defaultdict(lambda: {"hunters": 0, "harvest": 0, "days": 0})
    acc_u = collections.defaultdict(lambda: {"hunters": 0, "harvest": 0, "days": 0})
    sp_of_code, years, sources = {}, set(), []
    for name, _, sp, weapon, in_unit in FILES:
        url = urls[name]
        try:
            txt = pdf_text(name, url)
        except Exception as e:
            LOG.append(f"FAIL {url}: {e}")
            continue
        year, rows, bad = parse_file(txt, sp)
        if not rows or not year:
            LOG.append(f"{url}: no rows parsed")
            continue
        years.add(year)
        sources.append(url)
        codes = set()
        for unit, code, hname, hunters, days, harv in rows:
            if code:
                codes.add(code)
                sp_of_code[code] = sp
                a = acc_h[code]
                a["hunters"] += hunters; a["harvest"] += harv; a["days"] += days
            h = hunts.get(code) if code else None
            if in_unit and (code is None or (h and h["species"] == sp and h.get("sex") != "female")):
                un = unit_name(unit)
                w = h["weapon"] if (h and sp == "P" and h.get("weapon") in ("any", "archery", "muzzleloader")) else weapon
                a = acc_u[(sp, w, draw_units.get(norm(un), un))]
                a["hunters"] += hunters; a["harvest"] += harv; a["days"] += days
        LOG.append(f"{url}: year {year}, {len(rows)} unit x hunt lines, {len(codes)} hunt numbers, "
                   f"{sum(1 for r in rows if r[1] is None)} general-season lines, {len(bad)} lines not parsed"
                   + (f": {bad[:5]}" if bad else ""))
    if len(years) != 1:
        print(f"OR harvest: expected one harvest year, got {sorted(years)}; not writing a data file\n" + "\n".join(LOG))
        sys.exit(1)
    year = years.pop()
    by_hunt, not_in_draw = {}, []
    for code, a in acc_h.items():
        h = hunts.get(code)
        if not h or h["species"] != sp_of_code[code]:
            not_in_draw.append(code)
            continue
        r = finish(a, year)
        if r:
            by_hunt[code] = r
    by_unit, known_u = {}, 0
    for (sp, w, un), a in acc_u.items():
        r = finish(a, year)
        if r:
            by_unit[f"{sp}|{w}|{un}"] = r
            known_u += norm(un) in draw_units
    LOG.append(f"{len(acc_h)} hunt numbers in the reports; {len(by_hunt)} are hunts in data/draw/OR.json; not in the draw "
               f"data (youth 'T' hunts, damage, retired): {len(not_in_draw)} e.g. {sorted(not_in_draw)[:25]}")
    newest = max(max(h["years"]) for h in hunts.values())
    for sp in "DEP":
        for yy in sorted({newest, str(year)}, reverse=True):
            cur = [h for h in hunts.values() if h["species"] == sp and max(h["years"]) == yy and h.get("sex") != "female"]
            hit = sum(1 for h in cur if h["id"] in by_hunt)
            LOG.append(f"species {sp}: {hit}/{len(cur)} antlered/either-sex draw hunts last drawn in {yy} have {year} harvest data")
    LOG.append(f"by_unit: {len(by_unit)} species x weapon x unit entries ({known_u} use a unit name found in the draw data); "
               "sums general-season lines and antlered/either-sex controlled hunts of that weapon in the unit; elk "
               "'any' includes spike-only and either-sex hunts; hunters of a multi-unit hunt are counted in each unit "
               "they hunted (as ODFW reports them).")
    LOG.append("Eastern Oregon mule deer hunts were renumbered for 2026 (herd-range hunts such as AD101): those new ids "
               f"have no {year} harvest line; {year} harvest is attached to the old hunt numbers still in the draw data.")
    if not by_hunt:
        print("OR harvest: nothing matched; not writing a data file\n" + "\n".join(LOG))
        sys.exit(1)
    out = {"state": ST, "generated": datetime.date.today().isoformat(), "sources": sources, "log": LOG,
           "by_hunt": dict(sorted(by_hunt.items())), "by_unit": dict(sorted(by_unit.items()))}
    os.makedirs(os.path.join(ROOT, "data", "harvest"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "data", "harvest", f"{ST}.json"), "w"), separators=(",", ":"))
    print("\n".join(LOG))


if __name__ == "__main__":
    main()
