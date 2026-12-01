"""Download NHTSA FARS national files and keep fatal crashes in Washoe, Storey and Lyon counties, NV.

Writes fars_crashes.csv (one row per fatal crash). Raw zips are cached in fars_raw/.
FARS codes: STATE 32 = Nevada; COUNTY 19 = Lyon, 29 = Storey, 31 = Washoe.
"""
import csv
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAW = HERE / "fars_raw"
RAW.mkdir(exist_ok=True)
YEARS = range(2010, 2025)
COUNTIES = {19: "Lyon", 29: "Storey", 31: "Washoe"}
URL = "https://static.nhtsa.gov/nhtsa/downloads/FARS/{y}/National/FARS{y}NationalCSV.zip"


def get(y):
    dst = RAW / f"FARS{y}NationalCSV.zip"
    if not dst.exists() or dst.stat().st_size < 1_000_000:
        req = urllib.request.Request(URL.format(y=y), headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=300) as r, open(dst, "wb") as f:
            f.write(r.read())
    return dst


def rows(y, zpath):
    with zipfile.ZipFile(zpath) as z:
        name = next(n for n in z.namelist() if n.lower().endswith("accident.csv"))
        with z.open(name) as fh:
            for r in csv.DictReader(io.TextIOWrapper(fh, encoding="latin-1")):
                r = {k.replace("ï»¿", "").lstrip("﻿").upper().strip(): v for k, v in r.items()}  # 2021+ files start with a BOM
                if int(r["STATE"]) != 32 or int(r["COUNTY"]) not in COUNTIES:
                    continue
                lat, lon = float(r.get("LATITUDE") or 0), float(r.get("LONGITUD") or 0)
                if not (35 < lat < 43 and -121 < lon < -114):
                    lat = lon = None  # 77.7777 / 88.8888 / 99.9999 = not reported
                yield {
                    "Year": y, "Month": int(r["MONTH"]), "County": COUNTIES[int(r["COUNTY"])],
                    "Case": r["ST_CASE"], "Fatalities": int(r["FATALS"]),
                    "Road": (r.get("TWAY_ID") or "").strip(), "Latitude": lat, "Longitude": lon,
                }


def main():
    out = []
    for y in YEARS:
        try:
            z = get(y)
        except Exception as e:  # a year not published yet
            print(f"{y}: download failed ({e})")
            continue
        got = list(rows(y, z))
        out += got
        print(f"{y}: {len(got)} fatal crashes, {sum(r['Latitude'] is None for r in got)} without location")
        sys.stdout.flush()
    with open(HERE / "fars_crashes.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    print(f"wrote fars_crashes.csv: {len(out)} crashes")


if __name__ == "__main__":
    main()
