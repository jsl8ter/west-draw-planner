"""Public-land and wilderness share of every hunt unit -> data/access.json.

Usage: python scripts/gis/access.py [LAYER ...]      (no args = every layer; see scripts/gis/README.md)
Runs on GitHub Actions (needs open internet, shapely >= 2 and pyproj).

Sources
  ownership : BLM National Surface Management Agency (SMA), layer "Surface Management Agency" of
              gis.blm.gov/.../lands/BLM_Natl_SMA_LimitedScale. That layer is dissolved to one multipolygon per
              administering state and agency, so we fetch every feature that touches the layer's bounding box, each
              generalised with maxAllowableOffset (cached, since neighbouring states share features).
  wilderness: National Wilderness Preservation System polygons published by wilderness.net (all four agencies);
              fallback = USFS EDW wilderness + BLM NLCS wilderness (misses NPS / FWS wilderness).

Public = SMA agency codes BLM + USFS + ST (all state-owned surface: trust, wildlife and park lands; SMA does not
separate them). NPS, FWS, BOR, DOD, tribal, local-government and private/unknown are NOT counted.
Wilderness = any designated wilderness regardless of agency (so it can exceed `pub` in units dominated by NPS).

Robustness: every request is retried; a layer is only written when all its ownership features loaded; results are
merged into the existing data/access.json one layer at a time; the script always exits 0 so partial results commit.
"""
import datetime, json, os, sys, time, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.path.join(ROOT, "data")
OUT = os.path.join(DATA, "access.json")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) west-draw-planner/1.0"}

LAYER_STATE = {"CO": "CO", "NM": "NM", "AZ": "AZ", "UT": "UT", "NV": "NV", "OR": "OR", "ORD": "OR", "ID": "ID",
               "IDZ": "ID", "MT": "MT", "MTP": "MT", "WY": "WY", "WYD": "WY", "WYP": "WY", "WYER": "WY", "WYDR": "WY"}
SMA = "https://gis.blm.gov/arcgis/rest/services/lands/BLM_Natl_SMA_LimitedScale/MapServer/1"
AGENCIES = ("BLM", "USFS", "ST")
WILD = [  # tried in order; each entry is a list of services whose features are combined
    ["https://services1.arcgis.com/ERdCHt0sNM6dENSD/arcgis/rest/services/Wilderness_Areas_in_the_United_States/FeatureServer/0"],
    ["https://apps.fs.usda.gov/arcx/rest/services/EDW/EDW_Wilderness_01/MapServer/0",
     "https://gis.blm.gov/arcgis/rest/services/lands/BLM_Natl_NLCS_WLD_WSA/MapServer/0"],
]
OFFSETS = (0.001, 0.002, 0.004)      # degrees; coarser ones only if the server cannot deliver the finer one
BUDGET_S = int(os.environ.get("ACCESS_BUDGET_MIN", "75")) * 60   # stop starting new states after this
T0 = time.time()
LOG = []


def log(msg):
    print(msg, flush=True)
    LOG.append(msg)


def post_json(url, params, timeout=240, tries=4):
    body = urllib.parse.urlencode(params).encode()
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=body, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
            j = json.loads(raw.decode("utf-8", "replace"))
            if isinstance(j, dict) and j.get("error"):
                raise RuntimeError(f"service error: {str(j['error'])[:200]}")
            return j, len(raw)
        except Exception as e:  # noqa: BLE001
            last = e
            print(f"  retry {i + 1}/{tries} {url[-60:]}: {str(e)[:160]}", flush=True)
            time.sleep(5 * (i + 1))
    raise last


# ---------- geometry helpers (shapely imported lazily so --help / syntax checks work without it) ----------
def _sh():
    import shapely
    from shapely import geometry as G, ops, validation
    return shapely, G, ops, validation


def polys_of(g):
    """Flat list of valid, non-empty Polygons in any geometry."""
    shapely, G, ops, validation = _sh()
    if g is None or g.is_empty:
        return []
    if not g.is_valid:
        g = validation.make_valid(g)
    if g.geom_type == "Polygon":
        return [g]
    if hasattr(g, "geoms"):
        out = []
        for p in g.geoms:
            out.extend(polys_of(p))
        return out
    return []


