"""Wyoming (WGFD) elk / deer / antelope harvest success by hunt area and license type.

Source: WGFD annual species harvest reports (PDF, "<year> Harvest report" links per species on
https://wgfd.wyo.gov/hunting-trapping/harvest-reports-surveys). Tables used:

  "Harvest Statistics by Hunt Area" (elk Table 3, antelope Table 3, deer Table 7 mule deer / Table 8 white-tailed):
      1BlackHills                                   <- hunt area number + name
      1 97 47 12 4 2 65 1,300 67.0 20.0 99          <- license type, active licenses, harvest by class, total
      (129) 6 158 0 0 60 8 68 732 43.0 10.8 825        harvest, hunter days, success %, days/harvest, licenses sold;
      GEN 302 139 4 13 0 156 1,285 51.7 8.2            "(129)" = license also valid in area 129 (cross area)
      Total 169 47 12 25 14 98 1,767 58.0 18.0      <- all active hunters in the area
  "Harvest Statistics by Nonresident General Region" (NR general licence regions).

Output
  by_hunt  "<E|D|P>-<area:03d>-<type>" (and the same id + "-S" for the nonresident special-price twin when it is
           in data/draw/WY.json): hunters = active licenses of that type, harvest = total harvest (all classes the
           licence allows), success = harvest / active licenses, days = hunter days / active licenses.
           Cross-area licence types ("x_area": true) are summed over the areas the licence is valid in and written
           to each of them: harvest is exact, hunters = min(sum of per-area active licences, licences sold) because
           a hunter who used two of the areas is counted in each, so success there is a floor.
           "<E|D>-<region>-GEN": nonresident general region rows.
           "E-GEN-GEN" / "D-GEN-GEN": statewide general licence harvest and active success from the ten-year
           table; hunters there is harvest / success (flagged "derived": true), residents + nonresidents.
  by_unit  "<E|D|P>|any|<area>": the area's "Total" row = every active hunter in the area, all licence types and
           sexes; "gen" inside it = the general-licence row for that area when there is one.
  Deer: mule deer and white-tailed deer are tabulated separately with separate active-licence counts. The mule
  deer row is used unless the licence/area had more active white-tailed hunters (then "wt": true), or only
  appears in the white-tailed table.
"""
import datetime, io, json, os, re, sys
import requests, pdfplumber

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}
LOG = []
INDEX = "https://wgfd.wyo.gov/hunting-trapping/harvest-reports-surveys"
# 2025-season reports; used when the index page cannot be read or its links do not identify themselves.
KNOWN = {"E": "https://wgfd.wyo.gov/media/33482/download",
         "D": "https://wgfd.wyo.gov/media/33467/download",
         "P": "https://wgfd.wyo.gov/media/33375/download"}
NAMES = {"E": "Elk", "D": "Deer", "P": "Antelope"}
NCLS = {"E": 4, "D": 3, "P": 3}          # harvest class columns before "Total"
NUM = r"-?[\d,]+(?:\.\d+)?|-|Inf|NA"
ROW = re.compile(rf"^(?:\(([\d,\s]+)\)\s*)?(\d|GEN)\s+((?:(?:{NUM})\s+)+(?:{NUM}))$")
TOT = re.compile(rf"^Total\s+((?:(?:{NUM})\s+)+(?:{NUM}))$")
AREA = re.compile(r"^(\d{1,3})\s?([A-Za-z].*)$")
REGION = re.compile(rf"^NR\s?(?:Region\s?)?([A-Za-z]+)\s+((?:(?:{NUM})\s+)+(?:{NUM}))$")


def get(url):
    r = requests.get(url, headers=UA, timeout=300)
    r.raise_for_status()
    return r


def f(s):
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def candidates(sp):
    """Report URLs to try, newest first: links labelled '<year> Harvest report' whose file name names the species."""
    out = [KNOWN[sp]]
    try:
        html = get(INDEX).text
        links = re.findall(r'href="(/media/\d+/download)[^"]*"[^>]*>\s*(20\d\d)\s+Harvest\s+report', html, flags=re.I)
        newest = max(int(y) for _, y in links)
        fresh = ["https://wgfd.wyo.gov" + h for h, y in links if int(y) == newest and newest > 2025]
        out = fresh + out          # a newer season than the known one: probe those links first
    except Exception as e:
        LOG.append(f"{sp}: index page not used ({e})")
    seen, res = set(), []
    for u in out:
        if u not in seen:
            seen.add(u); res.append(u)
    return res


def classify(title):
    t = title.replace(" ", "")
    wt = "White-Tailed" in t
    if "HarvestStatisticsbyHuntArea" in t:
        return ("area", "wt" if wt else "main")
    if "HarvestStatisticsbyNonresidentGeneralRegion" in t:
        return ("region", "wt" if wt else "main")
    if "Ten-yearComparison" in t:
        return ("ten", "wt" if wt else ("total" if "TotalDeer" in t else "main"))
    return (None, None)


