"""Download every reported crash in the map area from NDOT's public crash service (rolling 5 years, all severities).

Service: https://gis.dot.nv.gov/rhgis/rest/services/TSE_Crash/PublicCrashData/FeatureServer/0
Writes ndot_crashes.csv: CrashNum, Year, Date, Severity (KABCO: K fatal, A serious injury, B minor injury,
C possible injury, O property damage only, N/U not stated), Street, Fatalities, Injured, Latitude, Longitude.
"""
import csv, json, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
URL = "https://gis.dot.nv.gov/rhgis/rest/services/TSE_Crash/PublicCrashData/FeatureServer/0/query"
BOX = {"xmin": -119.71, "ymin": 39.36, "xmax": -119.15, "ymax": 39.66, "spatialReference": {"wkid": 4326}}
p = {"where": "1=1", "geometry": json.dumps(BOX), "geometryType": "esriGeometryEnvelope", "inSR": 4326,
     "spatialRel": "esriSpatialRelIntersects", "outSR": 4326, "returnGeometry": "true", "resultRecordCount": 50000,
     "outFields": "CrashNum,CrashDate,CrashSeverity,Street1Located,NumFatalities,NumInjured", "f": "json"}
p.update(resultRecordCount=2000, orderByFields="OBJECTID", outFields=p["outFields"] + ",OBJECTID")
feats, seen = [], set()
while True:  # the server caps each answer, so page through with resultOffset
    p["resultOffset"] = len(feats)
    req = urllib.request.Request(URL, data=urllib.parse.urlencode(p).encode(), headers={"User-Agent": "Mozilla/5.0"})
    page = json.load(urllib.request.urlopen(req, timeout=300))["features"]
    new = [x for x in page if x["attributes"]["OBJECTID"] not in seen]
    seen.update(x["attributes"]["OBJECTID"] for x in new)
    feats += new
    if not new:
        break
with open(HERE / "ndot_crashes.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["CrashNum", "Year", "Date", "Severity", "Street", "Fatalities", "Injured", "Latitude", "Longitude"])
    for x in feats:
        a, g = x["attributes"], x.get("geometry") or {}
        if "x" not in g:
            continue
        d = datetime.fromtimestamp(a["CrashDate"] / 1000, timezone.utc).date()
        w.writerow([a["CrashNum"], d.year, d.isoformat(), a["CrashSeverity"] or "U", (a["Street1Located"] or "").strip(),
                    a["NumFatalities"] or 0, a["NumInjured"] or 0, round(g["y"], 6), round(g["x"], 6)])
print("wrote ndot_crashes.csv", len(feats))
