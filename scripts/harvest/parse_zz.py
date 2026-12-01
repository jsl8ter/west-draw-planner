"""Temporary discovery helper (AZ harvest summary text dump). Removed once parsers are done."""
import io, os, json, gzip, requests, pdfplumber
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "data", "harvest", "_tmp"); os.makedirs(OUT, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
B = "https://azgfd-portal-wordpress-pantheon.s3.us-west-2.amazonaws.com/wp-content/uploads/"
res = {}
for k in ["2026/01/23102434/2025-AZ-Elk-Harvest-Summary.pdf", "2026/03/09102113/2025-AZ-Deer-Harvest-Summary.pdf",
          "2026/01/23144004/2025-AZ-Pronghorn-Harvest-Summary-1.pdf", "2025/05/08163736/2024-AZ-Elk-Harvest-Summary.pdf"]:
    try:
        r = requests.get(B + k, headers=UA, timeout=180); r.raise_for_status()
        with pdfplumber.open(io.BytesIO(r.content)) as pdf:
            res[k] = [p.extract_text() or "" for p in pdf.pages]
    except Exception as e:
        res[k] = repr(e)
gzip.open(os.path.join(OUT, "az_text.json.gz"), "wt").write(json.dumps(res))
