"""Phone-size screenshots of the live site with real map tiles (runs on GitHub Actions)."""
import asyncio, os, sys
from playwright.async_api import async_playwright
URL = "https://jsl8ter.github.io/west-draw-planner/"
OUT = "shots"
CASES = sys.argv[1:] or ["E:pts", "D:pts", "P:pts", "E:odds", "D:trophy"]
async def main():
    os.makedirs(OUT, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={"width": 400, "height": 860}, device_scale_factor=2)
        logs = []
        pg.on("console", lambda m: logs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        pg.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        await pg.goto(URL + "?v=" + os.environ.get("GITHUB_SHA", "x")[:7], wait_until="networkidle", timeout=120000)
        await pg.wait_for_timeout(8000)
        for case in CASES:
            sp, metric = case.split(":")
            await pg.select_option("#hunt-sel", f"{sp}|antlered")
            await pg.select_option("#cm-metric", metric)
            await pg.wait_for_timeout(2500)
            await pg.locator(".mapbox").screenshot(path=f"{OUT}/{sp}-{metric}.png")
        await pg.screenshot(path=f"{OUT}/top.png")
        await pg.select_option("#hunt-sel", "E|antlered"); await pg.select_option("#cm-metric", "pts")
        for name, lat, lng, z in [("ut_state", 39.4, -111.6, 6.5), ("ut_central", 38.6, -111.9, 8.5), ("co_nm", 37.25, -107.6, 8.5)]:
            await pg.evaluate(f"void map.setView([{lat},{lng}],{z})"); await pg.wait_for_timeout(3500)
            await pg.locator(".mapbox").screenshot(path=f"{OUT}/zoom_{name}.png")
        # a unit sheet (Colorado unit 61 elk), then every tab
        await pg.evaluate("void (window.showStateOnMap && 0)")
        try:
            await pg.evaluate("(()=>{const d=DRAW.CO;const i=d.hunts.findIndex(h=>h.id==='E-M-061-O1-R'||(h.species==='E'&&h.units.includes('61')&&h.bag==='antlered'));if(i>=0)showHuntOnMap('CO',d.hunts[i].id)})()")
            await pg.wait_for_timeout(5000)
            await pg.locator(".mapbox").screenshot(path=f"{OUT}/jump.png")
            await pg.locator("#sheet").screenshot(path=f"{OUT}/jump_sheet.png")
        except Exception as e:
            logs.append(f"sheet shot failed: {e}")
        t0 = await pg.evaluate("performance.now()")
        await pg.click("#t-plan")
        try:
            await pg.wait_for_selector("#plan-top", timeout=90000)
            logs.append(f"info: plan built in {(await pg.evaluate('performance.now()') - t0) / 1000:.1f}s")
        except Exception as e:
            logs.append(f"plan did not build: {e}")
        await pg.screenshot(path=f"{OUT}/plan.png", full_page=True)
        for tab in ["dates", "states", "points"]:
            await pg.click(f"#t-{tab}"); await pg.wait_for_timeout(1500)
            await pg.screenshot(path=f"{OUT}/{tab}.png", full_page=True)
        await pg.click("#t-map"); await pg.wait_for_timeout(1500)
        await pg.screenshot(path=f"{OUT}/map_full.png", full_page=True)
        open(f"{OUT}/console.txt", "w").write("\n".join(logs[:200]))
        await b.close()
asyncio.run(main())
