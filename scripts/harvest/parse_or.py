import _dump
B = "https://myodfw.com/sites/default/files/2026-04/"
_dump.run("OR", {n: B + n + ".pdf" for n in ["Buck_Deer_Any_Legal_Weapon_Harvest_Summary", "Buck_Deer_Archery_Harvest_Summary",
    "Buck_Deer_Muzzleloader_Harvest_Summary", "Antlerless_Deer_Harvest_Summary", "Elk_Any_Legal_Weapon_Harvest_Summary",
    "Elk_Archery_Harvest_Summary", "Elk_Muzzleloader_Harvest_Summary", "Pronghorn_Harvest_Summary"]})
