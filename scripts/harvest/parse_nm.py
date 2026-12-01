"""New Mexico harvest success by hunt code.

Source: NMDGF annual "<season> Elk / Deer / Pronghorn Harvest Report" PDFs (mandatory hunter harvest reporting),
linked from https://wildlife.dgf.nm.gov/hunting/harvest-reporting-information/. One row per hunt code:
licenses sold, hunters reporting, [estimated hunters,] success rate, estimated harvest (bucks/bulls, does/cows),
satisfaction, days hunted. NMDGF computes the success rate from licensed hunters who reported going afield.

Layout notes
  * Deer and pronghorn list each GMU as a Public block and a Private block (private-land licences sold under
    the same or a neighbouring hunt code). The Public/Private label is printed once, vertically centred on its
    block, so rows are assigned to a label by geometry. Draw licences are the Public rows; those are used.
  * Elk lists public draw hunts with their hunt code; private-land (E-PLUS) rows carry no code and are ignored.
    The elk table has rotated margin text that breaks plain text extraction, so every file is rebuilt from
    character positions instead of extract_text().
  * Elk has no "estimated hunters" column: `hunters` = licenses sold for elk (stated in log).
Hunt codes are our hunt ids (data/draw/NM.json). A code is dropped when the report's hunt dates or bag limit
show it was a different hunt that season (NMDGF renumbers when hunts are added).
"""
import io, json, os, re, sys, datetime, requests
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOG = []
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
INDEX = "https://wildlife.dgf.nm.gov/hunting/harvest-reporting-information/"
KNOWN = {  # fallback when the index page can't be read: species -> (season start year, url)
    "elk": (2025, "https://wildlife.dgf.nm.gov/download/2025-2026-elk-harvest-report/?wpdmdl=55155"),
    "deer": (2025, "https://wildlife.dgf.nm.gov/download/2025-2026-deer-harvest-report/?wpdmdl=55156"),
    "pronghorn": (2025, "https://wildlife.dgf.nm.gov/download/2025-2026-pronghorn-harvest-report/?wpdmdl=55149"),
}
CODE = re.compile(r"^(ELK|DER|ANT)-\d-\d{3}$")
NUMS = re.compile(r"(?:^| )([A-Z][A-Za-z0-9/-]*) (\d[\d,]*) (\d[\d,]*) (\d+)% (?:(\d[\d,]*) )?(\d+)% (\d[\d,]*) (\d[\d,]*) (\d+(?:\.\d+)?) (\d+(?:\.\d+)?)(?: |$)")
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}


def discover():
    """Newest report per species from the NMDGF harvest-reporting page (falls back to KNOWN)."""
    out = dict(KNOWN)
    try:
        html = requests.get(INDEX, headers=UA, timeout=120).text
        for y, _, sp, wid in re.findall(r"/download/(20\d\d)[-_](20\d\d)[-_](elk|deer|pronghorn)-harvest-report/\?wpdmdl=(\d+)", html, re.I):
            sp = sp.lower()
            if int(y) > out[sp][0]:
                out[sp] = (int(y), f"https://wildlife.dgf.nm.gov/download/{y}-{int(y) + 1}-{sp}-harvest-report/?wpdmdl={wid}")
    except Exception as e:
        LOG.append(f"index page unreadable ({e!r}); using known report list")
    return out


def page_chars(url):
    import pdfplumber
    r = requests.get(url, headers=UA, timeout=180); r.raise_for_status()
    if r.content[:4] != b"%PDF": raise ValueError(f"not a PDF ({r.headers.get('Content-Type')})")
    with pdfplumber.open(io.BytesIO(r.content)) as pdf:
        return [[(c["text"], c["x0"], c["x1"], c["top"], c["bottom"], c.get("upright", True), c["size"]) for c in p.chars] for p in pdf.pages]


def lines(chars):
    """Upright characters -> [(y, [token, ...])]: rows clustered on vertical centre, tokens split on x gaps."""
    cs = sorted((c for c in chars if c[5] and c[0].strip()), key=lambda c: ((c[3] + c[4]) / 2, c[1]))
    rows = []
    for c in cs:
        y = (c[3] + c[4]) / 2
        if rows and abs(rows[-1][0] - y) <= max(1.2, 0.3 * c[6]): rows[-1][1].append(c)
        else: rows.append([y, [c]])
    out = []
    for y, r in rows:
        r.sort(key=lambda c: c[1]); toks = []; px = None
        for c in r:
            if px is None or c[1] - px > 0.28 * c[6]: toks.append(c[0])
            else: toks[-1] += c[0]
            px = c[2]
        out.append((y, toks))
    return out


def n(s):
    return int(s.replace(",", ""))


