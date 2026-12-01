"""Pull annual AADT (2007-2025) and exact coordinates for our count stations from NDOT's TRINA map service.

Rewrites aadt_stations.csv (keeps Route and Location from the existing file). 0 or blank AADT = no count that year.
"""
import csv, json, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
URL = "https://gis.dot.nv.gov/arcgis/rest/services/Applications/TRINA/MapServer/1/query"
YEARS = list(range(2007, 2026))

old = list(csv.DictReader(open(HERE / "aadt_stations.csv", encoding="utf-8")))
ids = [r["Station"] for r in old]
params = {"where": "Name IN (" + ",".join(f"'{i}'" for i in ids) + ")",
          "outFields": "Name,ROUTE_NAME,LOCATION_D,LAT_DECIMAL,LON_DECIMAL," + ",".join(f"AADT_{y}" for y in YEARS),
          "returnGeometry": "false", "f": "json"}
req = urllib.request.Request(URL + "?" + urllib.parse.urlencode(params), headers={"User-Agent": "Mozilla/5.0"})
feats = {f["attributes"]["Name"]: f["attributes"] for f in json.load(urllib.request.urlopen(req, timeout=60))["features"]}
missing = [i for i in ids if i not in feats]
print("found", len(feats), "missing", missing)
with open(HERE / "aadt_stations.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["Station", "Route", "Location", "Latitude", "Longitude"] + [str(y) for y in YEARS])
    for r in old:
        a = feats.get(r["Station"])
        if not a:
            continue
        vals = [a.get(f"AADT_{y}") or "" for y in YEARS]
        vals = ["" if v in ("", 0, None) else int(v) for v in vals]
        w.writerow([r["Station"], r["Route"], r["Location"], a["LAT_DECIMAL"], a["LON_DECIMAL"]] + vals)
        print(r["Station"], r["Route"], vals)
