# West Draw Planner

Phone-installable planner for nonresident elk, mule deer, Coues deer and pronghorn draws in CO, WY, UT, AZ, NM, NV, OR, ID and MT.
Live site: https://jsl8ter.github.io/west-draw-planner/

## How it's built

| Piece | File | What it does |
|---|---|---|
| App shell, map, hunt cards | `index.html` | Leaflet map, unit colouring by any metric, unit sheets, deadlines, state rules, My Points |
| Odds engine | `odds.js` | Next-year odds: replays each hunt's last three draws with you in them, under that state's draw rules, adjusted for point creep |
| Planner engine | `planner-core.js` | Plans every application and point purchase per year toward a goal, then simulates the draws 300 times |
| Planner screen | `plan.js` | Goal form and plan display |
| Offline cache | `sw.js` | Service worker (bump `V` on every release) |
| Data | `data/draw/<ST>.json`, `data/*.geojson`, `data/trophy*.json`, `data/harvest/<ST>.json`, `data/access.json` | Draw results 2021–2026, unit boundaries, trophy ratings (research files in `data/trophy_research`), hunter success, public-land and wilderness share per unit |

All downloads from state agencies run in GitHub Actions (`.github/workflows`): `boundaries.yml` (monthly), `draw.yml` (parse draw reports, regulations, season dates), `extra.yml` (harvest success twice a year; land access on demand), `shots.yml` (phone screenshots of the live site, pushed to the `shots` branch).

## Checks

- `node scripts/qa/backtest.js` — predicts each hunt's latest draw from earlier years and scores it (mean error and per-applicant Brier score).
- `python3 scripts/qa/anomalies.py` — internal consistency of the draw data.
- `node scripts/qa/plan_harness.js` — runs the planner on the default goal and prints the plan and timing.
- `STATE_RULES.md` — every state rule the engines enforce, with its official source.
