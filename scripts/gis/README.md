# Land access per hunt unit

`scripts/gis/access.py [layer ids]` (GitHub Actions, workflow `extra.yml`, job `access`) computes for every unit
polygon in `data/<LAYER>.geojson` (property `unit`) the share of its area that is public land open to hunting and the
share that is designated wilderness, and writes `data/access.json`:

```json
{"generated": "2026-12-01", "sources": ["https://..."], "log": ["..."],
 "layers": {"CO": {"61": {"pub": 0.62, "wild": 0.04}}, "WYD": {"1": {"pub": 0.31, "wild": 0}}}}
```
Layer ids are the geojson file names (CO, NM, AZ, UT, NV, OR, ORD, ID, IDZ, MT, MTP, WY, WYD, WYP, WYER, WYDR).
Public = federal (BLM, USFS, NPS where huntable is unknown: count BLM + USFS + state trust/wildlife lands; list what
was counted in `log`). Areas in an equal-area projection. Shares rounded to 2 decimals.
