import _dump
B = "https://idfg.idaho.gov/ifwis/huntplanner/stats/?season=%s&game=%s&yr=%d"
u = {}
for g in ("deer", "elk", "pronghorn"):
    for s in ("controlled", "general"):
        for y in (2025, 2024):
            if g == "pronghorn" and s == "general": continue
            u[f"{g}_{s}_{y}"] = B % (s, g, y)
_dump.run("ID", u)
