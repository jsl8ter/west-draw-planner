# Trophy rating research brief

Goal: give each UNRATED hunt unit a 1-5 trophy score for a nonresident DIY hunter planning draw applications. A wrong
score misdirects years of preference points, so accuracy and honesty about confidence matter more than coverage.

Scale = what a typical GOOD MATURE male taken in that unit scores, gross Boone & Crockett inches:
| score | Elk (E) | Mule deer (D) | Coues (C) | Pronghorn (P) |
| 1 | under 270 | under 145 | under 80 | under 70 |
| 2 | 270-300 | 145-160 | 80-90 | 70-74 |
| 3 | 300-330 | 160-175 | 90-100 | 74-78 |
| 4 | 330-360 | 175-190 | 100-110 | 78-82 |
| 5 | 360+ | 190+ | 110+ | 82+ |

Your input file <ST>_todo.json lists the unrated units per species (unit ids exactly as the app uses them) and a few
already-rated units from the same state as calibration examples (match their standard).

Evidence, best first: state wildlife agency harvest reports / herd-unit (DAU) management plans / antler-point or
age-class statistics / horn-length data; Boone & Crockett and Pope & Young entries by county; publicly readable unit
write-ups (Huntin' Fool, Eastmans, onX, state hunt-planner pages, outfitter-neutral articles). Use WebSearch/WebFetch.
Do not log into or copy from paid/subscriber-only content. Write the "why" in your own words (max 140 characters).

Rules:
- "basis":"unit" when the evidence is about that unit; "basis":"region" when you are applying evidence for the herd
  unit / DAU / management zone / county that contains it (name it in "why"). Region-based scores are fine and expected
  for ordinary units, but say so.
- "conf": "high" (unit-specific numbers), "med" (consistent qualitative sources or herd-unit data), "low" (thin).
- If you can find nothing credible for a unit, DO NOT guess: leave it out and list it under "no_evidence".
- Don't inflate: ordinary general/opportunity units are 1-2. A 4 or 5 needs explicit evidence.
- Private-land-dominated units: note it in "why".
- "src": the single best URL you actually opened for that rating.

Write the result to /home/claude/trophy_research/<ST>.json (valid JSON):
{"state":"<ST>","ratings":{"E":{"<unit>":{"s":3,"why":"...","src":"https://...","basis":"unit|region","conf":"high|med|low"}},"D":{},"C":{},"P":{}},
 "no_evidence":{"E":["..."]},"notes":"anything systematic I should know, incl. calibration disagreements with the examples"}
Use the unit ids exactly as given. Validate the file parses before finishing. Do not edit any other files.
Final reply: counts per species (unit/region basis, no_evidence) and any already-rated example you think is wrong, in under 150 words.
