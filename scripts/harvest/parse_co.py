"""Colorado (CPW) elk / deer / pronghorn harvest success by hunt code.

Source: CPW "<year> Harvest Report" linked on the elk / deer / pronghorn statistics pages ("<year> Colorado
Elk Harvest Estimates" etc., hosted on the CPW Widen DAM). The section "Harvest, Hunters, and Recreation Days
by Hunt Code" has one line per hunt code:

    EM003O1R 72 0 0 72 387 18.6% 1,119      (bulls cows calves | total harvest | hunters | success | rec days)

A trailing * on the hunt code means few hunters responded to the survey (kept, flagged "low_n": true).
Hunt code EM003O1R maps to our draw id E-M-003-O1-R, so everything goes in by_hunt. Codes that are not in
data/draw/CO.json (over-the-counter, private-land-only, late/leftover-only hunts) are kept too under their id;
the log says how many of our draw hunts were matched.
  hunters = "Total Hunters" (estimated hunters who hunted), harvest = "Total Harvest",
  success = harvest / hunters as printed by CPW (Percent Success), days = Total Rec. Days / hunters.
"""
import datetime, io, json, os, re, sys
import requests, pdfplumber

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}
LOG = []
PAGES = {
    "E": "https://cpw.state.co.us/activities/hunting/big-game/hunting-elk/elk-statistics",
    "D": "https://cpw.state.co.us/activities/hunting/big-game/hunting-deer/deer-statistics",
    "P": "https://cpw.state.co.us/activities/hunting/big-game/hunting-pronghorn/pronghorn-statistics",
}
# Used only if the statistics page cannot be read (links as of the 2025 season reports).
FALLBACK = {
    "E": (2025, "https://cpw.widencollective.com/assets/share/asset/8uno656mtu"),
    "D": (2025, "https://cpw.widencollective.com/assets/share/asset/wp8zjwayji"),
    "P": (2025, "https://cpw.widencollective.com/assets/share/asset/exyzeatjnh"),
}
PREFIX = {"E": "E", "D": "D", "P": "A"}
CODE = re.compile(r"^([EDA][MFE]\d{3}[A-Z]\d[A-Z])(\*?)\s+(.*)$")


def get(url, **kw):
    r = requests.get(url, headers=UA, timeout=300, **kw)
    r.raise_for_status()
    return r


def find_reports(sp):
    """[(year, share url)] newest first."""
    out = []
    try:
        txt = get(PAGES[sp]).text
        for href, label in re.findall(r'href="([^"]+)"[^>]*>\s*([^<]{0,80}?)\s*<', txt):
            m = re.match(r"(20\d\d)\s+Harvest\s+Report$", re.sub(r"(&nbsp;|\s)+", " ", label).strip())
            if m:
                out.append((int(m.group(1)), href))
    except Exception as e:
        LOG.append(f"{sp}: statistics page error {PAGES[sp]}: {e}")
    if not out:
        LOG.append(f"{sp}: no harvest report links found on page, using fallback link")
        out = [FALLBACK[sp]]
    return sorted(set(out), reverse=True)


def pdf_url(share):
    """Widen share link -> direct PDF download."""
    if share.lower().split("?")[0].endswith(".pdf"):
        return share
    m = re.search(r"/assets/share/asset/([a-z0-9]+)", share) or re.search(r"widen\.net/s/([a-z0-9]+)", share)
    if not m:
        raise RuntimeError(f"unrecognised share link {share}")
    return f"https://cpw.widen.net/content/{m.group(1)}/original/harvest.pdf?download=true"


def num(s):
    return float(s.replace(",", "").replace("%", ""))