def start_md(s):
    """First (month, day) of a report date string: '10/25-10/29', \"1/1-1/15,'26\", 'Sept 1-14', 'Nov 29- Dec 3'."""
    m = re.match(r"\s*(\d{1,2})/(\d{1,2})", s)
    if m: return int(m.group(1)), int(m.group(2))
    m = re.match(r"\s*([A-Za-z]{3})[a-z.]*\s*(\d{1,2})", s)
    if m and m.group(1).lower() in MONTHS: return MONTHS[m.group(1).lower()], int(m.group(2))
    return None


def split_blocks(rows, labels, carry):
    """Assign Public/Private to the rows of one GMU block on one page. rows = [y], labels = [(y, type)].
    Each label sits at the vertical centre of its rows; choose the contiguous split that fits best.
    `carry` = type running over from the previous page (rows above the first label's group may belong to it)."""
    k = len(rows)
    if not labels: return [carry] * k

    def cost(groups):  # groups: list of (start, end, label y)
        return sum(abs(sum(rows[a:b]) / (b - a) - ly) for a, b, ly in groups if b > a) + sum(1e6 for a, b, _ in groups if b <= a)

    best = None
    lead = range(0, k) if carry else [0]
    for a0 in lead:  # a0 leading rows belong to the carried-over block
        if len(labels) == 1:
            cands = [[(a0, k, labels[0][0])]]
        else:
            cands = [[(a0, c, labels[0][0]), (c, k, labels[1][0])] for c in range(a0 + 1, k)]
        for g in cands:
            cst = cost(g) + (0.5 if a0 else 0)
            if best is None or cst < best[0]: best = (cst, a0, g)
    if best is None: return [labels[0][1]] * k
    _, a0, g = best
    out = [carry] * a0
    for (a, b, _), (_, t) in zip(g, labels): out += [t] * (b - a)
    return out + [labels[-1][1]] * (k - len(out))


def parse_report(pages, sp):
    """-> list of row dicts {code, land, dates, bag, sold, hunters, success, harvest, days}; land = Public/Private/None."""
    recs, bad, carry = [], [], None
    for chars in pages:
        block_rows, block_labels = [], []

        def flush():
            nonlocal carry, block_rows, block_labels
            if block_rows:
                lands = split_blocks([r["_y"] for r in block_rows], block_labels[:2], carry)
                for r, l in zip(block_rows, lands): r["land"] = l
                recs.extend(block_rows)
                carry = lands[-1]
            block_rows, block_labels = [], []

        for y, toks in lines(chars):
            for t in toks[:3]:
                if t in ("Public", "Private"): block_labels.append((y, t))
            ci = next((i for i, t in enumerate(toks) if CODE.match(t)), None)
            if ci is None:
                if any("Total" in t for t in toks[:6]):
                    flush(); carry = None
                continue
            rest = " ".join(toks[ci + 1:])
            m = NUMS.search(rest)
            if not m:
                # fewer than two percentages = nobody reported, nothing published
                if rest.count("%") >= 2 and "N/A" not in rest and len(bad) < 20: bad.append(f"{sp} row not parsed: {' '.join(toks)}")
                # rows with no reports still occupy a line in the block
                block_rows.append({"_y": y, "code": toks[ci], "skip": True}); continue
            bag, sold, rep, _, est, rate, a, b, _, days = m.groups()
            dates = rest[:m.start()].strip()
            if sp == "elk": dates = re.sub(r"^(archery|muzzleloader|rifle|bow|any\s*legal\S*)\s*", "", dates, flags=re.I)
            block_rows.append({"_y": y, "code": toks[ci], "dates": dates, "bag": bag, "sold": n(sold), "reporting": n(rep),
                               "hunters": n(est) if est else None, "success": int(rate) / 100, "harvest": n(a) + n(b),
                               "days": float(days)})
        flush()
    LOG.extend(bad)
    return [r for r in recs if not r.get("skip")]


