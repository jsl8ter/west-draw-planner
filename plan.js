/* Hunt planner UI: a goal builder (hunts wanted each year, weapons, confidence, states, quality vs.
   frequency) feeding planner-core.js, which plans applications year by year and simulates the draws.
   Relies on globals from index.html: DRAW, TROPHY, Odds, myPts, SN, DATES, pct, bagLabel. */
(function () {
  "use strict";
  const ALL_ST = ["CO", "WY", "UT", "AZ", "NM", "NV", "OR", "ID", "MT"];
  const SPN = { E: "Elk", D: "Mule deer", C: "Coues deer", P: "Pronghorn" };
  // Nonresident costs (2026 prices; Wyoming points at 2027 price). lic = yearly license needed to apply.
  const PRICES = {
    CO: { lic: 117.62, app: 11.49, pt: 0, tag: { E: 845, D: 507, P: 507 } },
    WY: { lic: 0, app: 15, pt: 75, tag: { E: 707, D: 389, P: 341 }, special: { E: 1965, D: 1215, P: 1215 } },
    UT: { lic: 144, app: 21, pt: 21, tag: { E: 1950, D: 1070, P: 571 }, general: { E: 849, D: 599 } },
    AZ: { lic: 160, app: 15, pt: 15, tag: { E: 665, D: 315, C: 315, P: 565 } },
    NM: { lic: 104, app: 13, pt: null, tag: { E: 773, D: 398, C: 398, P: 423 } },
    NV: { lic: 155, app: 14, appE: 19, pt: 11, tag: { E: 1200, D: 240, P: 300 } },
    OR: { lic: 193, app: 10, pt: 10, tag: { E: 660, D: 500, P: 443 } },
    ID: { lic: 205, app: 18, pt: null, tag: { E: 651.75, D: 351.75, P: 342.75 } },
    MT: { lic: 0, app: 5, pt: 20, ptP: 15, tag: { E: 1112, D: 760, P: 200 }, prefPt: 100 }
  };
  const SPECIES_IN = { CO: "EDP", WY: "EDP", UT: "EDP", AZ: "EDCP", NM: "EDCP", NV: "EDP", OR: "EDP", ID: "EDP", MT: "EDP" };
  // Over-the-counter / general options that aren't in the draw reports
  const OTC = [
    { st: "CO", sp: "E", label: "Colorado over-the-counter bull elk, 2nd or 3rd rifle", weapon: "rifle", tag: "antlered", cost: 845 + 117.62, trophy: 2, odds: 1, note: "Sold over the counter in many western units, like the Flat Tops (12/23/24)." },
    { st: "UT", sp: "E", label: "Utah general-season archery elk (over the counter)", weapon: "archery", tag: "either", cost: 849 + 144, trophy: 2, odds: 1, note: "Unlimited; goes on sale in early July." },
    { st: "AZ", sp: "D", label: "Arizona over-the-counter archery deer (mule deer or Coues)", weapon: "archery", tag: "antlered", cost: 300 + 160, trophy: 2, odds: 0.95, note: "On sale in early November; sells out." },
    { st: "AZ", sp: "C", label: "Arizona over-the-counter archery deer (Coues or mule deer)", weapon: "archery", tag: "antlered", cost: 300 + 160, trophy: 2, odds: 0.95, note: "On sale in early November; sells out." },
    { st: "OR", sp: "E", label: "Oregon general archery elk (over the counter)", weapon: "archery", tag: "either", cost: 660 + 193, trophy: 1, odds: 1, note: "Sold over the counter." },
    { st: "OR", sp: "D", label: "Oregon general archery deer (over the counter)", weapon: "archery", tag: "antlered", cost: 500 + 193, trophy: 1, odds: 1, note: "Sold over the counter." }
  ];

  const DEF = {
    slots: [
      { sp: { E: 1 }, every: 1, optional: false },
      { sp: { E: 1, D: 1, C: 0.5 }, every: 1, optional: false },
      { sp: { P: 1 }, every: 3, optional: true }
    ],
    weapons: { archery: true, rifle: true, muzzleloader: false },
    conf: 0.9, quality: 0.5, rest: 2, states: ALL_ST.slice(), always: ["NM"], years: 6, priv: false, otc: true, budget: 0, party: 1, huntDays: 5, minPublic: 0.25
  };
  const clone = o => JSON.parse(JSON.stringify(o));
  let S = load();
  function load() {
    try { const v = JSON.parse(localStorage.getItem("wdp-goal") || "null"); if (v && v.slots) return Object.assign(clone(DEF), v); } catch (e) {}
    return clone(DEF);
  }
  function save() { try { localStorage.setItem("wdp-goal", JSON.stringify(S)); } catch (e) {} }
  const money = v => "$" + Math.round(v).toLocaleString();
  const startYear = () => { const d = new Date(); return d.getMonth() >= 7 ? d.getFullYear() + 1 : d.getFullYear(); };
  const esc = t => String(t == null ? "" : t).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const P100 = v => v == null ? "–" : (v >= 0.995 ? "99%+" : v < 0.005 && v > 0 ? "<1%" : Math.round(v * 100) + "%");
  const SPS = { E: "Elk", D: "Mule deer", C: "Coues", P: "Pronghorn" };
  // Second chances after the main draw (only ones confirmed in each state's rules)
  const BACKUP = {
    CO: "Colorado secondary draw (late June; no points used or earned), then the leftover list in August",
    WY: "Wyoming leftover draw in late June, then first-come leftover licenses",
    ID: "Idaho second controlled-hunt drawing (Aug 5–15) and unclaimed tags after it",
    NV: "Nevada second draw in June, then first-come leftover tags",
    NM: "New Mexico leftover licenses go on sale after the draw"
  };
  // How a party's points are treated (one line per state, shown when you apply as a party)
  const PARTY = "Party applications draw together or not at all. Points are averaged across the party in most states; Colorado uses the lowest member's points. Odds below assume your partners hold the same points you do.";
  const QUAL = [[0.15, "Hunt as often as possible"], [0.5, "Balanced"], [0.85, "Build points for top units"]];
  const EVERY = [[1, "every year"], [2, "every 2nd year"], [3, "every 3rd year"]];

  function slotText(s) {
    const sp = Object.entries(s.sp).map(([k, w]) => SPS[k] + (w < 1 ? " (sometimes)" : ""));
    return sp.join(" or ") + ", " + (EVERY.find(e => e[0] === s.every) || EVERY[0])[1] + (s.optional ? " (bonus)" : "");
  }

  // ---------- goal form ----------
  function formHTML() {
    const chk = (name, val, lab, on, extra = "") => `<label class="pchk"><input type="checkbox" name="${name}" value="${val}"${on ? " checked" : ""} ${extra}> ${lab}</label>`;
    const opt = (v, lab, cur) => `<option value="${v}"${String(v) === String(cur) ? " selected" : ""}>${lab}</option>`;
    const slotRows = S.slots.map((s, i) => `
      <div class="slot" data-i="${i}">
        <span class="sn">Hunt ${i + 1}</span>
        <span class="sps">${["E", "D", "C", "P"].map(k => `<label class="pchk"><input type="checkbox" name="s${i}sp" value="${k}"${s.sp[k] ? " checked" : ""}> ${SPS[k]}</label>`).join("")}</span>
        ${s.sp.C ? `<label class="pchk"><input type="checkbox" name="s${i}cs"${s.sp.C < 1 ? " checked" : ""}> Coues only sometimes</label>` : ""}
        <select name="s${i}ev" aria-label="How often">${EVERY.map(([v, l]) => opt(v, l, s.every)).join("")}</select>
        <label class="pchk"><input type="checkbox" name="s${i}op"${s.optional ? " checked" : ""}> Bonus (nice to have)</label>
        ${S.slots.length > 1 ? `<button type="button" class="btn ghost sm" data-del="${i}">Remove</button>` : ""}
      </div>`).join("");
    return `
    <details class="goalbox" id="goalbox"${FORM_OPEN || !RES || RES.error ? " open" : ""}>
    <summary><span><b>Your goal:</b> ${esc(S.slots.map(slotText).join("; "))}</span><span class="edit">Edit</span></summary>
    <form class="panel goal" id="goal" autocomplete="off">
      <p class="pnote">Each line is one hunt you want in a year. A tag for any checked species fills it. Bonus hunts are added when a decent chance exists but aren't counted toward your confidence target.</p>
      <div class="slots">${slotRows}</div>
      <button type="button" class="btn ghost sm" id="slot-add">+ Add a hunt</button>
      <div class="fgrid">
        <label>Confidence: chance your required hunts all come through by draw<select name="conf">${[[0.8, "80%"], [0.9, "90%"], [0.95, "95%"]].map(([v, l]) => opt(v, l, S.conf)).join("")}</select></label>
        <label>Strategy<select name="quality">${QUAL.map(([v, l]) => opt(v, l, S.quality)).join("")}</select></label>
        <label>Applying as<select name="party">${[[1, "Just me"], [2, "Party of 2"], [3, "Party of 3"], [4, "Party of 4"]].map(([v, l]) => opt(v, l, S.party || 1)).join("")}</select></label>
        <label>Days I want for each hunt<select name="huntDays">${[3, 5, 7, 10].map(n => opt(n, n + " days", S.huntDays || 5)).join("")}</select></label>
        <label>Public land at least<select name="minPublic">${[[0, "Any"], [0.25, "25% of the unit"], [0.5, "50%"], [0.75, "75%"]].map(([v, l]) => opt(v, l, S.minPublic == null ? 0.25 : S.minPublic)).join("")}</select></label>
        <label>After hunting a state, rest it<select name="rest">${[[0, "No rest (repeat OK)"], [1, "1 year"], [2, "2 years"]].map(([v, l]) => opt(v, l, S.rest == null ? 2 : S.rest)).join("")}</select></label>
        <label>Years to plan<select name="years">${[3, 4, 5, 6, 8, 10].map(n => opt(n, n, S.years)).join("")}</select></label>
        <label>Budget per year (optional)<input name="budget" type="number" min="0" step="100" inputmode="numeric" value="${S.budget || ""}" placeholder="no limit"></label>
      </div>
      <div class="pgroup"><span class="plbl">Weapons</span>${chk("wpn", "archery", "Archery", S.weapons.archery)}${chk("wpn", "rifle", "Rifle", S.weapons.rifle)}${chk("wpn", "muzzleloader", "Muzzleloader", S.weapons.muzzleloader)}</div>
      <div class="pgroup"><span class="plbl">States</span>${ALL_ST.map(k => chk("states", k, SN[k], S.states.includes(k))).join("")}</div>
      <div class="pgroup"><span class="plbl">Always apply (pure lottery)</span>${["NM", "ID"].map(k => chk("always", k, SN[k], S.always.includes(k))).join("")}</div>
      ${chk("otc", "1", "Show over-the-counter backups if draws fall short", S.otc)}
      ${chk("priv", "1", "Include private-land hunts", S.priv)}
      <div class="factions"><button type="submit" class="btn">Build my plan</button><button type="button" class="btn ghost" id="goal-reset">Reset to my default goal</button></div>
      <p class="pnote">Uses your points from the My Points tab.</p>
    </form></details>`;
  }
  function readForm() {
    const f = document.getElementById("goal"); if (!f) return;
    const q = n => f.querySelector(`[name="${n}"]`);
    S.slots = S.slots.map((s, i) => {
      const sp = {}; f.querySelectorAll(`[name="s${i}sp"]:checked`).forEach(x => { sp[x.value] = 1; });
      if (sp.C && q(`s${i}cs`) && q(`s${i}cs`).checked) sp.C = 0.5; else if (sp.C && !q(`s${i}cs`)) sp.C = 0.5;
      return { sp: Object.keys(sp).length ? sp : s.sp, every: +q(`s${i}ev`).value, optional: q(`s${i}op`).checked };
    });
    S.conf = +q("conf").value; S.quality = +q("quality").value; S.rest = +q("rest").value; S.party = +q("party").value; S.minPublic = +q("minPublic").value; S.huntDays = +q("huntDays").value; S.years = +q("years").value; S.budget = Math.max(0, +q("budget").value || 0);
    S.weapons = { archery: false, rifle: false, muzzleloader: false };
    f.querySelectorAll('[name="wpn"]:checked').forEach(x => { S.weapons[x.value] = true; });
    if (!S.weapons.archery && !S.weapons.rifle && !S.weapons.muzzleloader) S.weapons.rifle = true;
    S.states = [...f.querySelectorAll('[name="states"]:checked')].map(x => x.value); if (!S.states.length) S.states = ALL_ST.slice();
    S.always = [...f.querySelectorAll('[name="always"]:checked')].map(x => x.value).filter(x => S.states.includes(x));
    S.otc = q("otc").checked; S.priv = q("priv").checked;
  }

  // ---------- run ----------
  let RES = null, RES_KEY = "", BUSY = false, FORM_OPEN = false;
  function ptsMap() {
    const out = {};
    for (const st of ALL_ST) for (const sp of ["E", "D", "P"]) { const v = myPts(st, sp, false); if (v) out[st + sp] = v; }
    for (const sp of ["E", "D"]) { const v = myPts("MT", sp, true); if (v) out["MT" + sp + "pref"] = v; }
    { const v = myPts("UT", "D", true); if (v) out.UTDpref = v; }
    return out;
  }
  function compute(cb) {
    const pts = ptsMap(), key = JSON.stringify([S, pts]);
    if (RES && RES_KEY === key) return cb();
    BUSY = true; paint();
    setTimeout(() => {
      try {
        if (!window.__creepSet) { const by = {}; for (const st in DRAW) by[st] = DRAW[st].hunts || []; Odds.setCreepPriors(Odds.creepPriors(by)); window.__creepSet = true; }
        RES = Planner.run({ DRAW, TROPHY: TROPHY && TROPHY.units, TROPHY_EST: typeof TROPHY_EST !== "undefined" && TROPHY_EST ? TROPHY_EST.units : null, Odds, PRICES, OTC, pts, Y0: startYear(),
          access: window.accessFor, harvest: window.harvestFor }, S);
        RES.pts = pts; RES_KEY = key; window.__planMs = RES.ms;
      } catch (e) { RES = { error: String(e && e.stack || e) }; RES_KEY = ""; }
      BUSY = false; cb();
    }, 30);
  }

  // ---------- results ----------
  const KIND = {
    burn: ["Burn points", "var(--premier)", "Spends your points here on a top hunt."],
    draw: ["Draw", "var(--easy)", "A good chance at your current points."],
    second: ["2nd choice", "var(--easy)", "Point as 1st choice, this hunt as 2nd choice: drawing it doesn't cost your points."],
    lottery: ["Lottery", "var(--mid)", "Random draw, no points."],
    combo: ["Combo draw", "var(--mid)", "Montana general license draw (preference points)."],
    early: ["Uses points early", "var(--long)", "Needed to reach your confidence target; spends points you were building."]
  };
  function appHTML(a, y) {
    const c = a.c, h = c.h, k = KIND[a.kind] || KIND.draw, pts = (y.ptsBefore[a.g] || 0);
    const swing = a.swing ? "Long shot" : null;
    const inch = window.trophyInches && c.rated ? ` (${window.trophyInches(c.sp, c.q)})` : "";
    const tro = x => x.rated ? x.q + "/5" : x.est ? "~" + x.q + "/5" : "not rated";
    const lowDemand = (() => { const Y = h.years[Object.keys(h.years).sort().pop()] || {}; const n = (Y.NR || {}).apps; return n == null || n >= 10 ? "" : n === 0 ? " · no nonresident applicants last draw (low demand; odds are a rough guide)" : ` · only ${n} nonresident applicant${n === 1 ? "" : "s"} last draw`; })();
    return `<div class="app">
      <div class="ah"><span class="tag" style="color:${swing ? "var(--long)" : k[1]}" title="${esc(k[2])}">${swing || k[0]}</span>
        <b>${SN[a.st]} ${SPS[a.sp].toLowerCase()}</b><span class="odds">${P100(a.p)}</span></div>
      <div class="pm">${esc(h.label || h.id)} · ${window.bagLabel ? bagLabel(h) : ""}${a.optional ? " · bonus hunt" : ""}</div>
      ${(() => { const sn = window.seasonFor ? seasonFor(h) : null; return sn ? `<div class="pm"><b>${sn.year} season:</b> ${esc(sn.text)}</div>` : ""; })()}
      ${a.choices ? `<div class="pm"><b>Choices:</b> ${a.choices.map((x, i) => `${i + 1}. ${esc(x.c.h.label || x.c.h.id)} (${P100(x.p)}, trophy ${tro(x.c)})`).join(" · ")}. The odds shown are for drawing any of the three.</div>` : ""}
      ${a.combo ? `<div class="pm"><b>Montana:</b> ${c.general ? "" : `apply for the ${a.sp === "E" ? "Big Game (elk)" : "Deer"} Combo with this permit (the permit only counts if the combo draws). `}${a.combo.buy ? `Buy a preference point with the application: you'll draw the combo with ${a.combo.drawWith} point${a.combo.drawWith === 1 ? "" : "s"}` : a.combo.have >= 3 ? "You're at the 3-point maximum: no point to buy" : "Don't buy a point this time: with 0 points you're in the random 25% pool"} (combo odds ${P100(a.combo.p)}).</div>` : ""}
      <div class="pm">${a.kind === "burn" || a.kind === "early" ? `Uses ${pts} pt${pts === 1 ? "" : "s"} · ` : POINT_ST(a.st) && a.kind !== "second" ? `${pts} pts · ` : a.kind === "second" ? `Point ${pts}→${pts + 1} and hunt · ` : ""}Trophy ${a.choices ? "by choice, above" : c.rated ? c.q + "/5" + inch : c.est ? "~" + c.q + "/5 (est.)" : "not rated"} · tag ~${money(a.cost)}${lowDemand}</div>
      ${c.acc || c.succ != null ? `<div class="pm">${c.acc ? `Public land ${Math.round(c.acc.pub * 100)}%${c.acc.wild >= 0.15 && a.st === "WY" ? ` · ${Math.round(c.acc.wild * 100)}% wilderness (guide needed there)` : ""}` : ""}${c.acc && c.succ != null ? " · " : ""}${c.succ != null ? `hunter success ${Math.round(c.succ * 100)}%` : ""}</div>` : ""}
      <button type="button" class="maplink" data-st="${a.st}" data-hid="${esc(h.id)}">Show on map</button>
    </div>`;
  }
  const POINT_ST = st => ["CO", "WY", "UT", "AZ", "NV", "OR", "MT"].includes(st);
  const gName = g => { const st = g.slice(0, 2), sp = g[2]; return `${SN[st]} ${sp === "D" ? "deer" : SPS[sp].toLowerCase()}${g.endsWith("pref") ? " combo" : ""}`; };

  function resultsHTML() {
    if (BUSY) return `<p class="note" role="status">Building your plan: checking every draw hunt and simulating the draws…</p>`;
    if (!RES) return "";
    if (RES.error) return `<p class="warn">The planner hit an error: ${esc(RES.error.slice(0, 300))}</p>`;
    const R = RES, st = R.stats, n = R.path.length;
    const minF = Math.min(...st.map(s => s.filled)), maxF = Math.max(...st.map(s => s.filled));
    const tags = st.reduce((a, s) => a + s.tags, 0) / n, elk = st.reduce((a, s) => a + s.elk, 0) / n;
    const cost = R.path.reduce((a, y) => a + y.cost.expected, 0) / n, up = R.path.reduce((a, y) => a + y.cost.upfront, 0) / n;
    const req = S.slots.filter(s => !s.optional);
    let html = `<h2 id="plan-top">Your plan</h2>
      ${(S.party || 1) > 1 ? `<p class="note">${PARTY} Hunts with too few nonresident tags for a party of ${S.party} are left out.</p>` : ""}
      <p class="lede">${S.always.length ? `Always applying in ${S.always.map(s => SN[s]).join(" and ")}. ` : ""}Based on ${R.ncands.toLocaleString()} draw hunts that fit, your points, and ${n} years of draws simulated 300 times.</p>
      <div class="kpis">
        <div><b>${P100(minF)}${maxF - minF > 0.02 ? "–" + P100(maxF) : ""}</b><span>chance each year that your ${req.length} required hunt${req.length === 1 ? "" : "s"} come${req.length === 1 ? "s" : ""} through by draw</span></div>
        <div><b>${P100(R.every)}</b><span>chance every year of the plan works out by draw alone${S.otc ? " (OTC backups cover the rest)" : ""}</span></div>
        <div><b>${tags.toFixed(1)}</b><span>tags a year on average</span></div>
        <div><b>${P100(elk)}</b><span>chance of at least one elk tag in a year</span></div>
        <div><b>${R.q4PerPlan.toFixed(1)}</b><span>hunts in units rated 4+ for trophy over ${n} years</span></div>
        <div><b>${money(cost)}</b><span>expected cost a year (${money(up)} paid when applying, part refunded if you don't draw)</span></div>
      </div>`;
    // coming up
    const today = new Date(); today.setHours(0, 0, 0, 0);
    const next = (typeof DATES !== "undefined" ? DATES : []).filter(d => S.states.includes(d[1])).map(d => ({ d, dt: new Date(d[0] + "T12:00:00") }))
      .filter(x => x.dt >= today && (x.dt - today) / 864e5 <= 120).sort((a, b) => a.dt - b.dt).slice(0, 6);
    if (next.length) html += `<div class="callout"><h3>Coming up</h3><ol>${next.map(x => `<li><b>${x.dt.toLocaleDateString("en-US", { month: "short", day: "numeric" })} · ${SN[x.d[1]]}.</b> ${esc(x.d[2])}${x.d[3] ? " (date estimated)" : ""}</li>`).join("")}</ol></div>`;
    // year by year
    html += `<h2>Year by year</h2><p class="note">Tap a year to open it. Each year lists every application to send. The plan below follows the most likely results; if a draw goes the other way, your points carry over and next year's plan shifts. The odds already account for that.</p><div id="years">`;
    R.path.forEach((y, i) => {
      const s = st[i];
      const over = S.budget && y.cost.expected > S.budget;
      const pts = y.points.map(a => `${gName(a.g)} <span class="ptn">${y.ptsBefore[a.g] || 0}→${(y.ptsBefore[a.g] || 0) + 1}</span>`).join(" · ");
      const need = new Set(S.slots.filter(sl => !sl.optional).flatMap(sl => Object.keys(sl.sp)));
      const otcList = y.otc.filter(o => need.has(o.sp)).sort((a, b) => (a.sp === "E" ? 0 : 1) - (b.sp === "E" ? 0 : 1) || b.odds - a.odds).slice(0, 3);
      const otc = otcList.length && s.filled < 0.995 ? `<p class="pm"><b>If draws fall short (${P100(1 - s.filled)} of the time):</b> ${otcList.map(o => esc(o.label)).join("; ")}.</p>` : "";
      const names = y.apps.map(a => `${a.st} ${SPS[a.sp].toLowerCase()}`);
      html += `<details class="yrd"${i === 0 ? " open" : ""}><summary><span class="y">${y.year}</span>
        <span class="ystat"><span><b>${P100(s.filled)}</b> required hunts filled</span><span><b>${s.tags.toFixed(1)}</b> tags expected</span><span><b>${money(y.cost.expected)}</b></span></span>
        <span class="ysum">${esc(names.join(" · ") || "points only")}</span></summary><div class="body">
        ${y.apps.length ? y.apps.map(a => appHTML(a, y)).join("") : `<p class="note">No draw applications needed beyond points this year.</p>`}
        ${pts ? `<p class="pbank"><span class="tag" style="color:var(--mid)">Points only</span>${pts}</p>` : ""}
        ${(y.conflicts || []).map(([a, b]) => `<p class="warn">Season overlap: ${SN[a.st]} ${SPS[a.sp].toLowerCase()} and ${SN[b.st]} ${SPS[b.sp].toLowerCase()} don't leave ${S.huntDays || 5} days each. If you draw both, plan on hunting one short or turning one back where the state allows it.</p>`).join("")}
        ${otc}
        ${s.filled < 0.995 ? (() => { const bs = [...new Set(y.apps.map(a => a.st).concat(S.states))].filter(st => BACKUP[st] && S.states.includes(st)).slice(0, 3).map(st => BACKUP[st]); return bs.length ? `<p class="pm"><b>Other second chances:</b> ${bs.join("; ")}.</p>` : ""; })() : ""}
        ${y.cut ? `<p class="note">${y.cut} application${y.cut > 1 ? "s or point purchases" : " or point purchase"} left out to stay within your ${money(S.budget)} budget.</p>` : ""}
        <p class="pcost${over ? " over" : ""}">Paid when applying ${money(y.cost.upfront)}${y.cost.refundable ? ` (${money(y.cost.refundable)} of it refunded if you don't draw)` : ""} · expected total ${money(y.cost.expected)} · if every tag draws ${money(y.cost.allDrawn)}${over ? ` · over your ${money(S.budget)} budget` : ""}</p>
      </div></details>`;
    });
    html += `</div>`;
    // rotation table
    const groups = [...new Set(R.path.flatMap(y => y.apps.map(a => a.g).concat(y.points.map(a => a.g))))].filter(g => POINT_ST(g.slice(0, 2))).sort();
    const cell = (y, g) => {
      const a = y.apps.find(x => x.g === g), pt = y.ptsBefore[g] || 0;
      if (a) return a.kind === "second" ? `<td class="rot hunt2" title="2nd-choice hunt, point kept">2nd<small>${pt}</small></td>` : `<td class="rot hunt" title="${esc(a.c.h.label || "")}">${a.kind === "burn" || a.kind === "early" ? "★" : "●"}<small>${pt}</small></td>`;
      return y.points.find(x => x.g === g) ? `<td class="rot" title="buy a point">+<small>${pt}</small></td>` : `<td class="rot">·</td>`;
    };
    const tgt = g => { const t = (R.path[R.path.length - 1].targets || {})[g] || (R.path[0].targets || {})[g]; return t ? `${esc(t.c.h.label || t.c.h.id).slice(0, 48)} · trophy ${t.c.rated ? t.c.q + "/5" : "–"}` : "–"; };
    html += `<h2>Point rotation</h2><p class="note">★ spends points on a top hunt · ● draw at current points · 2nd hunts as a 2nd choice and keeps building · + point only. Small numbers are points going in.</p>
      <div class="tbl"><table class="rott"><thead><tr><th>State</th>${R.path.map(y => `<th>${String(y.year).slice(2)}</th>`).join("")}<th>Building toward</th></tr></thead><tbody>
      ${groups.map(g => `<tr><td>${gName(g)}</td>${R.path.map(y => cell(y, g)).join("")}<td class="note">${tgt(g)}</td></tr>`).join("")}
      </tbody></table></div>`;
    html += `<details class="dt"><summary>How the planner decides</summary><div class="note">
      <p>For every point state and species it finds the best hunt your points can reach within your strategy's horizon and the year your odds hit about 70%: that's the "building toward" hunt, and it's not spent on filler before then. Each year it starts with the hunts whose time has come (staggered so they don't all land at once) plus your always-apply lottery states, then adds the applications that most raise the chance of getting every required hunt, until it reaches your confidence target. That can mean more applications than hunts you need. Everything else buys a point.</p>
      <p>Draw odds come from each state's results replayed with you in them (with point creep); the year-by-year chances come from simulating all the draws 300 times. Only tags legal for a mature buck or bull count. Trophy ratings are by unit; a rifle either-sex tag counts a point lower because it's mostly a cow or doe hunt.</p>
      <p>Prices are 2026 nonresident fees and will change. Check each state's own numbers before applying.</p></div></details>`;
    return html;
  }

  function paint() {
    const root = document.getElementById("plan-root"); if (!root) return;
    root.innerHTML = formHTML() + `<div id="plan-out">${resultsHTML()}</div>`;
    wire();
  }
  function render() {
    const root = document.getElementById("plan-root"); if (!root) return;
    if (!ALL_ST.some(st => DRAW[st])) { root.innerHTML = formHTML() + `<p class="note">Loading draw data…</p>`; wire(); return; }
    compute(paint);
  }
  function wire() {
    const root = document.getElementById("plan-root"), f = document.getElementById("goal");
    if (!root.__mapWired) { root.__mapWired = true; root.addEventListener("click", e => { const b = e.target.closest(".maplink"); if (!b) return;
      if (b.dataset.hid && window.showHuntOnMap) window.showHuntOnMap(b.dataset.st, b.dataset.hid); }); }
    if (!f) return;
    const gb = document.getElementById("goalbox"); if (gb) gb.querySelector("summary").addEventListener("click", () => { FORM_OPEN = !gb.open; });
    f.addEventListener("submit", e => { e.preventDefault(); readForm(); save(); RES_KEY = ""; FORM_OPEN = false; compute(() => { paint(); const t = document.getElementById("plan-top"); if (t) t.scrollIntoView({ behavior: "smooth", block: "start" }); }); });
    f.addEventListener("change", e => { if (/^s\d+sp$/.test(e.target.name)) { readForm(); paint(); } });   // show/hide the Coues option
    document.getElementById("slot-add").onclick = () => { readForm(); S.slots.push({ sp: { D: 1 }, every: 1, optional: true }); paint(); };
    f.querySelectorAll("[data-del]").forEach(b => b.onclick = () => { readForm(); S.slots.splice(+b.dataset.del, 1); paint(); });
    document.getElementById("goal-reset").onclick = () => { S = clone(DEF); save(); RES_KEY = ""; render(); };
  }
  window.renderPlan = render;
})();