def stat(tokens, sp):
    """tokens after the type: active, classes..., total, days, success%, days/harvest[, sold]."""
    n = NCLS[sp]
    if len(tokens) < n + 4:
        return None
    v = [f(x) for x in tokens]
    active, total, days, pct = v[0], v[n + 1], v[n + 2], v[n + 3]
    if active is None or total is None:
        return None
    sold = v[n + 5] if len(v) > n + 5 else None
    return {"hunters": active, "harvest": total, "days": days or 0.0, "pct": pct, "sold": sold}


def parse_pages(pages, sp):
    """-> rows[(variant, area, type)] = stat (+ 'cross'), totals[(variant, area)], regions[(variant, name)], general, bad"""
    rows, totals, regions, general, bad = {}, {}, {}, {}, []
    kind = var = area = None
    for text in pages:
        lines = [l.strip() for l in text.split("\n")]
        for i, line in enumerate(lines):
            if re.match(r"^Table\s?\d+\s?[:(]", line):
                nxt = lines[i + 1] if i + 1 < len(lines) else ""
                kind, var = classify(line + " " + nxt)
                area = None
                continue
            if kind == "ten" and var in ("main",):
                c = line.replace(" ", "")
                m = re.match(r"^(GeneralHarvest|ActiveGeneralSuccess)((?:[\d,.]+%?)+)$", c)
                if m:
                    last = line.split()[-1]
                    general[m.group(1)] = f(last.replace("%", ""))
                continue
            if kind == "area":
                m = ROW.match(line)
                if m and area is not None:
                    st = stat(m.group(3).split(), sp)
                    if st is None:
                        bad.append(line); continue
                    st["cross"] = [int(x) for x in re.findall(r"\d+", m.group(1) or "")]
                    rows[(var, area, m.group(2))] = st
                    continue
                m = TOT.match(line)
                if m and area is not None:
                    st = stat(m.group(1).split(), sp)
                    if st: totals[(var, area)] = st
                    else: bad.append(line)
                    continue
                m = AREA.match(line)
                if m and not ROW.match(line):
                    area = int(m.group(1)); continue
                if re.match(r"^(\(|\d|GEN\b)", line) and not re.fullmatch(r"\d+", line):
                    bad.append(line)
            elif kind == "region":
                m = REGION.match(line)
                if m:
                    st = stat(m.group(2).split(), sp)
                    if st: regions[(var, m.group(1))] = st
                    else: bad.append(line)
    return rows, totals, regions, general, bad


def rec(year, hunters, harvest, days=0.0, **extra):
    r = {"y": year, "hunters": int(round(hunters)), "harvest": int(round(harvest)),
         "success": round(harvest / hunters, 3)}
    if days:
        r["days"] = round(days / hunters, 1)
    r.update(extra)
    return r


def build(sp, year, rows, totals, regions, general, draw_ids):
    by_hunt, by_unit = {}, {}
    notes = {"x_area": 0, "x_capped": 0, "wt": 0, "over": []}

    def pick(key_main, key_wt, table):
        a, b = table.get(key_main), table.get(key_wt)
        if a and b:
            return (b, True) if b["hunters"] > a["hunters"] else (a, False)
        return (a, False) if a else ((b, True) if b else (None, False))

    keys = {(a, t) for (_, a, t) in rows}
    for a, t in sorted(keys):
        if t == "GEN":
            continue
        st, wt = pick(("main", a, t), ("wt", a, t), rows)
        v = "wt" if wt else "main"
        hunters, harvest, days, extra = st["hunters"], st["harvest"], st["days"], {}
        if st["cross"]:
            grp = [rows.get((v, x, t)) for x in st["cross"]]
            grp = [g for g in grp if g]
            hunters += sum(g["hunters"] for g in grp); harvest += sum(g["harvest"] for g in grp)
            days += sum(g["days"] for g in grp); extra["x_area"] = True
            sold = max([st["sold"] or 0] + [g["sold"] or 0 for g in grp])
            if sold and hunters > sold:          # people who hunted two of the areas are counted in each
                hunters = sold; notes["x_capped"] += 1
            notes["x_area"] += 1
        if hunters <= 0:
            continue
        if harvest > hunters:
            notes["over"].append(f"{sp}-{a:03d}-{t} harvest {harvest:g} > active {hunters:g}"); continue
        if wt:
            extra["wt"] = True; notes["wt"] += 1
        hid = f"{sp}-{a:03d}-{t}"
        by_hunt[hid] = rec(year, hunters, harvest, days, **extra)
        if hid + "-S" in draw_ids:
            by_hunt[hid + "-S"] = by_hunt[hid]
    for a in sorted({a for (_, a) in totals}):
        st, wt = pick(("main", a), ("wt", a), totals)
        if not st or st["hunters"] <= 0 or st["harvest"] > st["hunters"]:
            continue
        r = rec(year, st["hunters"], st["harvest"], st["days"], **({"wt": True} if wt else {}))
        g = rows.get(("wt" if wt else "main", a, "GEN"))
        if g and g["hunters"] > 0 and g["harvest"] <= g["hunters"]:
            r["gen"] = rec(year, g["hunters"], g["harvest"], g["days"])
        by_unit[f"{sp}|any|{a}"] = r
    for name in sorted({n for (_, n) in regions}):
        st, wt = pick(("main", name), ("wt", name), regions)
        if not st or st["hunters"] <= 0 or st["harvest"] > st["hunters"]:
            continue
        code = name[0].upper() if sp == "E" else name.upper()
        hid = f"{sp}-{code}-GEN"
        by_hunt[hid] = rec(year, st["hunters"], st["harvest"], st["days"], nr_only=True,
                           **({"wt": True} if wt else {}))
        if hid + "-S" in draw_ids:
            by_hunt[hid + "-S"] = by_hunt[hid]
    gh, gs = general.get("GeneralHarvest"), general.get("ActiveGeneralSuccess")
    if gh and gs and sp in ("E", "D"):
        by_hunt[f"{sp}-GEN-GEN"] = {"y": year, "hunters": int(round(gh / (gs / 100))), "harvest": int(gh),
                                    "success": round(gs / 100, 3), "derived": True}
    return by_hunt, by_unit, notes