def build(reports):
    """reports: {species: (season year, url, pages)} -> output dict."""
    draw = json.load(open(os.path.join(ROOT, "data", "draw", "NM.json")))
    ours = {h["id"]: h for h in draw["hunts"]}
    pre = {"elk": "ELK", "deer": "DER", "pronghorn": "ANT"}
    by_hunt, sources = {}, []
    for sp, (year, url, pages) in reports.items():
        rows = parse_report(pages, sp)
        sources.append(url)
        per = defaultdict(list)
        for r in rows: per[r["code"]].append(r)
        lands = Counter(r["land"] or ("coded" if sp == "elk" else "unlabelled") for r in rows)
        used = Counter(); reused = []; tagdiff = 0
        for code, rs in per.items():
            h = ours.get(code)
            if not h: used["not in our hunt list (youth, private-land, special)"] += 1; continue
            pub = [r for r in rs if r["land"] == "Public"] if sp != "elk" else rs
            pick = pub or rs
            kind = "public" if pub else "private-land rows only"
            # same hunt as ours? compare bag limit and season start (ours is the current season, +/- 3 weeks)
            r0 = pick[0]
            why = None
            bt = h.get("bag_text")
            if bt and r0["bag"].upper() != bt.upper(): why = f"bag {r0['bag']} vs our {bt}"
            md = start_md(r0["dates"]); seas = (h.get("season") or {}).get("r") or []
            if not why and md and seas:
                d0 = datetime.date(2001, md[0], md[1]).timetuple().tm_yday
                diffs = []
                for s in seas:
                    try: mm, dd = (int(x) for x in s[1].split("-"))
                    except Exception: continue
                    d1 = datetime.date(2001, mm, dd).timetuple().tm_yday
                    diffs.append(min(abs(d0 - d1), 365 - abs(d0 - d1)))
                if diffs and min(diffs) > 21: why = f"dates {r0['dates']} vs our {seas[0][1]}"
            if why:
                reused.append(f"{code} ({why})"); continue
            sold = sum(r["sold"] for r in pick)
            hunters = sum((r["hunters"] if r["hunters"] is not None else r["sold"]) for r in pick)
            harvest = sum(r["harvest"] for r in pick)
            if len(pick) == 1: succ, days = r0["success"], r0["days"]
            else:  # same code printed on several rows: weight by hunters
                w = [(r["hunters"] if r["hunters"] is not None else r["sold"]) or 0 for r in pick]
                if not sum(w): continue
                succ = sum(r["success"] * x for r, x in zip(pick, w)) / sum(w)
                days = sum(r["days"] * x for r, x in zip(pick, w)) / sum(w)
            if hunters <= 0: continue
            tags = ((h.get("years", {}).get(str(year)) or {}).get("T") or {}).get("tags")
            if kind == "public" and tags and abs(sold - tags) > max(3, 0.25 * tags): tagdiff += 1
            by_hunt[code] = {"y": year, "hunters": hunters, "harvest": harvest, "success": round(min(succ, 1.0), 3), "days": round(days, 1)}
            used[kind] += 1
        cur = [h for h in draw["hunts"] if h["id"].startswith(pre[sp]) and str(max(int(y) for hh in draw["hunts"] for y in hh.get("years", {}))) in h.get("years", {})]
        hit = sum(1 for h in cur if h["id"] in by_hunt)
        LOG.append(f"{url}: {year}-{year + 1} season, {len(rows)} rows with results over {len(per)} hunt codes (rows: {dict(lands)}); "
                   f"used: {dict(used)}; {len(reused)} codes dropped as a different hunt that season; "
                   f"licenses sold differ >25% from {year} draw tags on {tagdiff}; {hit} of {len(cur)} current {pre[sp]} hunts matched")
        if reused: LOG.append(f"{sp} codes dropped (renumbered/changed hunt): " + "; ".join(reused[:40]))
    latest = str(max(int(y) for h in draw["hunts"] for y in h.get("years", {})))
    tgt = [h for h in draw["hunts"] if latest in h.get("years", {}) and h.get("bag") in ("antlered", "either")]
    hit = sum(1 for h in tgt if h["id"] in by_hunt)
    LOG.append(f"by_hunt: {len(by_hunt)} hunt codes; current antlered/either-sex hunts matched: {hit} of {len(tgt)}")
    LOG.append("success = NMDGF 'Success Rate' (harvest / licensed hunters who reported hunting); harvest = estimated bucks+does or bulls+cows; "
               "hunters = 'Estimated Hunters' for deer and pronghorn, licenses sold for elk (the elk report has no hunter estimate); "
               "days = average days hunted. Public-land rows only where the report splits Public/Private. No by_unit: every row has a hunt code.")
    return {"state": "NM", "generated": datetime.date.today().isoformat(), "sources": sources, "log": LOG, "by_hunt": by_hunt, "by_unit": {}}


def main():
    reports = {}
    for sp, (year, url) in discover().items():
        try: reports[sp] = (year, url, page_chars(url))
        except Exception as e: LOG.append(f"{url}: download/parse failed {e!r}")
    out = build(reports)
    if not out["by_hunt"]:
        print("\n".join(LOG)); sys.exit("NM harvest: nothing parsed, no file written")
    d = os.path.join(ROOT, "data", "harvest"); os.makedirs(d, exist_ok=True)
    json.dump(out, open(os.path.join(d, "NM.json"), "w"), separators=(",", ":"))
    print("\n".join(LOG))


if __name__ == "__main__":
    main()
