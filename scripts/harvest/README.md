# Harvest success data

One parser per state: `scripts/harvest/parse_<st>.py` (run on GitHub Actions by `.github/workflows/extra.yml`, job
`harvest`). It downloads the state agency's published harvest statistics and writes `data/harvest/<ST>.json`:

```json
{"state": "CO", "generated": "2026-12-01", "sources": ["https://..."], "log": ["..."],
 "by_hunt": {"<hunt id exactly as in data/draw/<ST>.json>": {"y": 2025, "hunters": 412, "harvest": 97, "success": 0.235, "days": 5.1}},
 "by_unit": {"<species>|<weapon>|<unit id as in data/draw units>": {"y": 2025, "hunters": 0, "harvest": 0, "success": 0.0}}}
```

- `by_hunt` when the state reports by hunt code / permit / hunt number that matches our hunt ids (best).
- `by_unit` otherwise: species E/D/C/P, weapon any|rifle|archery|muzzleloader, unit id as used in `units` of the
  draw data. Antlered/either-sex seasons only where the report separates them (note what was used in `log`).
- `success` = harvest / hunters who hunted (0-1). Latest available year; `days` (days per hunter) optional.
- Never invent numbers; skip what can't be matched and say how many matched in `log`.

Finding files: the workspace can't download from state sites. Use `gh api -X POST repos/jsl8ter/west-draw-planner/actions/workflows/extra.yml/dispatches -f ref=main -f "inputs[job]=probe" -f "inputs[state]=<ST>" -f "inputs[urls]=<url> <url>"`
to dump a file's structure into `data/draw/probe/<ST>/NN.txt` (see scripts/draw/probe.py), then `git pull`.
Run a parser with `-f "inputs[job]=harvest" -f "inputs[state]=<ST>"`. Poll runs with
`gh api "repos/jsl8ter/west-draw-planner/actions/workflows/extra.yml/runs?per_page=3"`; read failures with `gh run view <id> --log-failed`.
