"""Put retired NDOT station 0312290 (I-80, 2 mi W of the USA Pkwy interchange) back into aadt_stations.csv.

It is not in TRINA any more, but it is the only count on I-80 between Patrick and USA Parkway, where TRIC traffic
leaves the freeway. 2014-2023 = NDOT's 2023 Washoe county report; other years = Mustang station (0310071) x the
average ratio between the two in 2014-2023, listed in EstimatedYears. Run after fetch_trina.py.
"""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
PDF = {2014: 27100, 2015: 28800, 2016: 32000, 2017: 37500, 2018: 40500, 2019: 39500, 2020: 38000,
       2021: 43500, 2022: 41000, 2023: 39500}
path = HERE / "aadt_stations.csv"
rows = list(csv.DictReader(open(path, encoding="utf-8")))
fields = list(rows[0].keys())
if "EstimatedYears" not in fields:
    fields.append("EstimatedYears")
rows = [r for r in rows if r["Station"] != "0312290"]
mustang = next(r for r in rows if r["Station"] == "0310071")
ratio = sum(PDF[y] / float(mustang[str(y)]) for y in PDF) / len(PDF)
new = {"Station": "0312290", "Route": "I-80", "Location": "2 mi W of the USA Pkwy Intch (Washoe; retired station)",
       "Latitude": 39.5645, "Longitude": -119.522, "EstimatedYears": ""}
est = []
for y in range(2007, 2026):
    if y in PDF:
        new[str(y)] = PDF[y]
    elif mustang.get(str(y)):
        new[str(y)] = int(round(float(mustang[str(y)]) * ratio, -2))
        est.append(str(y))
    else:
        new[str(y)] = ""
new["EstimatedYears"] = ";".join(est)
rows.append(new)
with open(path, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=fields)
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in fields})
print(f"ratio to Mustang {ratio:.3f}; estimated years {est}")
print({y: new[str(y)] for y in range(2010, 2026)})