def ring_area(r):
    s = 0.0
    for i in range(len(r) - 1):
        s += r[i][0] * r[i + 1][1] - r[i + 1][0] * r[i][1]
    return s / 2.0


def even_odd(rings):
    """Geometry of a ring list whose nesting/orientation is unknown (our unit files come from both esri and geojson
    responses): biggest ring first, every later ring toggles (inside = hole, outside = extra part)."""
    shapely, G, ops, validation = _sh()
    ps = []
    for r in rings:
        if len(r) >= 4:
            ps.extend(polys_of(G.Polygon(r)))
    ps.sort(key=lambda p: -p.area)
    if not ps:
        return G.Polygon()
    g = ps[0]
    for p in ps[1:]:
        g = g.symmetric_difference(p)
    return g


def geojson_geom(geom):
    shapely, G, ops, validation = _sh()
    if not geom:
        return G.Polygon()
    t, c = geom.get("type"), geom.get("coordinates")
    if t == "Polygon":
        return even_odd(c)
    if t == "MultiPolygon":
        return ops.unary_union([even_odd(p) for p in c])
    return G.Polygon()


def esri_polys(geom):
    """Esri JSON rings (clockwise = exterior, counter-clockwise = hole) -> list of Polygons."""
    shapely, G, ops, validation = _sh()
    ext, holes = [], []
    for r in (geom or {}).get("rings", []):
        if len(r) < 4:
            continue
        (ext if ring_area(r) < 0 else holes).append(r)
    if not ext and holes:
        ext, holes = holes, []
    e = [p for r in ext for p in polys_of(G.Polygon(r))]
    if not holes:
        return e
    h = ops.unary_union([p for r in holes for p in polys_of(G.Polygon(r))])
    return polys_of(ops.unary_union(e).difference(h))


def feature_polys(f, fmt):
    shapely, G, ops, validation = _sh()
    g = f.get("geometry")
    if not g:
        return []
    if fmt == "geojson":
        return polys_of(G.shape(g))
    return esri_polys(g)


_TR = None


def project(g):
    global _TR
    shapely, G, ops, validation = _sh()
    if _TR is None:
        from pyproj import Transformer
        _TR = Transformer.from_crs("EPSG:4326", "EPSG:5070", always_xy=True)
    return ops.transform(_TR.transform, g)


class Cover:
    """A pile of polygons (EPSG:5070) with a spatial index; share(unit) = area of unit covered / unit area."""

    def __init__(self, polys, projected=False):
        shapely, G, ops, validation = _sh()
        self.polys = list(polys) if projected else [q for p in polys for q in polys_of(project(p))]
        self.tree = shapely.STRtree(self.polys) if self.polys else None

    def covered(self, unit):
        shapely, G, ops, validation = _sh()
        if not self.tree:
            return G.Polygon()
        parts = []
        for i in self.tree.query(unit):
            p = self.polys[int(i)]
            try:
                x = p.intersection(unit)
            except Exception:  # noqa: BLE001  (topology trouble on generalised data)
                x = p.buffer(0).intersection(unit.buffer(0))
            parts.extend(polys_of(x))
        return ops.unary_union(parts) if parts else G.Polygon()


# ---------- downloads ----------
def fetch_ids(base, where, bbox=None):
    p = {"where": where, "returnIdsOnly": "true", "f": "json"}
    if bbox:
        p.update({"geometry": ",".join(f"{v:.4f}" for v in bbox), "geometryType": "esriGeometryEnvelope",
                  "inSR": "4326", "spatialRel": "esriSpatialRelIntersects"})
    j, _ = post_json(base + "/query", p, timeout=180)
    return j.get("objectIds") or []


