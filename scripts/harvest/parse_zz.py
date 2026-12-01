"""Temporary discovery helper (NM deer/pronghorn report char dump). Removed once parsers are done."""
import io, os, json, gzip, requests, pdfplumber
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "data", "harvest", "_tmp"); os.makedirs(OUT, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
for name, url in [("deer", "https://wildlife.dgf.nm.gov/download/2025-2026-deer-harvest-report/?wpdmdl=55156"),
                  ("pronghorn", "https://wildlife.dgf.nm.gov/download/2025-2026-pronghorn-harvest-report/?wpdmdl=55149")]:
    try:
        r = requests.get(url, headers=UA, timeout=180); r.raise_for_status()
        pages = []
        with pdfplumber.open(io.BytesIO(r.content)) as pdf:
            for p in pdf.pages:
                pages.append({"w": float(p.width), "h": float(p.height),
                              "chars": [[c["text"], round(c["x0"], 1), round(c["x1"], 1), round(c["top"], 1), round(c["bottom"], 1), int(c.get("upright", 1)), round(c["size"], 1)] for c in p.chars]})
        gzip.open(os.path.join(OUT, f"nm_{name}_chars.json.gz"), "wt").write(json.dumps(pages))
    except Exception as e:
        open(os.path.join(OUT, f"nm_{name}_err.txt"), "w").write(repr(e))