def parse_pdf(data, sp, year, src):
    rows, bad, in_section = {}, [], False
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        title = (pdf.pages[0].extract_text() or "").split("\n")[0]
        m = re.search(r"(20\d\d)", title)
        if m and int(m.group(1)) != year:
            LOG.append(f"{sp}: link says {year} but report title is '{title}', using {m.group(1)}")
            year = int(m.group(1))
        for page in pdf.pages:
            for line in (page.extract_text() or "").split("\n"):
                if "by Hunt Code" in line and "Harvest" in line:
                    in_section = True
                m = CODE.match(line.strip())
                if not m or not in_section:
                    continue
                code, star, rest = m.groups()
                if code[0] != PREFIX[sp]:
                    continue
                t = rest.split()
                try:
                    days, pct, hunters, harvest = num(t[-1]), num(t[-2]), num(t[-3]), num(t[-4])
                    if not t[-2].endswith("%") or len(t) < 5:
                        raise ValueError("layout")
                except Exception:
                    bad.append(line); continue
                if hunters <= 0:
                    continue
                succ = round(harvest / hunters, 3)
                if succ > 1 or abs(succ * 100 - pct) > 6:   # CPW's printed percent must agree with the counts
                    bad.append(line); continue
                hid = f"{sp if sp != 'P' else 'A'}-{code[1]}-{code[2:5]}-{code[5:7]}-{code[7]}"
                rec = {"y": year, "hunters": int(round(hunters)), "harvest": int(round(harvest)), "success": succ,
                       "days": round(days / hunters, 1)}
                if star:
                    rec["low_n"] = True
                rows[hid] = rec
    LOG.append(f"{sp} {year}: {src} -> {len(rows)} hunt codes parsed, {len(bad)} lines rejected")
    for b in bad[:50]:
        LOG.append(f"  rejected: {b}")
    return rows, year


def parse():
    by_hunt, sources = {}, []
    for sp in ("E", "D", "P"):
        for year, share in find_reports(sp)[:2]:      # newest; fall back to the previous year if it fails
            try:
                url = pdf_url(share)
                data = get(url).content
                if data[:4] != b"%PDF":
                    raise RuntimeError("not a PDF")
                rows, _ = parse_pdf(data, sp, year, share)
                if len(rows) < 50:
                    raise RuntimeError(f"only {len(rows)} hunt codes parsed")
            except Exception as e:
                LOG.append(f"{sp} {year}: FAILED {share}: {e}")
                continue
            by_hunt.update(rows); sources.append(share)
            break
    # match statistics against our draw hunts
    try:
        hunts = json.load(open(os.path.join(ROOT, "data", "draw", "CO.json")))["hunts"]
        cur = [h for h in hunts if max(h["years"]) >= "2025"]
        ant = [h for h in cur if h.get("sex") in ("male", "either")]
        LOG.append(f"matched {sum(h['id'] in by_hunt for h in cur)}/{len(cur)} current draw hunts "
                   f"({sum(h['id'] in by_hunt for h in ant)}/{len(ant)} antlered/either-sex); "
                   f"{len(set(by_hunt) - {h['id'] for h in hunts})} harvest codes are not draw hunts (OTC, private-land, leftover)")
        for sp in ("E", "D", "P"):
            a = [h for h in ant if h["species"] == sp]
            LOG.append(f"  {sp}: {sum(h['id'] in by_hunt for h in a)}/{len(a)} antlered/either-sex draw hunts matched")
        miss = [h["id"] for h in ant if h["id"] not in by_hunt]
        LOG.append(f"  unmatched antlered/either-sex (first 40): {miss[:40]}")
    except Exception as e:
        LOG.append(f"match check failed: {e}")
    return {"state": "CO", "generated": datetime.date.today().isoformat(), "sources": sources, "log": LOG,
            "by_hunt": by_hunt, "by_unit": {}}


if __name__ == "__main__":
    out = parse()
    if not out["by_hunt"]:
        print("\n".join(LOG)); sys.exit("CO harvest: nothing parsed, no file written")
    d = os.path.join(ROOT, "data", "harvest"); os.makedirs(d, exist_ok=True)
    json.dump(out, open(os.path.join(d, "CO.json"), "w"), separators=(",", ":"))
    print("\n".join(LOG))
