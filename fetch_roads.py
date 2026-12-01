"""Download road shapes for the TRIC routes from OpenStreetMap (Overpass API) and resample them into points.

Writes road_points.csv: Route, Way (OSM way id), Seq (order along the way), Latitude, Longitude (one point about every 50 m along each road).
"""
import csv
import json
import math
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
BBOX = "39.36,-119.75,39.66,-119.15"  # south, west, north, east
ROUTES = {  # OSM ref regex -> our route name
    "I-80": '"ref"~"^I 80$"',
    "USA Parkway": '"ref"~"SR 439"',
    "US 50": '"ref"~"^US 50$"',
    "US 95A": '"ref"~"US 95 ?A|US 95 Alt"',
    "SR 427": '"ref"~"SR 427"',
}
STEP_M = 50  # close enough that the dots read as a line when zoomed in


def overpass(q):
    data = urllib.parse.urlencode({"data": q}).encode()
    req = urllib.request.Request("https://overpass-api.de/api/interpreter", data=data,
                                 headers={"User-Agent": "RenoCrashTableau/1.0"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.load(r)


def dist(a, b):
    dy = (b[0] - a[0]) * 111320
    dx = (b[1] - a[1]) * 111320 * math.cos(math.radians(a[0]))
    return math.hypot(dx, dy)


def resample(coords):
    pts, carry = [coords[0]], 0.0
    for a, b in zip(coords, coords[1:]):
        d = dist(a, b)
        t = STEP_M - carry
        while t <= d:
            f = t / d
            pts.append((a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])))
            t += STEP_M
        carry = (carry + d) % STEP_M
    return pts


rows = []
for route, tag in ROUTES.items():
    q = f'[out:json][timeout:120];way["highway"][{tag}]({BBOX});out geom;'
    cache = HERE / "roads_raw" / f"{route.replace(' ', '_')}.json"
    cache.parent.mkdir(exist_ok=True)
    if cache.exists():
        ways = json.loads(cache.read_text())
    else:
        for attempt in range(4):  # the public Overpass server sometimes answers 502/504
            try:
                ways = overpass(q)["elements"]
                break
            except Exception as e:
                print(f"  {route}: {e}, retrying")
                import time; time.sleep(20)
        else:
            raise SystemExit(f"{route}: Overpass failed 4 times")
        cache.write_text(json.dumps(ways))
    n0 = len(rows)
    for w in ways:
        # keep one carriageway of divided highways (OSM draws both); oneway ways heading east/south kept
        g = [(p["lat"], p["lon"]) for p in w.get("geometry", [])]
        if len(g) < 2:
            continue
        if w.get("tags", {}).get("oneway") == "yes" and (g[-1][1] < g[0][1] if route != "USA Parkway" else g[-1][0] > g[0][0]):
            continue
        for seq, (lat, lon) in enumerate(resample(g)):
            rows.append([route, f"{route}|{w['id']}", seq, round(lat, 5), round(lon, 5)])
    print(f"{route}: {len(ways)} OSM ways, {len(rows) - n0} points")
with open(HERE / "road_points.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["Route", "Way", "Seq", "Latitude", "Longitude"])
    w.writerows(rows)
print("wrote road_points.csv", len(rows))