def fetch_features(base, ids, offset, chunk):
    """Features for object ids, geojson first then esri json. Returns (list of polygon lists, bytes, format)."""
    out, nbytes, fmt_used = [], 0, None
    for i in range(0, len(ids), chunk):
        part = ids[i:i + chunk]
        last = None
        for fmt in ("geojson", "json"):
            try:
                j, n = post_json(base + "/query", {
                    "objectIds": ",".join(str(x) for x in part), "returnGeometry": "true",
                    "outSR": "4326", "maxAllowableOffset": str(offset), "geometryPrecision": "5", "f": fmt},
                    tries=2 if chunk == 1 else 3)
                fs = j.get("features") or []
                if len(fs) != len(part):
                    raise RuntimeError(f"{len(fs)} of {len(part)} features returned")
                for f in fs:
                    out.append(feature_polys(f, fmt))
                nbytes += n
                fmt_used = fmt
                last = None
                break
            except Exception as e:  # noqa: BLE001
                last = e
        if last:
            raise last
    return out, nbytes, fmt_used


_OWN = {}
_FEAT = {}     # SMA OBJECTID -> projected polygons (features are shared between neighbouring states)


def ownership(st, bbox):
    """Cover of BLM + USFS + state land intersecting bbox; raises if any feature could not be loaded.
    Selected by bounding box, not ADMIN_ST: ADMIN_ST is the administering office's state (north-west Nevada BLM
    land is run from California, the Arizona Strip from Utah-adjacent offices, etc.)."""
    if st in _OWN:
        return _OWN[st]
    polys, notes = [], []
    for ag in AGENCIES:
        ids = fetch_ids(SMA, f"ADMIN_AGENCY_CODE = '{ag}'", bbox)
        n = nbytes = new = 0
        offs = set()
        for oid in ids:
            if oid not in _FEAT:
                got = None
                for off in OFFSETS:
                    try:
                        got = fetch_features(SMA, [oid], off, 1) + (off,)
                        break
                    except Exception as e:  # noqa: BLE001
                        log(f"src {st}: {ag} object {oid} failed at offset {off}: {str(e)[:150]}")
                if not got:
                    raise RuntimeError(f"ownership {st}/{ag} object {oid} could not be downloaded")
                _FEAT[oid] = [q for x in got[0] for p in x for q in polys_of(project(p))]
                nbytes += got[1]
                new += 1
                offs.add(got[3])
            n += len(_FEAT[oid])
            polys.extend(_FEAT[oid])
        notes.append(f"{ag} {len(ids)} feature(s)/{n} polygons ({new} downloaded, {nbytes // 1024} kB"
                     + (f", offset {sorted(offs)}" if offs else "") + ")")
    if not polys:
        raise RuntimeError(f"ownership {st}: no polygons at all")
    log(f"src {st}: ownership within unit bbox, " + "; ".join(notes))
    _OWN[st] = Cover(polys, projected=True)
    return _OWN[st]


_WILD = {}


def wilderness(st, bbox):
    """Cover of designated wilderness intersecting bbox, or None when no source worked."""
    if st in _WILD:
        return _WILD[st]
    cover = None
    for n, group in enumerate(WILD):
        try:
            polys, cnt = [], 0
            for base in group:
                ids = fetch_ids(base, "1=1", bbox)
                cnt += len(ids)
                if ids:
                    plists, _, _ = fetch_features(base, ids, 0.001, 50)
                    for x in plists:
                        polys.extend(x)
            cover = Cover(polys)
            log(f"src {st}: wilderness {cnt} features/{len(polys)} polygons from "
                + ("wilderness.net NWPS" if n == 0 else "FALLBACK USFS+BLM only (NPS/FWS wilderness missing)"))
            break
        except Exception as e:  # noqa: BLE001
            log(f"src {st}: wilderness source {n} failed: {str(e)[:150]}")
    _WILD[st] = cover
    return cover


# ---------- per layer ----------
def load_units(layer):
    shapely, G, ops, validation = _sh()
    fc = json.load(open(os.path.join(DATA, f"{layer}.geojson")))
    by, skipped = {}, 0
    for f in fc.get("features", []):
        u = str((f.get("properties") or {}).get("unit") or "").strip()
        g = geojson_geom(f.get("geometry"))
        if not u or g.is_empty:
            skipped += 1
            continue
        by.setdefault(u, []).append(g)
    units = {u: (ops.unary_union(gs) if len(gs) > 1 else gs[0]) for u, gs in by.items()}
    return units, len(fc.get("features", [])), skipped


