"""Temporary discovery helper (AZ bucket listing + NM elk report char dump). Removed once parsers are done."""
import io, re, os, json, gzip, requests
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "data", "harvest", "_tmp"); os.makedirs(OUT, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
B = "https://azgfd-portal-wordpress-pantheon.s3.us-west-2.amazonaws.com/"
keys = []; tok = None; n = 0
try:
    while True:
        p = {"list-type": "2", "max-keys": "1000", "prefix": "wp-content/uploads/"}
        if tok: p["continuation-token"] = tok
        x = requests.get(B, params=p, headers=UA, timeout=120).text
        for k, lm, sz in re.findall(r"<Key>([^<]+)</Key><LastModified>([^<]+)</LastModified>.*?<Size>(\d+)</Size>", x):
            n += 1
            if re.search(r"\.(pdf|xlsx?|csv)$", k, re.I) and re.search(r"hunt.?a(z|rizona)|harvest|survey|success|hunt.?data|questionnaire", k, re.I):
                keys.append(f"{lm[:10]} {sz} {k}")
        m = re.search(r"<NextContinuationToken>([^<]+)<", x)
        if not m or n > 3_000_000: break
        tok = m.group(1)
except Exception as e:
    keys.append(f"ERROR {e!r}")
open(os.path.join(OUT, "az_keys.txt"), "w").write(f"{n} keys scanned\n" + "\n".join(keys))
import pdfplumber
try:
    r = requests.get("https://wildlife.dgf.nm.gov/download/2025-2026-elk-harvest-report/?wpdmdl=55155", headers=UA, timeout=180)
    pages = []
    with pdfplumber.open(io.BytesIO(r.content)) as pdf:
        for p in pdf.pages:
            pages.append({"w": float(p.width), "h": float(p.height),
                          "chars": [[c["text"], round(c["x0"], 1), round(c["x1"], 1), round(c["top"], 1), round(c["bottom"], 1), int(c.get("upright", 1)), round(c["size"], 1)] for c in p.chars]})
    gzip.open(os.path.join(OUT, "nm_elk_chars.json.gz"), "wt").write(json.dumps(pages))
except Exception as e:
    open(os.path.join(OUT, "nm_elk_err.txt"), "w").write(repr(e))