def load_pdf(url, sp):
    data = get(url).content
    if data[:4] != b"%PDF":
        raise RuntimeError("not a PDF")
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        pages = [p.extract_text() or "" for p in pdf.pages]
    head = re.sub(r"\s+", "", " ".join(pages[:2])).upper()
    if NAMES[sp].upper() not in head[:400]:
        raise RuntimeError(f"not the {NAMES[sp]} report")
    m = re.search(r"(20\d\d)HARVESTREPORT", head) or re.search(r"(20\d\d)harvestreport", head, flags=re.I)
    if not m:
        raise RuntimeError("season year not found on the title pages")
    return pages, int(m.group(1))


def parse():
    by_hunt, by_unit, sources = {}, {}, []
    try:
        hunts = json.load(open(os.path.join(ROOT, "data", "draw", "WY.json")))["hunts"]
    except Exception as e:
        hunts = []; LOG.append(f"draw data not readable: {e}")
    draw_ids = {h["id"] for h in hunts}
    for sp in ("E", "D", "P"):
        best = None
        for url in candidates(sp):
            try:
                pages, year = load_pdf(url, sp)
            except Exception as e:
                if url == KNOWN[sp]: LOG.append(f"{sp}: FAILED {url}: {e}")
                continue
            if best is None or year > best[1]:
                best = (url, year, pages)
        if not best:
            LOG.append(f"{sp}: no harvest report could be read"); continue
        url, year, pages = best
        rows, totals, regions, general, bad = parse_pages(pages, sp)
        bh, bu, notes = build(sp, year, rows, totals, regions, general, draw_ids)
        if len(bh) < 30:
            LOG.append(f"{sp} {year}: {url}: only {len(bh)} licence types parsed, skipped"); continue
        by_hunt.update(bh); by_unit.update(bu); sources.append(url)
        LOG.append(f"{sp} {year}: {url} -> {len(rows)} area/type rows, {len(bh)} by_hunt ids, {len(bu)} areas, "
                   f"{len(regions)} NR general region rows; {notes['x_area']} cross-area licence types summed, "
                   f"{notes['wt']} from the white-tailed table, {len(bad)} unparsed lines")
        LOG.append(f"  {notes['x_capped']} cross-area licence types had more per-area active licences than licences "
                   f"sold; hunters capped at licences sold")
        for o in notes["over"][:20]:
            LOG.append(f"  skipped: {o}")
        for b in bad[:50]:
            LOG.append(f"  unparsed: {b}")
    LOG.append("hunters = active licences (licence holders who hunted); success = total harvest / active licences; "
               "'-S' ids repeat the regular type (same licence, nonresident special price); GEN-GEN hunters derived "
               "from published general harvest and active general success (residents + nonresidents)")
    cur = [h for h in hunts if max(h["years"]) >= "2025"]
    ant = [h for h in cur if h.get("sex") in ("male", "either")]
    LOG.append(f"matched {sum(h['id'] in by_hunt for h in cur)}/{len(cur)} current draw hunts "
               f"({sum(h['id'] in by_hunt for h in ant)}/{len(ant)} antlered/either-sex)")
    for sp in ("E", "D", "P"):
        a = [h for h in ant if h["species"] == sp]
        LOG.append(f"  {sp}: {sum(h['id'] in by_hunt for h in a)}/{len(a)} antlered/either-sex draw hunts matched")
    LOG.append(f"  unmatched antlered/either-sex (first 60): {[h['id'] for h in ant if h['id'] not in by_hunt][:60]}")
    return {"state": "WY", "generated": datetime.date.today().isoformat(), "sources": sources, "log": LOG,
            "by_hunt": by_hunt, "by_unit": by_unit}


if __name__ == "__main__":
    out = parse()
    if not out["by_hunt"]:
        print("\n".join(LOG)); sys.exit("WY harvest: nothing parsed, no file written")
    d = os.path.join(ROOT, "data", "harvest"); os.makedirs(d, exist_ok=True)
    json.dump(out, open(os.path.join(d, "WY.json"), "w"), separators=(",", ":"))
    print("\n".join(LOG))
