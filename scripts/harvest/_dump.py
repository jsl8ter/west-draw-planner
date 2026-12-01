"""Temporary helper: save text renderings of source files under data/harvest/raw/<ST>/ for parser development."""
import io, os, re, sys, time, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}


def get(url):
    url = url.replace(" ", "%20")
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                return r.read()
        except Exception as e:
            err = e
            time.sleep(5 * (i + 1))
    raise err


def render(data):
    if data[:4] == b"%PDF":
        import pdfplumber
        out = []
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for i, p in enumerate(pdf.pages):
                out.append(f"=====PAGE {i + 1}=====\n" + (p.extract_text(x_tolerance=1.5) or ""))
        return "\n".join(out)
    if data[:2] == b"PK":
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        out = []
        for ws in wb.worksheets:
            out.append(f"=====SHEET {ws.title}=====")
            for row in ws.iter_rows(values_only=True):
                out.append("\t".join("" if c is None else str(c).replace("\n", " ") for c in row))
        return "\n".join(out)
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(data, "html.parser")
    out = []
    for t in soup.find_all("table"):
        out.append("=====TABLE=====")
        for tr in t.find_all("tr"):
            out.append("\t".join(c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])))
    return "\n".join(out)


def run(st, urls):
    d = os.path.join(ROOT, "data", "harvest", "raw", st)
    os.makedirs(d, exist_ok=True)
    for name, u in urls.items():
        try:
            txt = "URL: " + u + "\n" + render(get(u))
        except Exception as e:
            txt = f"URL: {u}\nERROR: {e}"
        open(os.path.join(d, name + ".txt"), "w").write(txt)
        print(st, name, len(txt), flush=True)
