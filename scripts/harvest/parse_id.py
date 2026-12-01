"""Idaho (IDFG) harvest statistics -> data/harvest/ID.json

Source: Idaho Hunt Planner harvest statistics pages (server-rendered HTML tables):
  https://idfg.idaho.gov/ifwis/huntplanner/stats/?season=controlled&game=<deer|elk|pronghorn>&yr=<Y>
     one row per controlled hunt number: TakeMethod, Area, Hunters, Harvest, Success%, Days (total hunter days)
  https://idfg.idaho.gov/ifwis/huntplanner/stats/?season=general&game=<deer|elk>&yr=<Y>
     one row per unit and take method (Any Weapon / Archery / Muzzleloader / All Weapons Combined)

by_hunt: Idaho renumbers controlled hunts every year; data/draw/ID.json keeps each year's number in
years[<Y>].hunt and uses the newest number as the hunt id. Harvest rows of year Y are matched on years[Y].hunt and
stored under our hunt id.
by_unit: general seasons, "<species>|<any|archery|muzzleloader>|<unit>" ("any" = the Any Weapon general season).
General-season rows are all harvest for that take method (IDFG does not split hunters by antlered / antlerless).
days = total days / hunters.
"""
import datetime, json, os, re, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ST = "ID"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
URL = "https://idfg.idaho.gov/ifwis/huntplanner/stats/?season=%s&game=%s&yr=%d"
GAMES = {"D": "deer", "E": "elk", "P": "pronghorn"}
WEAPON = {"any weapon": "any", "archery": "archery", "muzzleloader": "muzzleloader"}
CACHE = os.environ.get("HARVEST_CACHE")   # dev only: directory of pre-extracted tables
LOG = []


def get(url):
    err = None
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                return r.read()
        except Exception as e:
            err = e
            time.sleep(6 * (i + 1))
    raise err


def table(season, game, year):
    """rows of the statistics table as dicts keyed by normalised header (hunt, takemethod, area, unit, hunters...)"""
    if CACHE:
        p = os.path.join(CACHE, f"{game}_{season}_{year}.txt")
        if not os.path.exists(p):
            return []
        grid = [l.split("\t") for l in open(p).read().split("\n") if "\t" in l]
    else:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(get(URL % (season, game, year)), "html.parser")
        grid = []
        for t in soup.find_all("table"):
            for tr in t.find_all("tr"):
                grid.append([c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])])
            time.sleep(1)
    rows, head = [], None
    for g in grid:
        norm = [re.sub(r"[^a-z]", "", c.lower()) for c in g]
        if "hunters" in norm and "harvest" in norm:
            head = norm
            continue
        if head and len(g) >= len(head) - 1:
            rows.append(dict(zip(head, g)))
    return rows


def units_of(area):
    """same unit extraction as scripts/draw/parse_id.py"""
    out = []
    for part in re.split(r"[,&/;]|\band\b", area or ""):
        m = re.match(r"\s*(\d{1,2}[A-C]?)(?:-\d+)?[A-Z]?\s*$", part)
        if m and m.group(1) not in out:
            out.append(m.group(1))
    return out or [(area or "").strip()]


def weapon_of(method):
    m = (method or "").lower()
    if "archery" in m:
        return "archery"
    if "muzzle" in m:
        return "muzzleloader"
    if "any" in m:
        return "any"
    return "other"


def num(s):
    s = (s or "").replace(",", "").strip()
    return int(s) if re.fullmatch(r"\d+", s) else None


def rec(r, year):
    hunters, harvest, days = num(r.get("hunters")), num(r.get("harvest")), num(r.get("days"))
    if not hunters or harvest is None:
        return None
    out = {"y": year, "hunters": hunters, "harvest": harvest, "success": round(min(1.0, harvest / hunters), 3)}
    if days:
        out["days"] = round(days / hunters, 1)
    return out


def latest(season, game):
    this = datetime.date.today().year
    for y in range(this, this - 4, -1):
        try:
            rows = table(season, game, y)
        except Exception as e:
            LOG.append(f"FAIL {URL % (season, game, y)}: {e}")
            continue
        ok = [r for r in rows if num(r.get("hunters"))]
        # a season still being reported shows few rows: need a reasonably complete table
        if len(ok) >= 20:
            return y, rows
    return None, []