def merge_write(layer, result, sources):
    """Merge one layer (or just the log when result is None) into data/access.json."""
    try:
        cur = json.load(open(OUT))
    except Exception:  # noqa: BLE001
        cur = {}
    cur["generated"] = datetime.date.today().isoformat()
    cur["sources"] = sorted(set(cur.get("sources", [])) | set(sources))
    fresh = {m.split(":")[0] for m in LOG}       # prefixes re-reported by this run replace their old lines
    cur["log"] = [m for m in cur.get("log", []) if m.split(":")[0] not in fresh] + LOG
    cur.setdefault("layers", {})
    if result is not None:
        cur["layers"][layer] = result
    with open(OUT, "w") as fh:
        fh.write('{"generated":%s,"sources":%s,\n"log":%s,\n"layers":{\n' % (
            json.dumps(cur["generated"]), json.dumps(cur["sources"]), json.dumps(cur["log"], indent=0)))
        fh.write(",\n".join(json.dumps(k) + ":" + json.dumps(v, separators=(",", ":"), sort_keys=True)
                            for k, v in sorted(cur["layers"].items())))
        fh.write("\n}}\n")


def do_layer(layer):
    st = LAYER_STATE[layer]
    units, nfeat, skipped = load_units(layer)
    b = None
    for g in units.values():
        x0, y0, x1, y1 = g.bounds
        b = [x0, y0, x1, y1] if b is None else [min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1)]
    own = ownership(st, b)
    wild = wilderness(st, b)
    res, bad = {}, 0
    for u, g in units.items():
        try:
            pg = project(g)
            pg = pg if pg.is_valid else pg.buffer(0)
            a = pg.area
            if a <= 0:
                bad += 1
                continue
            r = {"pub": round(min(1.0, own.covered(pg).area / a), 2)}
            if wild is not None:
                r["wild"] = round(min(1.0, wild.covered(pg).area / a), 2)
            res[u] = r
        except Exception as e:  # noqa: BLE001
            bad += 1
            print(f"  {layer} unit {u}: {str(e)[:120]}", flush=True)
    tot = sum(1 for _ in res)
    avg = sum(r["pub"] for r in res.values()) / max(1, tot)
    log(f"{layer}: {tot} units from {nfeat} features ({skipped} skipped, {bad} failed), mean pub {avg:.2f}, "
        f"units with wilderness {sum(1 for r in res.values() if r.get('wild', 0) > 0)}"
        + ("" if wild is not None else ", WILDERNESS MISSING (no 'wild' key)"))
    return res


def main():
    layers = [a.upper() if a.upper() in LAYER_STATE else a for a in sys.argv[1:]] or list(LAYER_STATE)
    sources = [SMA] + WILD[0]
    for layer in layers:
        del LOG[:]
        log("public: counted BLM + USFS + state-owned surface (BLM SMA agency codes BLM, USFS, ST; state = trust, "
            "wildlife and park lands together); NPS, FWS, BOR, DOD, tribal, local and private not counted; "
            "wild = designated wilderness of any agency")
        if layer not in LAYER_STATE or not os.path.exists(os.path.join(DATA, f"{layer}.geojson")):
            print(f"unknown layer {layer}", flush=True)
            continue
        st = LAYER_STATE[layer]
        if time.time() - T0 > BUDGET_S and st not in _OWN:
            log(f"{layer}: SKIPPED, time budget used up; run it on its own")
            merge_write(layer, None, sources)
            continue
        t = time.time()
        try:
            res = do_layer(layer)
        except Exception as e:  # noqa: BLE001
            log(f"{layer}: FAILED {type(e).__name__}: {str(e)[:200]}")
            res = None
        print(f"{layer} took {time.time() - t:.0f}s", flush=True)
        merge_write(layer, res if res else None, sources)


if __name__ == "__main__":
    main()
