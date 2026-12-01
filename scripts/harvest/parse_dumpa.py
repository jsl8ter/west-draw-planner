"""Temporary development helper (states CO/WY/MT harvest): dump full text of source files.
Run with job=harvest state=DUMPA. Writes data/draw/probe/<dir>/full_<name>.txt. Removed when parsers are done."""
import io, os, re, sys, requests
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}
JOBS = [
    ("COH", "elk25", "https://cpw.widencollective.com/assets/share/asset/8uno656mtu"),
    ("COH", "deer25", "https://cpw.widencollective.com/assets/share/asset/wp8zjwayji"),
    ("COH", "pron25", "https://cpw.widencollective.com/assets/share/asset/exyzeatjnh"),
    ("WYH", "elk25", "https://wgfd.wyo.gov/media/33482/download"),
    ("WYH", "deer25", "https://wgfd.wyo.gov/media/33467/download"),
    ("WYH", "ante25", "https://wgfd.wyo.gov/media/33375/download"),
    ("MTH", "page", "https://myfwp.mt.gov/fwpPub/harvestReports"),
]


def pdf_text(data, maxpages=400):
    import pdfplumber
    out = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        out.append(f"PAGES {len(pdf.pages)}")
        for i, p in enumerate(pdf.pages[:maxpages]):
            out.append(f"\n===== PAGE {i+1} =====\n{p.extract_text() or ''}")
    return "\n".join(out)


def main():
    for d, name, url in JOBS:
        dd = os.path.join(ROOT, "data", "draw", "probe", d); os.makedirs(dd, exist_ok=True)
        try:
            r = requests.get(url, headers=UA, timeout=300); r.raise_for_status()
            data = r.content
            txt = f"URL {url}\nFINAL {r.url}\nTYPE {r.headers.get('Content-Type')}\nBYTES {len(data)}\n"
            if data[:4] == b"%PDF":
                txt += pdf_text(data)
            else:
                html = r.text
                txt += "RAW HTML:\n" + html[:150000]
                m = re.search(r'(/content/[^"\s]+?download=true)', html) or re.search(r'(https://[^"\s\\]+\.pdf[^"\s\\]*)', html)
                if m:
                    u = m.group(1).replace("&amp;", "&")
                    if u.startswith("/"): u = "https://cpw.widen.net" + u
                    txt += f"\n\nFOLLOW {u}\n"
                    try:
                        r2 = requests.get(u, headers=UA, timeout=300); r2.raise_for_status()
                        txt += f"TYPE {r2.headers.get('Content-Type')} BYTES {len(r2.content)}\n"
                        if r2.content[:4] == b"%PDF": txt += pdf_text(r2.content)
                    except Exception as e:
                        txt += f"FOLLOW ERROR {e}\n"
        except Exception as e:
            txt = f"URL {url}\nERROR {e}"
        open(os.path.join(dd, f"full_{name}.txt"), "w").write(txt)
        print(d, name, len(txt), flush=True)


if __name__ == "__main__":
    main()