def main():
    draw = json.load(open(os.path.join(ROOT, "data", "draw", f"{ST}.json")))
    hunts = [h for h in draw["hunts"]]
    by_hunt, by_unit, sources = {}, {}, []
    newest = max(max(h["years"]) for h in hunts)
    for sp, game in GAMES.items():
        y, rows = latest("controlled", game)
        if not y:
            LOG.append(f"{game} controlled: no statistics table found")
            continue
        url = URL % ("controlled", game, y)
        sources.append(url)
        stats = {}
        for r in rows:
            k = (r.get("hunt") or "").strip()
            v = rec(r, y)
            if k and v:
                stats[k] = (v, r.get("takemethod"), r.get("area"))
        # hunt ids are not unique in the draw data (a retired hunt can carry a number that a current hunt now
        # uses): harvest is attached to the hunt that most recently used the id
        mine = {}
        for h in hunts:
            if h["species"] != sp:
                continue
            o = mine.get(h["id"])
            if o is None or (max(h["years"]), len(h["years"])) > (max(o["years"]), len(o["years"])):
                mine[h["id"]] = h
        used, loose = set(), 0
        for h in mine.values():
            n = (h["years"].get(str(y)) or {}).get("hunt")
            if n and n in stats:
                by_hunt[h["id"]] = stats[n][0]
                used.add(n)
            elif not n and h["id"] in stats:
                # hunt not linked to year y in the draw data (area renamed, e.g. 38 -> 38-1) but the same hunt
                # number had the same unit(s) and weapon in y: same hunt
                v, method, area = stats[h["id"]]
                if units_of(area) == h["units"] and weapon_of(method) == h.get("weapon"):
                    by_hunt[h["id"]] = v
                    used.add(h["id"])
                    loose += 1
        cur = [h for h in mine.values() if newest in h["years"] and h.get("sex") != "female"]
        hit = sum(1 for h in cur if h["id"] in by_hunt)
        LOG.append(f"{url}: {len(rows)} rows, {len(stats)} hunts with hunters; {len(used)} matched to draw hunts via "
                   f"their {y} hunt number ({loose} of them by unchanged number + unit + weapon); {hit}/{len(cur)} "
                   f"current ({newest}) antlered/either-sex draw hunts matched; report hunts not in the draw data "
                   f"(unlimited, youth, landowner, extra...): {len(stats) - len(used)}")
    for sp, game in (("D", "deer"), ("E", "elk")):
        y, rows = latest("general", game)
        if not y:
            LOG.append(f"{game} general: no statistics table found")
            continue
        url = URL % ("general", game, y)
        sources.append(url)
        n = 0
        for r in rows:
            w = WEAPON.get((r.get("takemethod") or "").strip().lower())
            unit = (r.get("unit") or "").strip()
            v = rec(r, y)
            if w and unit and v:
                by_unit[f"{sp}|{w}|{unit}"] = v
                n += 1
        LOG.append(f"{url}: {len(rows)} rows, {n} unit x take-method entries (Any Weapon -> any; 'All Weapons "
                   f"Combined' rows not stored); general seasons include antlerless harvest where the season allows it")
    LOG.append("pronghorn has no general season statistics (controlled hunts only); unlimited archery pronghorn "
               "hunts are in the report but not in the draw data")
    if not by_hunt and not by_unit:
        print("ID harvest: nothing parsed; not writing a data file\n" + "\n".join(LOG))
        sys.exit(1)
    out = {"state": ST, "generated": datetime.date.today().isoformat(), "sources": sources, "log": LOG,
           "by_hunt": dict(sorted(by_hunt.items())), "by_unit": dict(sorted(by_unit.items()))}
    os.makedirs(os.path.join(ROOT, "data", "harvest"), exist_ok=True)
    json.dump(out, open(os.path.join(ROOT, "data", "harvest", f"{ST}.json"), "w"), separators=(",", ":"))
    print("\n".join(LOG))


if __name__ == "__main__":
    main()
