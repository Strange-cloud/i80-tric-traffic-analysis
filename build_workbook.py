"""Rebuild I80_TRIC.twbx from the Tableau-saved original, styled per TABLEAU_DESIGN_MANUAL.md.

Run:  python build_workbook.py
Always starts from I80_TRIC_backup_2026-11-27_original.twbx (the file saved from Tableau Public),
swaps in the new map data + extract, and rewrites the worksheets, dashboard and windows.
"""
import csv
import math
import re
import re
import shutil
import uuid
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import scenario_model as SM  # owner: 4 options (do nothing / widening / + starter train / + full train)
from tableauhyperapi import Connection, CreateMode, HyperProcess, Inserter, TableDefinition, TableName, Telemetry

HERE = Path(__file__).resolve().parent
SRC = HERE / "I80_TRIC_backup_2026-11-27_original.twbx"
OUT = HERE / "I80_TRIC.twbx"
WORK = HERE / "build_tmp"

# ---- design tokens (TABLEAU_DESIGN_MANUAL.md) ----
PAGE, CARD = "#F4F5F7", "#FFFFFF"
BLUE, ORANGE, GRAY = "#2E6DB4", "#E8833A", "#B8BEC6"
T1, T2, T3 = "#1F2328", "#3D444D", "#6E7781"
BOOK, SEMI = "Tableau Book", "Tableau Semibold"

MAP_DS = "federated.0hxfpec0muljm61au9lua1619kev"
CAP_DS = "federated.1evvqp01cnmjrb111vj46010f56u"
MAP_HYPER = "Data/TableauTemp/#TableauTemp_0iwu09v0hg396i1exb6qn1l2uawx.hyper"
M, C = f"[{MAP_DS}]", f"[{CAP_DS}]"

T_ACTUAL, T_FORECAST = "NDOT count", "Forecast"


def q(s):
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace("'", "&apos;").replace('"', "&quot;"))


def sid():
    return "{" + str(uuid.uuid4()).upper() + "}"


def run(text, size=9, color=T2, bold=False, italic=False, font=BOOK):
    a = f" fontcolor='{color}' fontname='{font}' fontsize='{size}'"
    if bold:
        a += " bold='true'"
    if italic:
        a += " italic='true'"
    return f"<run{a}>{q(text)}</run>"


NL = "<run>Ã†&#10;</run>"

# =====================================================================
# 1. Map data: every FARS fatal crash, Reno to Fernley, coloured by period
# =====================================================================
BOX = (39.36, 39.66, -119.71, -119.15)  # map extent: Vista Blvd (east Sparks) to Fernley / Silver Springs
# roads into TRIC: I-80, USA Parkway (SR-439), US 50 / 50A, US 95A and SR-427 (Fernley)
ROUTE = re.compile(r"I-?80|IH-?80|SR-?439|USA P(KWY|ARKWAY)|US-?50|US-?95 ?A(LT)?|ALT(ERNATE)? ?95|SR-?427", re.I)
T_OTHER, OTHER_GRAY = "Other fatal crash nearby", "#C9CED6"
T_CRASH, CRASH_PURPLE = "Fatal crash on a road into TRIC", "#5B2A86"  # purple: orange/red now mean traffic
# traffic lines: vehicles a day / the road's daily capacity that year (owner asked for green / yellow / red)
TRAFFIC_BANDS = [(0.60, "Under 60% of road capacity", "#1A9850"),   # owner: green / yellow / red by share of capacity
                 (0.85, "60â€“85% of capacity (busy)", "#F4C430"),
                 (9e9, "Over 85% of capacity (near or past full)", "#D73027")]
FORECAST_YEARS = list(range(2026, 2033)) + [2035, 2040, 2045, 2050]  # owner: options run to 2050
WIDEN_START, WIDEN_DONE = 2027, 2032  # NDOT: construction ~2027-2031
T_WIDE, WIDE_BLUE = "I-80 widened to 3 lanes each way (2032+)", "#2E6DB4"
LIMIT2, LIMIT3 = ((round(SM.CAP_2LANE * 0.94), round(SM.CAP_2LANE * 1.06)),
                  (round(SM.CAP_3LANE * 0.94), round(SM.CAP_3LANE * 1.06)))  # owner: busiest-hour capacity (scenario_model.daily_capacity), shown as a day's traffic


def ylabel(y):
    """Pages value: forecast years are labelled so viewers can tell them apart."""
    return f"{y} (forecast)" if y >= FORECAST_YEARS[0] else str(y)


PERIODS = [(2010, 2014), (2015, 2019), (2020, 2024)]  # traffic for 2010-13 and 2024 is estimated
P_COLORS = ["#FFD39B", "#F28C28", "#B5400B"]  # one-hue orange ramp, light = older
T_PROJ, T_PLACE = "TRIC project", "Town"
T_LOC = T_PROJ  # legacy name
LOC_BLACK = "#000000"
YEARS = list(range(2010, 2033)) + [2035, 2040, 2045, 2050]  # counts 2010-25, forecast 2026-32, then every 5 years
PROJ_BLUE, PLACE_WHITE = "#2E6DB4", "#1F2328"  # brighter than the manual's blue so it reads on satellite
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
PROJECTS = [  # name, lat, lon, opened, label, precise?
    ("Tesla Gigafactory", 39.538, -119.440, "Jul 2016", "Tesla Gigafactory (2016)", True),
    ("Switch data center campus", 39.552, -119.470, "2016â€“17", "Switch (2016â€“17)", False),
    ("Google land purchase (1,210 acres)", 39.512, -119.420, "Apr 2017", "Google land (2017)", False),
    ("USA Parkway extension to US 50", 39.470, -119.380, "Sep 2017", "USA Pkwy extended to US 50 (2017)", False),
    ("Tesla $3.6B expansion", 39.531, -119.432, "Jan 2023 (announced)", "", False),
]
PLACES = [("Sparks (Vista Blvd)", 39.527, -119.700), ("Fernley", 39.6080, -119.2518),
          ("Silver Springs", 39.4155, -119.2246)]


def inside(lat, lon, b):
    return b[0] <= lat <= b[1] and b[2] <= lon <= b[3]


def load_fars():
    out = []
    for r in csv.DictReader(open(HERE / "fars_crashes.csv", encoding="utf-8")):
        if r["Latitude"]:
            r["lat"], r["lon"], r["yr"] = float(r["Latitude"]), float(r["Longitude"]), int(r["Year"])
            out.append(r)
    return out


def on_route(r):
    return inside(r["lat"], r["lon"], BOX) and bool(ROUTE.search(r["Road"]))


def period_labels(fars):
    labels = []
    for a, b in PERIODS:
        n = sum(1 for r in fars if a <= r["yr"] <= b and on_route(r))
        o = sum(1 for r in fars if a <= r["yr"] <= b and inside(r["lat"], r["lon"], BOX) and not on_route(r))
        labels.append((f"{a}â€“{str(b)[2:]}: {n} on the roads into TRIC", n, o))
    return labels


def map_rows():
    fars = load_fars()
    labels = period_labels(fars)
    rows = []
    for name, lat, lon, opened, label, precise in PROJECTS:
        if name.startswith("Tesla $3.6B"):  # same site as the Gigafactory: told in its tooltip from 2023 instead
            continue
        tip = f"{name}: opened {opened}." + ("" if precise else " Location is approximate.")
        first = int(re.search(r"\d{4}", opened).group())
        for y in YEARS:
            if y >= first:  # a project appears on the map from the year it opened
                t = tip + (" Tesla announced a $3.6B expansion here in Jan 2023." if name == "Tesla Gigafactory" and y >= 2023 else "")
                rows.append([name, T_PROJ, lat, lon, ylabel(y), "", 1.2, t, label])
    for name, lat, lon in PLACES:
        for y in YEARS:
            rows.append([name, T_PLACE, lat, lon, ylabel(y), "", 1.5, name, name])
    rows = [r2 for r in rows for r2 in as_dot(r)]
    rows += traffic_rows()
    rows += stretch_rows(fars)  # one crash icon per ~2 km stretch of road per year
    # Tableau draws marks in Name order inside each Type, and (as seen) can fall back to Name order overall:
    # prefix every Name with its layer number so both orders agree (towns/factories on top, then fatal crashes).
    rank = {t: k for k, t in enumerate(draw_order()[::-1])}  # first in sort = drawn in front
    for r in rows:
        r[0] = f"{rank[r[1]]:02d} {r[0]}"
        if not r[5]:
            r[5] = ALL
    rows += cost_rows()
    return rows, labels


T_COST = "Cost"  # chart rows (not drawn on the map)
COST_LABELS = {  # chart: categories
    "build": ["Build", "Run"],
    "save": ["Less delay", "Fewer crashes", "Less driving"],
    "net": ["Net gain", "Net loss"],
    "crash": ["Crashes"],
}


TRAFFIC_YEAR = 2050


def cost_rows():
    """Owner: chart rows from scenario_model, USDOT style (7% discount, 2027-2061 = building + 30 years of use, residual
    value counted). Labels: 'Under / Over capacity' (2050 busiest hour), 'Crashes avoided', 'Net gain / Net loss' (net
    present value), 'Worth it / Costs more' (benefit-cost ratio), 'Raises / Lowers net value' (sensitivity: Opened column
    = the assumption tested). Tooltips give the all-low to all-high range (scenario_model.CASES)."""
    yearly = SM.model()
    R = {c: SM.results(c) for c in ("low", "mid", "high")}
    mid, lo, hi = R["mid"], R["low"], R["high"]
    span_yrs = f"{SM.YEARS[0]}-{SM.END_YEAR}"

    def money(v):
        v = round(v)
        return f"{'+' if v >= 0 else '-'}${abs(v):,}M"

    def span(a, b, f):
        a, b = sorted((a, b))
        return f"{f(a)} to {f(b)}"

    out = []
    for o in SM.OPTIONS:
        r = next(r for r in yearly if r["Option"] == o and r["Year"] == TRAFFIC_YEAR)
        pct = r["Demand"] / r["Capacity"] * 100
        mins = SM.delay_hours(r["VC"]) * 60
        peak = r["Demand"] * SM.peak_factor()
        out.append([f"cost {o} Traffic", T_COST, 0.0, 0.0, "", o, round(pct), "\n".join(
            [o,
             f"2050 busiest hour: about {peak:,.0f} vehicles want one direction of I-80 = {pct:.0f}% of what it can carry "
             f"({SM.LANE_CAP:,} an hour a lane)",
             f"About {r['Demand']:,} vehicles a day in all",
             *([f"Only {r['VC']:.0%} fits; the rest move to other hours or roads"] if r["Demand"] > r["Vehicles"] else []),
             *([f"Includes about {r['Induced']:,} a day of new traffic drawn by the extra room"] if r["Induced"] else []),
             *([f"The train takes about {r['CarsRemoved']:,} vehicles a day off"] if r["CarsRemoved"] else []),
             f"Range: {span(lo[o]['vc2050'], hi[o]['vc2050'], lambda v: f'{v * 100:.0f}%')} (all assumptions low to high)",
             f"About {mins:.1f} minutes lost per trip from Vista Blvd to USA Parkway, averaged over the day"]),
            "Over capacity" if round(pct) >= 100 else "Under capacity"])
        if o == "Do nothing":
            continue  # the baseline: everything else is measured against it
        m = mid[o]
        t = m["s"]
        pay = m["payback"]
        cost, ben = round(t["Cost"]), round(t["Benefits"])
        net = ben - cost  # bar = the same rounded numbers the tooltip shows
        detail = [
            f"{o}, {span_yrs} (building, then 30 years of use), today's dollars at USDOT's 7% discount rate",
            f"Cost: ${cost:,}M",
            "   " + " Â· ".join([f"build ${t['Build']:,.0f}M"]
                               + ([f"run trains ${t['Operate']:,.0f}M"] if t["Operate"] else [])
                               + ([f"extra road upkeep ${t['ExtraUpkeep']:,.0f}M"] if t["ExtraUpkeep"] else [])),
            f"Benefits: ${ben:,}M",
            "   " + " Â· ".join([f"less delay ${t['DelaySaved']:,.0f}M", f"fewer accidents ${t['CrashSaved']:,.0f}M"]
                               + ([f"less driving ${t['DrivingSaved']:,.0f}M",
                                   f"minus riders' extra time ${t['RiderTime']:,.0f}M"] if t["DrivingSaved"] else [])
                               + [f"value left in {SM.END_YEAR} ${t['Residual']:,.0f}M"]),
        ]
        out.append([f"cost {o} Cost", T_COST, 0.0, 0.0, "", o, cost, "\n".join(detail + [
            f"Net value: {money(net)} (benefits minus cost)"]), "Cost"])
        out.append([f"cost {o} Net", T_COST, 0.0, 0.0, "", o, net, "\n".join(detail + [
            f"Net value: {money(net)} (benefits minus cost)",
            f"Range: {span(lo[o]['npv'], hi[o]['npv'], money)} (all assumptions low to high)",
            f"Without discounting: {money(m['net_undisc'])}",
            f"Pays for itself: {pay}" if pay else "Does not pay for itself by 2080 (before counting value left)"]),
            "Net gain" if net >= 0 else "Net loss"])
        bcr = ben / cost
        out.append([f"cost {o} BCR", T_COST, 0.0, 0.0, "", o, round(bcr, 2), "\n".join(detail + [
            f"Returns ${bcr:.2f} for every $1 it costs (${ben:,}M / ${cost:,}M); $1.00 or more pays back",
            f"Range: {span(lo[o]['bcr'], hi[o]['bcr'], lambda v: f'{v:.2f}')} (all assumptions low to high)"]),
            "Worth it" if bcr >= 1 else "Costs more than it returns"])
        f = m["fewer"]
        out.append([f"cost {o} Crashes avoided", T_COST, 0.0, 0.0, "", o, round(f), "\n".join([
            o,
            (f"Accidents prevented, {span_yrs}: about {f:,.0f} (vs doing nothing)" if f >= 0 else
             f"About {-f:,.0f} MORE accidents than doing nothing, {span_yrs}: the new traffic it draws outweighs the safer road"),
            f"Range: {span(lo[o]['fewer'], hi[o]['fewer'], lambda v: f'{v:,.0f}')} (all assumptions low to high)",
            f"Fatal accidents: about {abs(m['fewer_fatal']):.0f} {'fewer' if m['fewer_fatal'] >= 0 else 'more'}",
            "Crash rates: NDOT's I-80 East Widening safety study (Highway Safety Manual), scaled to NDOT's 2021-25 records"]),
            "Crashes avoided" if f >= 0 else "More accidents"])
    # owner: what moves the answer (tornado): change one assumption at a time, the rest stay at the main case
    tests = {t[0]: t for t in SM.TESTS}
    for label, rb, rg in SM.sensitivity_full():
        aw, bw = SM.TEST_WORDS[label]
        _, key, va, vb, *_ = tests[label]
        for o in SM.OPTIONS[1:]:
            base = mid[o]
            for words, v, r in ((aw, va, rb[o]), (bw, vb, rg[o])):
                d = r["npv"] - base["npv"]
                if abs(d) < 0.5:
                    continue  # this value is the main case: no bar
                # owner: one mark per value tried (Name = its id, on Detail); the bar label is just the $ change;
                # the tooltip gives the actual number tried next to the main case's number
                p = d / abs(base["npv"])  # owner: change as a share of the option's net value, next to the $
                out.append([f"{money(d)} ({'+' if p >= 0 else '-'}{abs(p):.0%})", T_COST, 0.0, 0.0, sens_row(label), o, round(d), "\n".join(
                    [f"{o}", sens_tip(label, key, v, o, r, base)]
                    + ([SENS_EXPLAIN[key]] if key in SENS_EXPLAIN else []) + [
                    f"Net value: ${abs(round(d)):,}M {'better' if d > 0 else 'worse'} ({abs(p):.0%} of its {money(base['npv'])} net value)",
                    f"Return per $1 spent: ${r['bcr']:.2f} (main case ${base['bcr']:.2f})",
                    "Every other guess stays at the main case."]),
                    "Raises net value" if d > 0 else "Lowers net value"])
    return out


def sens_value(key, v, o, r):
    """Owner: the actual number behind one value tried, in plain words, as (number, sentence); the tooltip shows the
    sentence for the value tried and just the number for the main case."""
    if key == "RIDES":
        full = "full train" in o
        n = f"{round(SM._RIDES0['FULL_RIDES' if full else 'STARTER_RIDES'] * v, -2):,.0f}"
        return n, f"{n} rides a day {'at full build-out' if full else 'when it opens'}"
    if key == "WIDEN_CUT":
        return f"{1 - v:.2f}", f"CMF {1 - v:.2f}, widening cuts crashes {v:.0%}"
    if key == "GROWTH_I80":
        return f"{v:.1%}", f"{v:.1%} a year"
    if key == "INDUCED":
        return f"{v:.0%}", f"induced traffic fills {v:.0%} of the added capacity"
    if key == "LANE_CAP":
        return f"{v:,}", f"{v:,} vehicles per lane per hour"
    if key == "EXTRA_MIN":
        return f"{v} min", f"{v} extra minutes per transit trip"
    if key == "COST_FACTOR":
        n = f"${r['s']['Cost']:,.0f}M"
        return n, f"{n} total cost (present value, incl. operations)"
    if key == "DISCOUNT":
        n = f"{100 / (1 + v) ** (2040 - SM.BASE_YEAR):.0f}\u00a2"
        return n, f"$1 saved in 2040 counts as {n} today ({v * 100:g}% a year)"
    return f"{v}", f"{v}"


def sens_tip(label, key, v, o, r, base):
    """Owner: 'Train riders: 14,200 rides a day at full build-out (main case 19,000)'."""
    return f"{label}: {sens_value(key, v, o, r)[1]} (main case {sens_value(key, SM._MID[key], o, base)[0]})"


SENS_EXPLAIN = {  # owner: the two rows that needed explaining
    "INDUCED": "Induced demand: new lanes, or cars the train takes off I-80, draw new trips that fill some of the space back up.",
    "DISCOUNT": ("Real discount rate: money saved years from now counts for less than money today (USDOT's rule: 7% a year). A lower rate makes "
                 "future costs and savings both count for more, so each $1 returns more but the total loss gets bigger."),
}

def sens_row(label):
    """Tornado row header: the guess and the two values tried, in no better/worse order (the bar colour says which helps)."""
    return label  # owner: technical name only, no values or notes in brackets (they are in the tooltip)


def sens_order():
    """Assumptions, biggest swing first (averaged over the options), for the tornado's row order."""
    sw = [(label, sum(abs(g - b) for b, g in by.values())) for label, by in SM.sensitivity()]
    return [label for label, _ in sorted(sw, key=lambda x: -x[1])]


# ---- 2010-2020: estimated I-80 crash tags from NDOT stretch totals (no crash-by-crash records before 2021) ----
EST_WINDOWS = [  # years, crashes a year on I-80 Vista Blvd - USA Parkway, where the number comes from
    (range(2010, 2012), 302 / 5, "Oct 2010â€“Sep 2015 (NDOT I-80 corridor study, roughly Lockwood to USA Parkway)"),
    (range(2012, 2015), 233 / 3, "Oct 2012â€“Sep 2015 (NDOT I-80 East Widening grant application)"),
    (range(2015, 2018), 482 / 3, "Jun 2015â€“May 2018 (NDOT grant application)"),
    (range(2018, 2021), 720 / 5, "2018â€“2022 (NDOT grant application)"),
]
EST_BANDS = [(10 ** 9, "Estimated or forecast crashes that year", "TRIC/est.png")]


def estimated_i80_rows():
    """Spread each year's NDOT total along I-80 in the same pattern as the 2021-2025 crash records."""
    cells = {}
    for c in csv.DictReader(open(HERE / "ndot_crashes.csv", encoding="utf-8")):
        lat, lon = float(c["Latitude"]), float(c["Longitude"])
        if re.search(r"^IR ?80", c["Street"].upper()) and -119.70 <= lon <= -119.48 and inside(lat, lon, BOX):
            key = (int((lon + 180) / CELL_LON), int((lat + 90) / CELL_LAT))
            cells.setdefault(key, []).append((lat, lon))
    total = sum(len(v) for v in cells.values())
    out = []
    for years, per_year, source in EST_WINDOWS:
        for y in years:
            for (cx, cy), pts in cells.items():
                n = round(per_year * len(pts) / total)
                if n < 1:
                    continue
                band = next(label for cut, label, _ in EST_BANDS if n < cut)
                tip = (f"Estimated about {n} crash{'es' if n != 1 else ''} on I-80 near here in {y}. NDOT counted about "
                       f"{per_year:.0f} crashes a year on I-80 from Vista Blvd to USA Parkway in {source}; spread along the "
                       f"road in the same pattern as the 2021â€“2025 crash records. Not individual crash records.")
                lat = sum(a for a, _ in pts) / len(pts)
                lon = sum(b for _, b in pts) / len(pts)
                out.append([f"est {y} {cx} {cy}", band, round(lat, 6), round(lon, 6), ylabel(y), "", 1.0, tip, ""])
    return out + estimated_route_rows() + estimated_route_rows(FORECAST_YEARS, forecast=True)


USA_PKWY_EXIT = (39.5597, -119.4872)  # USA Parkway at I-80
USA_PKWY_OLD_KM = 9.0  # before the Sept 2017 extension to US 50, the road ran about 6 miles south of I-80


def estimated_route_rows(years=range(2010, 2021), forecast=False):
    """2010-2020 estimates for the other roads into TRIC (USA Parkway, US 50, US 95A, SR 427, and I-80 east of
    USA Parkway), which have no pre-2021 crash totals. Each ~2 km stretch keeps its 2021-2025 average crashes a year,
    scaled by traffic at the nearest NDOT count station that year vs 2021-2025 (crashes rise with traffic)."""
    stations = list(csv.DictReader(open(HERE / "aadt_stations.csv", encoding="utf-8")))
    cells = {}
    for c in csv.DictReader(open(HERE / "ndot_crashes.csv", encoding="utf-8")):
        lat, lon = float(c["Latitude"]), float(c["Longitude"])
        if not inside(lat, lon, BOX):
            continue
        road = next((name for rx, name in STREETS if rx.search(c["Street"].upper())), None)
        if road is None or (not forecast and road == "I-80" and -119.70 <= lon <= -119.48):  # study stretch handled above
            continue
        key = (road, int((lon + 180) / CELL_LON), int((lat + 90) / CELL_LAT))
        cells.setdefault(key, []).append((lat, lon))
    out = []
    for (road, cx, cy), pts in cells.items():
        lat = sum(a for a, _ in pts) / len(pts)
        lon = sum(b for _, b in pts) / len(pts)
        same = [st for st in stations if st["Route"] == road]
        st = min(same, key=lambda st: (float(st["Latitude"]) - lat) ** 2 + ((float(st["Longitude"]) - lon) * 0.77) ** 2)
        vals = station_years(st)
        base = sum(vals[y][0] for y in range(2021, 2026)) / 5
        avg = len(pts) / 5  # 2021-2025 crashes a year on this stretch
        km_from_exit = (((lat - USA_PKWY_EXIT[0]) * 111) ** 2 + ((lon - USA_PKWY_EXIT[1]) * 86) ** 2) ** 0.5
        widened_stretch = road == "I-80" and -119.70 <= lon <= -119.48
        for y in years:
            if y not in vals:
                continue
            if road == "USA Parkway" and y < 2018 and km_from_exit > USA_PKWY_OLD_KM:
                continue  # this part of USA Parkway was not built yet
            ratio = vals[y][0] / base
            widened = False  # widening cut is applied per option in stretch_rows
            n = round(avg * ratio * (0.80 if widened else 1.0))  # NDOT: widening cuts crashes ~20% (183 -> 146 a year)
            if n < 1:
                continue
            band = next(label for cut, label, _ in EST_BANDS if n < cut)
            if forecast:
                tip = (f"Forecast about {n} crash{'es' if n != 1 else ''} on {road} near here in {y}. This stretch averaged "
                       f"{avg:.1f} reported crashes a year in 2021-2025; scaled by forecast traffic at NDOT count station {st['Station']} "
                       f"({vals[y][0]:,} vehicles a day in {y} vs {base:,.0f} in 2021-2025)"
                       + (", then cut 20% for the widened I-80 (NDOT safety analysis: about 146 crashes a year instead of 183)" if widened else "")
                       + ". A projection, not crash records.")
            else:
              tip = (f"Estimated about {n} crash{'es' if n != 1 else ''} on {road} near here in {y}. This stretch averaged "
                   f"{avg:.1f} reported crashes a year in 2021-2025; scaled by traffic at NDOT count station {st['Station']} "
                   f"({vals[y][0]:,} vehicles a day in {y} vs {base:,.0f} in 2021-2025). Not individual crash records.")
            out.append([f"{'fc' if forecast else 'est'} {y} {road} {cx} {cy}", band, round(lat, 6), round(lon, 6), ylabel(y), "", 1.0, tip, ""])
    return out


# ---- all reported crashes (NDOT, 2021-2025), grouped per ~2 km stretch of road per year ----
CLUSTER_BANDS = [(10 ** 9, "Reported crashes that year", "TRIC/cluster.png")]  # owner: one size
CLUSTER_F_BANDS = [(10 ** 9, "Reported crashes that year, at least one fatal", "TRIC/cluster_f.png")]
EST_F_BANDS = [(10 ** 9, "Estimated crashes that year, at least one fatal", "TRIC/est_f.png")]
CLUSTER_PURPLE = "#1B3A5C"  # navy (name kept): not purple, so it reads apart from fatal crashes
STREETS = [(re.compile(r"^IR ?80"), "I-80"), (re.compile(r"^SR ?439|USA P"), "USA Parkway"),
           (re.compile(r"^US ?50"), "US 50"), (re.compile(r"^US ?95A|^ALT ?95"), "US 95A"), (re.compile(r"^SR ?427"), "SR 427")]
CELL_LON, CELL_LAT = 0.024, 0.018  # about 2 km each way


def cluster_rows():
    crashes = list(csv.DictReader(open(HERE / "ndot_crashes.csv", encoding="utf-8")))
    groups = {}
    for c in crashes:
        lat, lon = float(c["Latitude"]), float(c["Longitude"])
        if not inside(lat, lon, BOX):
            continue
        road = next((name for rx, name in STREETS if rx.search(c["Street"].upper())), "other roads")
        key = (int(c["Year"]), road, int((lon + 180) / CELL_LON), int((lat + 90) / CELL_LAT))
        groups.setdefault(key, []).append((lat, lon, c["Severity"]))
    out = []
    for (y, road, cx, cy), g in groups.items():
        n = len(g)
        fatal = sum(1 for *_, sv in g if sv == "K")
        injury = sum(1 for *_, sv in g if sv in ("A", "B", "C"))
        prop = sum(1 for *_, sv in g if sv == "O")
        band = next(label for cut, label, _ in CLUSTER_BANDS if n < cut)
        where = road if road != "other roads" else "local and other roads"
        tip = (f"{n} reported crash{'es' if n != 1 else ''} on {where} near here in {y}: {fatal} fatal, {injury} injury, "
               f"{prop} property damage only" + (f", {n - fatal - injury - prop} not stated" if n - fatal - injury - prop else "")
               + " (NDOT crash records).")
        lat = sum(a for a, *_ in g) / n
        lon = sum(b for _, b, _ in g) / n
        out.append([f"cluster {y} {road} {cx} {cy}", band, round(lat, 6), round(lon, 6), ylabel(y), "", 1.0, tip, ""])
    return out


FARS_ROADS = [(re.compile(r"I-?80|IH-?80"), "I-80"), (re.compile(r"SR-?439|USA P"), "USA Parkway"),
              (re.compile(r"US-?50"), "US 50"), (re.compile(r"95 ?A|ALT(ERNATE)? ?95"), "US 95A"), (re.compile(r"SR-?427"), "SR 427")]


def cell(lat, lon):
    return int((lon + 180) / CELL_LON), int((lat + 90) / CELL_LAT)


STRETCH_KM = 5  # one crash icon per ~5 km of each road into TRIC, per year
# which way each road runs, for cutting it into stretches: ("lon" = east-west, "lat" = north-south)
ROAD_AXIS = {"I-80": "lon", "USA Parkway": "lat", "US 50": "lon", "US 95A": "lat", "SR 427": "lon"}
LOCAL_AREAS = [("Sparks", 39.535, -119.690), ("Lockwood / Patrick", 39.515, -119.600),
               ("the TRIC industrial park", 39.535, -119.450), ("Wadsworth", 39.633, -119.284),
               ("Fernley", 39.608, -119.252), ("Silver Springs", 39.416, -119.225), ("Stagecoach", 39.373, -119.370)]


TRIC_EXIT_LON, FERNLEY_LON = -119.487, -119.25  # I-80 at USA Parkway; I-80 at Fernley
CORRIDORS = {  # owner: stretches run from each town icon to TRIC. label: (road, test on lat/lon)
    "I-80, Sparks to TRIC": ("I-80", lambda lat, lon: lon < TRIC_EXIT_LON),
    "I-80, TRIC to Fernley": ("I-80", lambda lat, lon: TRIC_EXIT_LON <= lon <= FERNLEY_LON),
    "USA Parkway, TRIC to Silver Springs": ("USA Parkway", lambda lat, lon: True),
}


def stretch_key(road, lat, lon):
    """Group key: (label, 0). The town-to-TRIC corridors first; every other road and street groups by the
    nearest town or area ("other roads near Fernley")."""
    for label, (r, test) in CORRIDORS.items():
        if road == r and test(lat, lon):
            return label, 0
    area = min(LOCAL_AREAS, key=lambda a: (a[1] - lat) ** 2 + ((a[2] - lon) * 0.77) ** 2)[0]
    return f"other roads near {area}", 0


_ROAD_PTS = None


def snap_to_corridor(label, lat, lon):
    """Put a corridor icon on its road, at the road point nearest the crash-weighted centre."""
    global _ROAD_PTS
    if label not in CORRIDORS:
        return lat, lon
    if _ROAD_PTS is None:
        _ROAD_PTS = [(p["Route"], float(p["Latitude"]), float(p["Longitude"]))
                     for p in csv.DictReader(open(HERE / "road_points.csv", encoding="utf-8"))]
    road, test = CORRIDORS[label]
    cand = [(a, b) for r, a, b in _ROAD_PTS if r == road and test(a, b) and inside(a, b, BOX)]
    return min(cand, key=lambda p: (p[0] - lat) ** 2 + ((p[1] - lon) * 0.77) ** 2) if cand else (lat, lon)


_STATIONS = None


def corridor_traffic(label, lat, lon, y, option=None):
    """'Traffic: 43,000 a day, 72% of capacity' from the count station nearest the icon on the corridor's road."""
    global _STATIONS
    if label not in CORRIDORS:
        return None  # mixed local roads: no single count
    if _STATIONS is None:
        _STATIONS = list(csv.DictReader(open(HERE / "aadt_stations.csv", encoding="utf-8")))
    road = CORRIDORS[label][0]
    st = min((st for st in _STATIONS if st["Route"] == road),
             key=lambda st: (float(st["Latitude"]) - lat) ** 2 + ((float(st["Longitude"]) - lon) * 0.77) ** 2)
    vals = station_years(st)
    if y not in vals:
        return None
    v = vals[y][0] - (int(round(SM.cars_removed(option, y), -2)) if option and label == "I-80, Sparks to TRIC" else 0)
    cap, _ = road_capacity(road, y, lon, option)
    return f"Traffic: {v:,} vehicles a day, {v / cap:.0%} of capacity" + (" (forecast)" if vals[y][1] == "forecast" else "")


def stretch_rows(fars):
    """One crash icon per ~5 km stretch of each road into TRIC per year (local streets: one per town), with every
    crash number for it in the tooltip. 2021-2025: NDOT crash records (fatal count from NDOT too).
    2010-2020: estimate + FARS fatal crashes. 2026+: forecast. A stretch with a fatal crash gets the purple cross."""
    S = {}

    def slot(y, key):
        return S.setdefault((y,) + key, {"pts": [], "sev": [], "est": 0, "est_pts": [], "fatal": [], "deaths": 0})

    for c in csv.DictReader(open(HERE / "ndot_crashes.csv", encoding="utf-8")):
        lat, lon = float(c["Latitude"]), float(c["Longitude"])
        if not inside(lat, lon, BOX):
            continue
        road = next((name for rx, name in STREETS if rx.search(c["Street"].upper())), "other")
        g = slot(int(c["Year"]), stretch_key(road, lat, lon))
        g["pts"].append((lat, lon))
        g["sev"].append(c["Severity"])
        g["deaths"] += int(float(c["Fatalities"] or 0))
    for r in estimated_i80_rows():  # estimate + forecast rows: [name, band, lat, lon, page, "", w, tip, ""]
        parts = r[0].split()
        y = int(parts[1])
        road = " ".join(parts[2:-2]) or "I-80"
        n = int(re.search(r"about (\d+) crash", r[7]).group(1))
        g = slot(y, stretch_key(road, r[2], r[3]))
        g["est"] += n
        g["est_pts"] += [(r[2], r[3])] * n  # weight the icon position by crashes
    for r in fars:
        if not inside(r["lat"], r["lon"], BOX) or not YEARS[0] <= r["yr"] <= 2020:
            continue  # 2021+: NDOT records already include the fatal crashes
        road = next((name for rx, name in FARS_ROADS if rx.search(r["Road"].upper())), "other")
        deaths = int(r["Fatalities"])
        txt = f"{MONTHS[int(r['Month']) - 1]} {r['yr']}, {deaths} {'death' if deaths == 1 else 'deaths'}"
        g = slot(r["yr"], stretch_key(road, r["lat"], r["lon"]))
        g["fatal"].append((r["lat"], r["lon"], txt, on_route(r)))
        g["deaths"] += deaths
    out = []
    for (y, road, k), g in S.items():
        if g["pts"]:  # 2021-2025 NDOT records
            n, pts = len(g["pts"]), g["pts"]
            fatal_any = any(v == "K" for v in g["sev"]) or g["deaths"] > 0
            typ = (CLUSTER_F_BANDS if fatal_any else CLUSTER_BANDS)[0][1]
            crashes = f"{n:,}"
        elif g["est"]:
            n, pts = g["est"], g["est_pts"]
            fatal_any = bool(g["fatal"])
            typ = (EST_F_BANDS if fatal_any else EST_BANDS)[0][1]
            crashes = f"about {n:,} ({'forecast' if y >= FORECAST_YEARS[0] else 'estimate'})"
        elif g["fatal"]:
            f = g["fatal"]
            pts = [(a_, b_) for a_, b_, *_ in f]
            typ = T_CRASH if any(o for *_, o in f) else T_OTHER
            crashes = f"{len(f)} fatal"
        else:
            continue
        lat = sum(a_ for a_, _ in pts) / len(pts)
        lon = sum(b_ for _, b_ in pts) / len(pts)
        lat, lon = snap_to_corridor(road, lat, lon)
        per_option = road == "I-80, Sparks to TRIC" and y in OPTION_YEARS and g["est"] and not g["pts"]
        for i, opt in (list(enumerate(SM.OPTIONS)) if per_option else [(None, None)]):
            c_txt = crashes
            if opt:  # crashes scale with traffic left after the train; widening cuts 20% from 2032, +10% while building
                base_v = SM.corridor_base()[y]
                f = (base_v - SM.cars_removed(opt, y)) / base_v
                if SM.widens(opt) and y >= WIDEN_DONE:
                    f *= 1 - SM.WIDEN_CUT
                if SM.widens(opt) and y in SM.WORKZONE_YEARS:
                    f *= SM.WORKZONE_CRASHES
                c_txt = f"about {round(g['est'] * f):,} (forecast)"
            if opt:  # owner: match the charts exactly
                mr = model_row(opt, y)
                c_txt = f"about {mr['CrashesI80']:,.0f} (forecast; NDOT recorded about 216 a year in 2021-25)"
            elif road == "I-80, Sparks to TRIC" and y >= FORECAST_YEARS[0] and not g["pts"]:
                # owner (audit): forecast years before the options start (2026) use the model too, so there is no jump
                c_txt = f"about {SM.ndot_nobuild(y):,.0f} (forecast; NDOT recorded about 216 a year in 2021-25)"
            # owner: short tooltip = stretch, traffic vs capacity, crashes, fatalities
            lines = [f"{road[0].upper() + road[1:]}, {y}" + (f" ({opt})" if opt else "")]
            t = corridor_traffic(road, lat, lon, y, opt)
            if opt:
                t = (f"Traffic: {int(round(mr['Vehicles'], -2)):,} vehicles a day, {mr['VC']:.0%} of capacity "
                     "(forecast, Vista Blvd-USA Parkway average)")
            if t:
                lines.append(t)
            lines.append(f"Crashes: {c_txt}")
            lines.append("Fatalities: " + ("not forecast by road" if y >= FORECAST_YEARS[0] else f"{g['deaths']}"))
            name = f"stretch {y} {road} {k}" + (f" o{i}" if opt else "")
            out.append([name, typ, round(lat, 6), round(lon, 6), ylabel(y), opt or ALL, 1.0, "\n".join(lines), ""])
    return out


# ---- map icons: custom shapes (icons/*.png, made by make_icons.py), drawn at a fixed screen size ----
SHAPES = {"TRIC/crash_purple.png": "crash_purple.png", "TRIC/crash_gray.png": "crash_gray.png",
          "TRIC/factory.png": "factory.png", "TRIC/house.png": "house.png", "TRIC/none.png": "none.png",
          "TRIC/cluster_s.png": "cluster_s.png", "TRIC/cluster_m.png": "cluster_m.png", "TRIC/cluster_l.png": "cluster_l.png",
          "TRIC/est_s.png": "est_s.png", "TRIC/est_m.png": "est_m.png", "TRIC/est_l.png": "est_l.png",
          "TRIC/cluster_s_f.png": "cluster_s_f.png", "TRIC/cluster_m_f.png": "cluster_m_f.png", "TRIC/cluster_l_f.png": "cluster_l_f.png",
          "TRIC/cluster.png": "cluster.png", "TRIC/cluster_f.png": "cluster_f.png", "TRIC/est.png": "est.png", "TRIC/est_f.png": "est_f.png",
          "TRIC/tl_tick.png": "tl_tick.png", "TRIC/tl_tick_fc.png": "tl_tick_fc.png", "TRIC/tl_knob.png": "tl_knob.png",
          "TRIC/radio_on.png": "radio_on.png", "TRIC/radio_off.png": "radio_off.png",
          "TRIC/tl_fc5.png": "tl_fc5.png", "TRIC/tl_knob5.png": "tl_knob5.png",
          **{f"TRIC/tl_{b}_{c}.png": f"tl_{b}_{c}.png" for b in ("tick", "fc", "knob") for c in ("p", "ws", "wd")}}


def as_dot(r):
    """Icon rows stay single points; the icon layer draws each one as a custom shape."""
    return [r]


def station_years(st):
    """{year: (AADT, kind, low, high)}, 2010-2050 (see scenario_model.station_years)."""
    return SM.station_years(st)


OPTION_YEARS = [y for y in FORECAST_YEARS if y >= 2027]  # years where the options differ on the map
_MODEL = None


def model_row(option, y):
    """The scenario_model row for one option and year (Vista Blvd-USA Parkway): same numbers as the charts."""
    global _MODEL
    if _MODEL is None:
        _MODEL = {(r["Option"], r["Year"]): r for r in SM.model()}
    return _MODEL[(option, y)]
ALL = "All"  # Scenario value for rows that are the same in every option


def in_widening(lon):
    return -119.70 <= lon <= -119.48


# daily capacity (two-way vehicles a day) by road type. I-80: this project's own estimate from NDOT figures
# (LIMIT2 / LIMIT3, midpoints). Others: FDOT Quality/Level of Service Handbook generalized daily volumes at LOS E
# (rural uninterrupted-flow highways; signalized arterial for Fernley's Main St), a standard planning shortcut.
CAP_4LANE_HWY, CAP_2LANE_HWY, CAP_ARTERIAL = 59600, 31500, 39800
US50_WIDENED = 2020  # NDOT widened US 50 Stagecoach - Silver Springs to a 4-lane divided highway (done 2020)


def road_capacity(route, year, lon, option=None):
    """(vehicles a day, description) for one road in one year. option None = the funded plan (widening)."""
    if route == "I-80":
        widen = option is None or SM.widens(option)
        if widen and year >= WIDEN_DONE and in_widening(lon):
            return round(sum(LIMIT3) / 2), "3 lanes each way (widened)"
        if widen and option and year in SM.WORKZONE_YEARS and in_widening(lon):
            return round(sum(LIMIT2) / 2 * SM.WORKZONE_CAPACITY), "2 lanes each way, under construction"
        return round(sum(LIMIT2) / 2), "2 lanes each way"
    if route == "USA Parkway":
        return CAP_4LANE_HWY, "4-lane divided highway"
    if route == "US 50":
        return ((CAP_4LANE_HWY, "4-lane divided highway, widened 2019â€“20") if year >= US50_WIDENED
                else (CAP_2LANE_HWY, "2-lane highway, before the 2019â€“20 widening"))
    if route == "SR 427":
        return CAP_ARTERIAL, "4-lane town street with traffic signals"
    return CAP_2LANE_HWY, "2-lane highway"


def traffic_rows():
    """One small dot every ~250 m along each TRIC route, per year 2010-2024, coloured by traffic growth."""
    stations = list(csv.DictReader(open(HERE / "aadt_stations.csv", encoding="utf-8")))
    pts = list(csv.DictReader(open(HERE / "road_points.csv", encoding="utf-8")))
    # 1. split each OSM way into runs that share one nearest count station (a line has one colour per year)
    runs, prev = [], None
    for p in pts:
        lat, lon = float(p["Latitude"]), float(p["Longitude"])
        if not inside(lat, lon, BOX):
            prev = None
            continue
        same = [st for st in stations if st["Route"] == p["Route"]]
        st = min(same, key=lambda st: (float(st["Latitude"]) - lat) ** 2 + ((float(st["Longitude"]) - lon) * 0.77) ** 2)
        key = (p["Way"], st["Station"])
        if prev is None or prev[0] != key:
            pts_run = [prev[1][-1]] if prev and prev[0][0] == p["Way"] else []  # share the boundary point: no gap
            runs.append((key, st, pts_run))
            prev = (key, pts_run)
        prev[1].append((lat, lon))
    # 2. one line per run per year; Name = line id, Label = order along the line (the Path field)
    out = []
    for r, (key, st, line) in enumerate(runs):
        if len(line) < 2:  # a one-point "line" would show as a stray dot
            continue
        vals = station_years(st)
        mlat, mlon = line[len(line) // 2]
        where_lbl = stretch_key(st["Route"], mlat, mlon)[0]  # same names as the crash icons
        if where_lbl.startswith("other roads near "):
            where_lbl = f"{st['Route']} near {where_lbl[len('other roads near '):]}"
        corridor = st["Route"] == "I-80" and in_widening(mlon)
        for y in YEARS:
            if y not in vals:
                continue
            v0, kind, lo, hi = vals[y]
            options = list(enumerate(SM.OPTIONS)) if (corridor and y in OPTION_YEARS) else [(None, None)]
            for i, opt in options:
                removed = int(round(SM.cars_removed(opt, y), -2)) if opt else 0
                v = v0 - removed
                cap, what = road_capacity(st["Route"], y, mlon, opt)
                if opt:  # owner: match the charts: corridor average from scenario_model
                    mr = model_row(opt, y)
                    v, cap = int(round(mr["Vehicles"], -2)), int(mr["Capacity"])
                share = v / cap
                band = next(label for cut, label, _ in TRAFFIC_BANDS if share < cut)
                # owner: short tooltip, same style as the crash icons (title line, then one fact per line)
                note = {"forecast": " (forecast)", "filled": " (estimate, no count that year)"}.get(kind, "")
                lines = [f"{where_lbl}, {y}" + (f" ({opt})" if opt else ""),
                         f"Traffic: {v:,} vehicles a day{note}" + (" (Vista Blvd-USA Parkway average)" if opt else ""),
                         f"Capacity used: {share:.0%} of about {cap:,} a day",
                         f"Road: {what}"]
                if removed:
                    lines.append(f"Commuter train: about {removed:,} fewer vehicles a day")
                tip = "\n".join(lines)
                name = f"road {r}" + (f" o{i}" if opt else "")
                for k, (lat, lon) in enumerate(line):
                    out.append([name, band, lat, lon, ylabel(y), opt or ALL, 0.2, tip, f"{k:06d}"])  # 0.2 = thin line
    return out


def draw_order():
    """Bottom to top. Tableau draws the first sorted item in front, so callers reverse this list."""
    return ([label for _, label, _ in TRAFFIC_BANDS] + [T_WIDE]
            + [label for _, label, _ in EST_BANDS + EST_F_BANDS + CLUSTER_BANDS + CLUSTER_F_BANDS]
            + [T_OTHER, T_CRASH, T_PLACE, T_PROJ])  # owner: towns and factories on top of everything


ROWS, LABELS = None, None  # filled in below, after write_map_data is defined
HEADER = ["Name", "Type", "Latitude", "Longitude", "Opened", "Crash Window",
          "Corridor Crashes Per Year", "Location Precision", "Label"]


def write_map_data(rows, hyper_src, hyper_dst):
    orig = HERE / "map_points_original.csv"
    if not orig.exists():
        shutil.copy(HERE / "map_points.csv", orig)
    with open(HERE / "map_points.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(HEADER)
        wr.writerows([["" if v is None else v for v in r] for r in rows])
    with HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU) as hp:
        with Connection(hp.endpoint, str(hyper_src)) as c:
            src_td = c.catalog.get_table_definition(TableName("Extract", "Extract"))
            td = TableDefinition(TableName("Extract", "Extract"), src_td.columns)
        names = [str(col.name.unescaped) for col in td.columns]
        assert names == HEADER, names
        with Connection(hp.endpoint, str(hyper_dst), CreateMode.CREATE_AND_REPLACE) as c:
            c.catalog.create_schema_if_not_exists("Extract")
            c.catalog.create_table(td)
            with Inserter(c, td) as ins:
                ins.add_rows(rows)
                ins.execute()


CAP_STATION, CAP_PLACE = "0310070", "I-80 at Lockwood, east of Sparks"
CAP_HYPER = "Data/TableauTemp/#TableauTemp_0cj7hl71h63js4187gqgp1prwftw.hyper"


def capacity_rows():
    """Owner: one bar every 10 years. 2010/2020 = NDOT counts, 2030 = our 2016-25 trend forecast,
    2050 = NDOT's forecast (70,000 a day), 2040 = midway between the two forecasts."""
    st = next(r for r in csv.DictReader(open(HERE / "aadt_stations.csv", encoding="utf-8")) if r["Station"] == CAP_STATION)
    vals = station_years(st)
    out = []
    for y in (2010, 2020, 2030, 2040, 2050):  # owner (audit): the same forecast as the model and the map
        v = vals[y][0]
        out.append([y, T_ACTUAL if y <= 2025 else T_FORECAST, int(v), None, LIMIT2[0], LIMIT2[1], round(v / SM.CAP_2LANE * 100)])
    return out


def write_cap_data(rows, hyper):
    with open(HERE / "capacity.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["Year", "Kind", "Daily Vehicles", "Region Population", "Capacity Low", "Capacity High", "Pct of Capacity"])
        wr.writerows([["" if x is None else x for x in r] for r in rows])
    tmp = hyper.with_name("cap_new.hyper")
    with HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU) as hp:
        with Connection(hp.endpoint, str(hyper)) as c:
            src_td = c.catalog.get_table_definition(TableName("Extract", "Extract"))
            td = TableDefinition(TableName("Extract", "Extract"), src_td.columns)
        types = [str(col.type).upper() for col in td.columns]
        cast = [(lambda x: None if x is None else float(x)) if ("DOUBLE" in t or "NUMERIC" in t) else
                (lambda x: None if x is None else int(x)) if ("INT" in t) else
                (lambda x: x) for t in types]
        with Connection(hp.endpoint, str(tmp), CreateMode.CREATE_AND_REPLACE) as c:
            c.catalog.create_schema_if_not_exists("Extract")
            c.catalog.create_table(td)
            with Inserter(c, td) as ins:
                ins.add_rows([[f(x) for f, x in zip(cast, r)] for r in rows])
                ins.execute()
    shutil.move(tmp, hyper)


ROWS, LABELS = map_rows()
(L1, N1, O1), (L2, N2, O2), (L3, N3, O3) = LABELS
PCT = round((N3 / N1 - 1) * 100)


# =====================================================================
# 2. Datasource edits: CSV location, captions, number formats, fixed colours
# =====================================================================
def palette(field, mapping, shapes=None):
    maps = "".join(f"<map to='{col}'><bucket>&quot;{q(v)}&quot;</bucket></map>" for v, col in mapping)
    shp = ""
    if shapes:
        smaps = "".join(f"<map to='{sh}'><bucket>&quot;{q(v)}&quot;</bucket></map>" for v, sh in shapes)
        shp = f"<encoding attr='shape' field='{field}' type='shape'>{smaps}</encoding>"
    return (f"<style><style-rule element='mark'><encoding attr='color' field='{field}' type='palette'>"
            f"{maps}</encoding>{shp}</style-rule></style>")


# one latitude per map layer: roads (Line layer) and icons (Shape layer); the other layer's rows are null
LAT_CALCS = (
    "<column caption='Road latitude' datatype='real' name='[Calc_RoadLat]' role='measure' "
    "semantic-role='[Geographical].[Latitude]' type='quantitative'>"
    "<calculation class='tableau' formula='IF MID([Name], 4, 5) = &quot;road &quot; THEN [Latitude] END' /></column>"
    "<column caption='Icon latitude' datatype='real' name='[Calc_IconLat]' role='measure' "
    "semantic-role='[Geographical].[Latitude]' type='quantitative'>"
    "<calculation class='tableau' formula='IF MID([Name], 4, 5) &lt;&gt; &quot;road &quot; THEN [Latitude] END' /></column>")


def edit_datasource(s, ds_name, new_cols, instance, pal):
    start = s.find(f"name='{ds_name}' version=")
    start = s.rfind("<datasource ", 0, start)
    end = s.find("</datasource>", start)
    block = s[start:end]
    block = block.replace("directory='C:/Users/christopher/Downloads'", f"directory='{HERE.as_posix()}'")
    block = block.replace("<aliases enabled='yes' />", "<aliases enabled='yes' />" + new_cols, 1)
    block = block.replace("<extract ", instance + "<extract ", 1)  # schema: column-instance before extract
    i = block.find("<layout dim-ordering")
    j = block.find("/>", i) + 2
    block = block[:j] + pal + block[j:]
    return s[:start] + block + s[end:]


def draw_order_sort():
    """Map draw order (Tableau draws later items on top): roads at the bottom, then estimated and all-crash tags,
    then fatal crashes over the other crash icons, then towns and TRIC factories on top (owner request)."""
    order = draw_order()[::-1]  # Tableau puts the FIRST legend item in front
    buckets = "".join(f"<bucket>&quot;{xml_escape(v)}&quot;</bucket>" for v in order)
    return (f"<sort class='manual' column='{M}.[none:Type:nk]' direction='ASC'>"
            f"<dictionary>{buckets}</dictionary></sort>")  # schema: <manual-sort> is rejected


def xml_escape(v):
    return v.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("'", "&apos;")


def edit_datasources(s, labels=None):
    s = edit_datasource(
        s, MAP_DS,
        "<column caption='Tooltip text' datatype='string' name='[Location Precision]' role='dimension' type='nominal' />"
        + PANEL_COL + LAT_CALCS + YEAR_CALCS + OPTION_CALCS + SENS_CALC_COL + LABEL_COLS + COLOUR_CALC,
        "<column-instance column='[Type]' derivation='None' name='[none:Type:nk]' pivot='key' type='nominal' />"
        "<column-instance column='[Calc_YearStatus]' derivation='None' name='[none:Calc_YearStatus:nk]' pivot='key' type='nominal' />"
        "<column-instance column='[Label]' derivation='None' name='[none:Label:nk]' pivot='key' type='nominal' />"
        "<column-instance column='[Calc_OptionPicked]' derivation='None' name='[none:Calc_OptionPicked:nk]' pivot='key' type='nominal' />" + COLOUR_INST,
        palette("[none:Type:nk]", [(T_CRASH, CRASH_PURPLE), (T_OTHER, OTHER_GRAY)]
                + [(T_PROJ, LOC_BLACK), (T_PLACE, LOC_BLACK)] + [(label, col) for _, label, col in TRAFFIC_BANDS] + [(T_WIDE, WIDE_BLUE)]
                + [(label, CLUSTER_PURPLE) for _, label, _ in CLUSTER_BANDS]
                + [(label, CLUSTER_PURPLE) for _, label, _ in EST_BANDS + CLUSTER_F_BANDS + EST_F_BANDS],
                shapes=[(T_CRASH, "TRIC/crash_purple.png"), (T_OTHER, "TRIC/crash_gray.png"),
                        (T_PROJ, "TRIC/factory.png"), (T_PLACE, "TRIC/house.png")]
                + [(label, "TRIC/none.png") for _, label, _ in TRAFFIC_BANDS] + [(T_WIDE, "TRIC/none.png")]
                + [(label, shape) for _, label, shape in CLUSTER_BANDS]
                + [(label, shape) for _, label, shape in EST_BANDS + CLUSTER_F_BANDS + EST_F_BANDS]))
    yr = "".join(f"<map to='{c}'><bucket>&quot;{v}&quot;</bucket></map>" for v, c in YEAR_COLOURS)
    cc = "".join(f"<map to='{c}'><bucket>&quot;{v}&quot;</bucket></map>" for v, c in COST_COLOURS)
    sc = "".join(f"<map to='{c}'><bucket>&quot;{v}&quot;</bucket></map>" for v, c in SENS_COLOURS)
    rb = ("<map to='TRIC/radio_on.png'><bucket>&quot;Picked&quot;</bucket></map>"
          "<map to='TRIC/radio_off.png'><bucket>&quot;Not picked&quot;</bucket></map>")
    anchor = "<encoding attr='color' field='[none:Type:nk]' type='palette'>"
    s = s.replace(anchor, f"<encoding attr='color' field='[none:Calc_CostColour:nk]' type='palette'>{cc}</encoding>"
                          f"<encoding attr='color' field='[none:Label:nk]' type='palette'>{sc}</encoding>"
                          f"<encoding attr='shape' field='[none:Calc_OptionPicked:nk]' type='shape'>{rb}</encoding>" + anchor, 1)
    assert s.count(anchor) == 1
    ys = "".join(f"<map to='{sh}'><bucket>&quot;{v}&quot;</bucket></map>" for v, sh in YEAR_SHAPES)
    s = s.replace(anchor, f"<encoding attr='color' field='[none:Calc_YearStatus:nk]' type='palette'>{yr}</encoding>"
                  f"<encoding attr='shape' field='[none:Calc_YearStatus:nk]' type='shape'>{ys}</encoding>" + anchor)
    s = edit_datasource(
        s, CAP_DS,
        "<column datatype='integer' default-format='n#,##0' name='[Daily Vehicles]' role='measure' type='quantitative' />"
        "<column datatype='integer' default-format='n#,##0' name='[Region Population]' role='measure' type='quantitative' />",
        "<column-instance column='[Kind]' derivation='None' name='[none:Kind:nk]' pivot='key' type='nominal' />",
        palette("[none:Kind:nk]", [(T_ACTUAL, BLUE), (T_FORECAST, "#B8BEC6")]))
    return s


# =====================================================================
# 3. Worksheets
# =====================================================================
def title(head, sub):
    return (f"<layout-options><title><formatted-text>{run(head, 12, T1, True, font=SEMI)}{NL}"
            f"{run(sub, 9, T3)}</formatted-text></title></layout-options>")


def base_style(extra=""):
    return ("<style>"
            f"<style-rule element='worksheet'><format attr='font-family' value='{BOOK}' />"
            f"<format attr='color' value='{T2}' />"
            "<format attr='display-field-labels' scope='rows' value='false' />"
            "<format attr='display-field-labels' scope='cols' value='false' /></style-rule>"
            "<style-rule element='gridline'><format attr='line-visibility' value='off' /></style-rule>"
            f"<style-rule element='table'><format attr='background-color' value='{CARD}' />"
            "<format attr='show-null-value-warning' value='false' /></style-rule>"
            f"{extra}</style>")


def tooltip(*parts):
    return f"<customized-tooltip><formatted-text>{''.join(parts)}</formatted-text></customized-tooltip>"


def field(ds, inst):
    return f"&lt;{ds}.[{inst}]&gt;"


# ---- year picker: a parameter + a clickable year bar replace the Pages control (owner: styled bar, years under ticks)
START_YEAR = "2025"
PARAM_COL = ("<column caption='Year shown' datatype='string' name='[Parameter 1]' param-domain-type='list' role='measure' "
             f"type='nominal' value='&quot;{START_YEAR}&quot;'><calculation class='tableau' formula='&quot;{START_YEAR}&quot;' />"
             "<members>" + "".join(f"<member value='&quot;{y}&quot;' />" for y in YEARS) + "</members></column>")
START_OPTION = "Widening + full train"
PARAM2_COL = ("<column caption='Option shown' datatype='string' name='[Parameter 2]' param-domain-type='list' role='measure' "
              f"type='nominal' value='&quot;{START_OPTION}&quot;'><calculation class='tableau' formula='&quot;{START_OPTION}&quot;' />"
              "<members>" + "".join(f"<member value='&quot;{o}&quot;' />" for o in SM.OPTIONS) + "</members></column>")
# owner: the bottom chart has its own dropdown, separate from the map (clicking an option's bar above still sets both)
PARAM3_COL = ("<column caption='Option to test' datatype='string' name='[Parameter 3]' param-domain-type='list' role='measure' "
              f"type='nominal' value='&quot;{START_OPTION}&quot;'><calculation class='tableau' formula='&quot;{START_OPTION}&quot;' />"
              "<members>" + "".join(f"<member value='&quot;{o}&quot;' />" for o in SM.OPTIONS[1:]) + "</members></column>")
PARAM_COL = PARAM_COL + PARAM2_COL + PARAM3_COL  # every sheet that lists the Parameters datasource gets all three
SENS_CALC_COL = ("<column caption='Option tested' datatype='boolean' name='[Calc_ShowTested]' role='dimension' type='nominal'>"
                 "<calculation class='tableau' formula='[Crash Window] = [Parameters].[Parameter 3]' /></column>")
SENS_CALC = (SENS_CALC_COL + "<column-instance column='[Calc_ShowTested]' derivation='None' name='[none:Calc_ShowTested:nk]' pivot='key' type='nominal' />")
PARAM_DS = f"<datasource hasconnection='false' inline='true' name='Parameters' version='18.1'><aliases enabled='yes' />{PARAM_COL}</datasource>"
OPTION_CALCS = (
    "<column caption='Shown option' datatype='boolean' name='[Calc_ShowOption]' role='dimension' type='nominal'>"
    "<calculation class='tableau' formula='[Crash Window] = &quot;All&quot; OR [Crash Window] = [Parameters].[Parameter 2]' /></column>"
    "<column caption='Map row' datatype='boolean' name='[Calc_IsMap]' role='dimension' type='nominal'>"
    "<calculation class='tableau' formula='[Type] &lt;&gt; &quot;Cost&quot;' /></column>"
    "<column caption='Option picked' datatype='string' name='[Calc_OptionPicked]' role='dimension' type='nominal'>"
    "<calculation class='tableau' formula='IF [Crash Window] = [Parameters].[Parameter 2] THEN &quot;Picked&quot; ELSE &quot;Not picked&quot; END' /></column>")
PANEL_COL = "<column caption='Option' datatype='string' name='[Crash Window]' role='dimension' type='nominal' />"


def bool_filter(inst):
    return (f"<filter class='categorical' column='{M}.[{inst}]'><groupfilter function='member' level='[{inst}]' member='true' "
            "user:ui-domain='database' user:ui-enumeration='inclusive' user:ui-marker='enumerate' /></filter>")


def member_filter(inst, values):
    members = "".join(f"<groupfilter function='member' level='[{inst}]' member='&quot;{v}&quot;' />" for v in values)
    return (f"<filter class='categorical' column='{M}.[{inst}]'><groupfilter function='union' user:ui-domain='database' "
            f"user:ui-enumeration='inclusive' user:ui-marker='enumerate'>{members}</groupfilter></filter>")


def option_sort():
    b = "".join(f"<bucket>&quot;{o}&quot;</bucket>" for o in SM.OPTIONS)
    return f"<sort class='manual' column='{M}.[none:Crash Window:nk]' direction='ASC'><dictionary>{b}</dictionary></sort>"
# owner: year-line tooltips say what opened and how many people it adds to the daily commute (sources in BUILD_GUIDE)
PROJECT_NOTES = {  # kept short so the tooltip stays small
    "2016": "Tesla Gigafactory opens: about 11,000 workers by 2023. Switch data center campus opens: few workers.",
    "2017": "USA Parkway extended to US 50: traffic on it nearly doubled. Google buys land: no workers yet.",
    "2023": "Tesla announces $3.6B expansion: about 3,000 more workers.",
    "2027": "I-80 widening starts (NDOT, about 2027â€“31): a third lane each way from Vista Blvd to USA Parkway.",
    "2032": "I-80 widening done: room for about 50% more traffic; NDOT expects about 20% fewer crashes.",
}
# which symbol each marked year gets on the year line (suffix on Calc_YearStatus)
YEAR_SYMBOL = {"2027": " widen start", "2032": " widen done"}


def project_years():
    return dict(sorted(PROJECT_NOTES.items()))


PROJ_YEARS = project_years()
SYMBOL_CASE = ("CASE LEFT([Opened], 4) " + " ".join(
    f"WHEN &quot;{y}&quot; THEN &quot;{YEAR_SYMBOL.get(y, ' project')}&quot;" for y in PROJ_YEARS) + " ELSE &quot;&quot; END")
PROJ_IN = ", ".join(f"&quot;{y}&quot;" for y in PROJ_YEARS)
PROJ_CASE = ("CASE LEFT([Opened], 4) " + " ".join(f"WHEN &quot;{y}&quot; THEN &quot;{q(t)}&quot;" for y, t in PROJ_YEARS.items())
             + " ELSE &quot;&quot; END")
YEAR_CALCS = (
    "<column caption='Year number' datatype='string' name='[Calc_YearNum]' role='dimension' type='nominal'>"
    "<calculation class='tableau' formula='LEFT([Opened], 4)' /></column>"
    "<column caption='Shown year' datatype='boolean' name='[Calc_ShowYear]' role='dimension' type='nominal'>"
    "<calculation class='tableau' formula='LEFT([Opened], 4) = [Parameters].[Parameter 1]' /></column>"
    "<column caption='Year bar status' datatype='string' name='[Calc_YearStatus]' role='dimension' type='nominal'>"
    "<calculation class='tableau' formula='IF LEFT([Opened], 4) = [Parameters].[Parameter 1] THEN "
    "(IF LEFT([Opened], 4) &gt;= &quot;2035&quot; THEN &quot;Shown 5yr&quot; ELSE &quot;Shown&quot; END) "
    "ELSEIF LEFT([Opened], 4) &gt;= &quot;2035&quot; THEN &quot;Forecast 5yr&quot; "  # owner: dashed line = every 5 years
    "ELSEIF LEFT([Opened], 4) &gt;= &quot;2026&quot; THEN &quot;Forecast&quot; ELSE &quot;Recorded&quot; END "
    f"+ {SYMBOL_CASE}' /></column>"
    "<column caption='TRIC projects that year' datatype='string' name='[Calc_YearProject]' role='dimension' type='nominal'>"
    f"<calculation class='tableau' formula='{PROJ_CASE}' /></column>"
    "<column caption='Bar' datatype='integer' name='[Calc_Bar]' role='measure' type='quantitative'>"
    "<calculation class='tableau' formula='MIN(1)' /></column>")
BASES = [("Shown", "#1B3A5C", "tl_knob"), ("Recorded", "#B9C6D4", "tl_tick"), ("Forecast", "#DCE3EA", "tl_fc")]
SUFFIXES = [("", None), (" project", "p"), (" widen start", "ws"), (" widen done", "wd")]
YEAR_COLOURS = [(b + sfx, col) for b, col, _ in BASES for sfx, _ in SUFFIXES]
YEAR_SHAPES = [(b + sfx, f"TRIC/{f}_{code}.png" if code else ("TRIC/tl_tick_fc.png" if f == "tl_fc" else f"TRIC/{f}.png"))
               for b, _, f in BASES for sfx, code in SUFFIXES]
# 2035-2050 (5-year steps, no symbols): dashed line
YEAR_COLOURS += [("Shown 5yr", "#1B3A5C"), ("Forecast 5yr", "#DCE3EA")]
YEAR_SHAPES += [("Shown 5yr", "TRIC/tl_knob5.png"), ("Forecast 5yr", "TRIC/tl_fc5.png")]
OPENED_COL = "<column caption='Year' datatype='string' name='[Opened]' role='dimension' type='nominal' />"

YEAR_WS = f"""<worksheet name='Year bar'>
<table><view>
<datasources><datasource caption='map_points' name='{MAP_DS}' /><datasource name='Parameters' /></datasources>
<datasource-dependencies datasource='Parameters'>{PARAM_COL}</datasource-dependencies>
<datasource-dependencies datasource='{MAP_DS}'>
{OPENED_COL}{YEAR_CALCS}
<column-instance column='[Calc_Bar]' derivation='User' name='[usr:Calc_Bar:qk]' pivot='key' type='quantitative' />
<column-instance column='[Calc_YearNum]' derivation='None' name='[none:Calc_YearNum:nk]' pivot='key' type='nominal' />
<column-instance column='[Calc_YearStatus]' derivation='None' name='[none:Calc_YearStatus:nk]' pivot='key' type='nominal' />
<column-instance column='[Calc_YearProject]' derivation='Attribute' name='[attr:Calc_YearProject:nk]' pivot='key' type='nominal' />
{PANEL_COL}<column datatype='string' name='[Type]' role='dimension' type='nominal' />{OPTION_CALCS}<column-instance column='[Calc_IsMap]' derivation='None' name='[none:Calc_IsMap:nk]' pivot='key' type='nominal' />
</datasource-dependencies>
{bool_filter('none:Calc_IsMap:nk')}
<slices><column>{M}.[none:Calc_IsMap:nk]</column></slices>
<aggregation value='true' />
</view>
{base_style("<style-rule element='axis'>"
            f"<format attr='display' class='0' field='{M}.[usr:Calc_Bar:qk]' scope='rows' value='false' /></style-rule>")}
<panes><pane selection-relaxation-option='selection-relaxation-allow'>
<view><breakdown value='auto' /></view>
<mark class='Shape' />
<mark-sizing mark-sizing-setting='marks-scaling-off' />
<encodings><shape column='{M}.[none:Calc_YearStatus:nk]' /><tooltip column='{M}.[attr:Calc_YearProject:nk]' /></encodings>
{tooltip(run('<' + M + '.[none:Calc_YearNum:nk]>', 9, T1, True), NL, run('<' + M + '.[attr:Calc_YearProject:nk]>', 9, T2))}
<style><style-rule element='mark'><format attr='mark-labels-show' value='false' /><format attr='size' value='5.2' /></style-rule></style>
</pane></panes>
<rows>{M}.[usr:Calc_Bar:qk]</rows>
<cols>{M}.[none:Calc_YearNum:nk]</cols>
</table>
<simple-id uuid='{sid()}' />
</worksheet>"""

_V = "SUM([Corridor Crashes Per Year])"
_COMMA = lambda n: (f"IF {n} &gt;= 1000 THEN STR(INT({n} / 1000)) + &quot;,&quot; + RIGHT(&quot;00&quot; + STR(INT({n}) % 1000), 3) "
                    f"ELSE STR(INT({n})) END")
LABEL_CALCS = {  # owner: bar labels with their units (traffic %, +$/-$ millions, accidents)
    "Calc_LabelPct": f"STR(INT({_V})) + &quot;%&quot;",
    "Calc_LabelMoney": f"IF {_V} &gt;= 0 THEN &quot;+$&quot; + ({_COMMA(_V)}) + &quot;M&quot; "
                       f"ELSE &quot;-$&quot; + ({_COMMA('-' + _V)}) + &quot;M&quot; END",
    "Calc_LabelAccidents": f"IF {_V} &gt;= 0 THEN ({_COMMA(_V)}) ELSE ({_COMMA('-' + _V)}) + &quot; more&quot; END",
    "Calc_LabelRatio": f"&quot;$&quot; + STR(ROUND({_V}, 2))",
    "Calc_LabelCost": f"&quot;$&quot; + ({_COMMA(_V)}) + &quot;M&quot;",
}
LABEL_COLS = "".join(f"<column datatype='string' name='[{n}]' role='measure' type='nominal'>"
                     f"<calculation class='tableau' formula='{f}' /></column>" for n, f in LABEL_CALCS.items())
LABEL_INST = "".join(f"<column-instance column='[{n}]' derivation='User' name='[usr:{n}:nk]' pivot='key' type='nominal' />"
                     for n in LABEL_CALCS)

COLOUR_CALC = ("<column caption='Bar colour' datatype='string' name='[Calc_CostColour]' role='dimension' type='nominal'>"
               "<calculation class='tableau' formula='[Label] + IF [Crash Window] = [Parameters].[Parameter 2] "
               "THEN &quot; (on map)&quot; ELSE &quot;&quot; END' /></column>")  # owner: darker bars = option shown on the map
COLOUR_INST = "<column-instance column='[Calc_CostColour]' derivation='None' name='[none:Calc_CostColour:nk]' pivot='key' type='nominal' />"
HORIZON_INST = "<column-instance column='[Opened]' derivation='None' name='[none:Opened:nk]' pivot='key' type='nominal' />"

COST_DEPS = f"""<datasource-dependencies datasource='{MAP_DS}'>
{PANEL_COL}{LABEL_COLS}{COLOUR_CALC}{OPENED_COL}
<column datatype='real' name='[Corridor Crashes Per Year]' role='measure' type='quantitative' />
<column datatype='string' name='[Label]' role='dimension' type='nominal' />
<column caption='Tooltip text' datatype='string' name='[Location Precision]' role='dimension' type='nominal' />
<column datatype='string' name='[Type]' role='dimension' type='nominal' />
<column-instance column='[Crash Window]' derivation='None' name='[none:Crash Window:nk]' pivot='key' type='nominal' />
<column-instance column='[Corridor Crashes Per Year]' derivation='Sum' name='[sum:Corridor Crashes Per Year:qk]' pivot='key' type='quantitative' />
<column-instance column='[Label]' derivation='None' name='[none:Label:nk]' pivot='key' type='nominal' />
<column-instance column='[Location Precision]' derivation='Attribute' name='[attr:Location Precision:nk]' pivot='key' type='nominal' />
<column-instance column='[Type]' derivation='None' name='[none:Type:nk]' pivot='key' type='nominal' />{LABEL_INST}{COLOUR_INST}{HORIZON_INST}"""
VAL = f"{M}.[sum:Corridor Crashes Per Year:qk]"


ROWHEAD_W = 158  # owner: option names in full (no "Widening + sta...")


_R = SM.results("mid")
_RL, _RH = SM.results("low"), SM.results("high")
_SENS = SM.sensitivity()  # computed once (cost_rows and the tornado's order use it)


def refline(value, label):
    """Constant reference line on the bar axis (owner: show where the road is full / where B/C = 1)."""
    return (f"<reference-line axis-column='{VAL}' enable-instant-analytics='true' formula='constant' id='refline{value}' "
            f"label='{q(label)}' label-type='{'custom' if label else 'none'}' scope='per-table' value='{value}' value-column='{VAL}' z-order='1' />")


def fixed_axis(lo_, hi_):
    """Owner: labels were drawn inside the longest bar; a fixed axis leaves room for them outside."""
    return (f"<encoding attr='space' class='0' field='{VAL}' field-type='quantitative' max='{hi_:.2f}' "
            f"min='{lo_:.2f}' range-type='fixed' scope='cols' type='space' />")


def cost_ws(name, head, sub, labels, labcalc, ref=None, axis=None):
    """Owner: horizontal bars, one row per option. labcalc = the text calc for the bar labels.
    Bar colour: blue = better, orange = worse; darker = the option shown on the map."""
    lab_field = f"{M}.[usr:{labcalc}:nk]"
    lab = run("<" + lab_field + ">", 9, T1, True)
    rules = ("<style-rule element='axis'>" + (fixed_axis(*axis) if axis else "")
             + "<format attr='display' class='0' field='" + VAL + "' scope='cols' value='false' /></style-rule>"
             f"<style-rule element='header'><format attr='width' field='{M}.[none:Crash Window:nk]' value='{ROWHEAD_W}' /></style-rule>")
    return f"""<worksheet name='{name}'>
{title(head, sub)}
<table><view>
<datasources><datasource caption='map_points' name='{MAP_DS}' /><datasource name='Parameters' /></datasources>
<datasource-dependencies datasource='Parameters'>{PARAM_COL}</datasource-dependencies>
{COST_DEPS}
</datasource-dependencies>
{member_filter('none:Type:nk', ['Cost'])}
{member_filter('none:Label:nk', labels)}
{option_sort()}
<slices><column>{M}.[none:Type:nk]</column><column>{M}.[none:Label:nk]</column></slices>
<aggregation value='true' />
</view>
{base_style(rules)}
<panes><pane selection-relaxation-option='selection-relaxation-allow'>
<view><breakdown value='auto' /></view>
<mark class='Bar' />
<encodings>
<color column='{M}.[none:Calc_CostColour:nk]' />
<text column='{lab_field}' />
<tooltip column='{M}.[attr:Location Precision:nk]' />
</encodings>
{refline(*ref) if ref else ""}
{tooltip(run('<' + M + '.[attr:Location Precision:nk]>', 9, T1))}
<customized-label><formatted-text>{lab}</formatted-text></customized-label>
<style><style-rule element='mark'><format attr='mark-labels-show' value='true' /><format attr='size' value='0.75' /></style-rule></style>
</pane></panes>
<rows>{M}.[none:Crash Window:nk]</rows>
<cols>{VAL}</cols>
</table>
<simple-id uuid='{sid()}' />
</worksheet>"""


SENS_LABELS = ["Raises net value", "Lowers net value"]


def sens_ws():
    """Owner: tornado chart for the option shown on the map: each assumption at its low and high value, one at a time."""
    order = [sens_row(label) for label, _ in
             sorted(((lb, sum(abs(g - b) for b, g in by.values())) for lb, by in _SENS), key=lambda x: -x[1])]
    buckets = "".join(f"<bucket>&quot;{q(lb)}&quot;</bucket>" for lb in order)
    lab_field = f"{M}.[usr:Calc_LabelMoney:nk]"  # owner: bar label = the $ change only (no bracketed %; that is in the tooltip)
    id_field = f"{M}.[none:Name:nk]"  # one mark per value tried, so two values that move the same way aren't summed
    spread = max(abs(v - _R[o]["npv"]) for _, by in _SENS for o, pair in by.items() for v in pair)
    rules = ("<style-rule element='axis'>" + fixed_axis(-spread * 1.4, spread * 1.4)
             + "<format attr='display' class='0' field='" + VAL + "' scope='cols' value='false' /></style-rule>"
             f"<style-rule element='header'><format attr='width' field='{M}.[none:Opened:nk]' value='250' /></style-rule>"  # owner: shorter technical row names
             f"<style-rule element='header'><format attr='font-size' field='{M}.[none:Opened:nk]' value='10' /></style-rule>")
    return f"""<worksheet name='What moves the answer'>
<layout-options><title><formatted-text>{run(
    "Net present value (NPV) is benefits minus costs, with future dollars discounted to today. Each bar is the change in "
    "NPV when one input moves to its low or high value and every other input stays at the base case. Blue = NPV rises, orange = NPV falls. Hover a bar for the input value and the benefit-cost ratio.", 9, T3)}</formatted-text></title></layout-options>
<table><view>
<datasources><datasource caption='map_points' name='{MAP_DS}' /><datasource name='Parameters' /></datasources>
<datasource-dependencies datasource='Parameters'>{PARAM_COL}</datasource-dependencies>
{COST_DEPS}
{SENS_CALC}
<column datatype='string' name='[Name]' role='dimension' type='nominal' />
<column-instance column='[Name]' derivation='None' name='[none:Name:nk]' pivot='key' type='nominal' />
</datasource-dependencies>
{member_filter('none:Type:nk', ['Cost'])}
{member_filter('none:Label:nk', SENS_LABELS)}
{bool_filter('none:Calc_ShowTested:nk')}
<sort class='manual' column='{M}.[none:Opened:nk]' direction='ASC'><dictionary>{buckets}</dictionary></sort>
<slices><column>{M}.[none:Type:nk]</column><column>{M}.[none:Label:nk]</column><column>{M}.[none:Calc_ShowTested:nk]</column></slices>
<aggregation value='true' />
</view>
{base_style(rules)}
<panes><pane selection-relaxation-option='selection-relaxation-allow'>
<view><breakdown value='off' /></view>
<mark class='Bar' />
<encodings>
<color column='{M}.[none:Label:nk]' />
<text column='{lab_field}' />
<lod column='{id_field}' />
<tooltip column='{M}.[attr:Location Precision:nk]' />
</encodings>
{refline(0, "").replace("label-type='custom'", "label-type='none'")}
{tooltip(run('<' + M + '.[attr:Location Precision:nk]>', 9, T1))}
<customized-label><formatted-text>{run("<" + lab_field + ">", 9, T1, True)}</formatted-text></customized-label>
<style><style-rule element='mark'><format attr='mark-labels-show' value='true' /><format attr='mark-labels-cull' value='true' /><format attr='size' value='0.55' /></style-rule></style>
</pane></panes>
<rows>{M}.[none:Opened:nk]</rows>
<cols>{VAL}</cols>
</table>
<simple-id uuid='{sid()}' />
</worksheet>"""


def _traffic_title():
    """Owner: the year in the title; worked out from the model so it stays true."""
    under = [o for o in SM.OPTIONS if round(_R[o]["vc2050"] * 100) < 100]
    if not under:
        return "In 2050, every option leaves I-80 at or over capacity at rush hour"
    if all(SM.widens(o) for o in under) and len(under) == sum(SM.widens(o) for o in SM.OPTIONS):
        return "In 2050, only options with widening keep I-80 under capacity at rush hour"
    best = min(SM.OPTIONS[1:], key=lambda o: _R[o]["vc2050"])
    if set(under) == set(SM.OPTIONS[1:]):
        return f"2050 rush hour: {best.lower()} leaves I-80 least full"
    return f"2050 rush hour: {best.lower()} leaves I-80 least full"


def _crash_title():
    best = max(SM.OPTIONS[1:], key=lambda o: _R[o]["fewer"])
    worse = [o for o in SM.OPTIONS[1:] if _R[o]["fewer"] < 0]
    t = f"{best} prevents the most accidents"
    return t + ("; widening's new traffic adds accidents" if worse and all(SM.widens(o) for o in worse) else "")


def _npv_title():
    best = max(SM.OPTIONS[1:], key=lambda o: _R[o]["npv"])
    if all(_R[o]["npv"] < 0 for o in SM.OPTIONS[1:]):
        return f"At 7%, no option pays back its cost; {best.lower()} comes closest"
    return f"{best} returns the most"


def _cost_title():
    top = max(SM.OPTIONS[1:], key=lambda o: _R[o]["s"]["Cost"])
    low = min(SM.OPTIONS[1:], key=lambda o: _R[o]["s"]["Cost"])
    return f"{low} costs least; {top.lower()} costs most"


def _bcr_title():
    best = max(SM.OPTIONS[1:], key=lambda o: _R[o]["bcr"])
    return f"{best} returns ${_R[best]['bcr']:.2f} for every $1 spent"


_YRS = f"{SM.YEARS[0]}-{SM.END_YEAR}"
_npv = [_R[o]["npv"] for o in SM.OPTIONS[1:]]
_bcr = [_R[o]["bcr"] for o in SM.OPTIONS[1:]]
_cost = [_R[o]["s"]["Cost"] for o in SM.OPTIONS[1:]]
_acc = [_R[o]["fewer"] for o in SM.OPTIONS[1:]]
COST_SHEETS = [  # (sheet, takeaway title, how to read it, labels, label calc, width share, reference line, fixed axis)
    ("Traffic by option", _traffic_title(),
     "% of what I-80 can carry in its busiest hour" + ("; orange = over 100%" if max(_R[o]["vc2050"] for o in SM.OPTIONS) >= 0.995 else ""),
     ["Under capacity", "Over capacity"], "Calc_LabelPct", 0.25,
     None, (0, 135)),
    ("Crashes avoided", _crash_title(), f"Accidents prevented vs doing nothing, {_YRS}", ["Crashes avoided", "More accidents"],
     "Calc_LabelAccidents", 0.25, None, (min(min(_acc), 0) * 2.2, max(max(_acc), 0) * 1.6)),
    ("Cost", _cost_title(), f"Build, run and extra road upkeep, {_YRS}, today's $ at 7%", ["Cost"], "Calc_LabelCost", 0.25,
     None, (0, max(_cost) * 2.1)),
    ("Benefit-cost ratio", _bcr_title(), "What each option returns for every $1 it costs; $1.00 or more pays back",
     ["Worth it", "Costs more than it returns"], "Calc_LabelRatio", 0.25, None, (min(min(_bcr), 0) * 1.6, max(max(_bcr), 1) * 1.45)),
]
BLUE_GOOD, ORANGE_BAD = "#2E6DB4", "#E8833A"  # design manual 2.1: blue = better, orange = worse
NAVY_PICK, ORANGE_PICK = "#1B3A5C", "#B5400B"  # darker = the option shown on the map
COST_COLOURS = [(lab + sfx, (pick if sfx else base)) for lab, base, pick in
                [("Under capacity", BLUE_GOOD, NAVY_PICK), ("Over capacity", ORANGE_BAD, ORANGE_PICK),
                 ("Net gain", BLUE_GOOD, NAVY_PICK), ("Net loss", ORANGE_BAD, ORANGE_PICK),
                 ("Worth it", BLUE_GOOD, NAVY_PICK), ("Costs more than it returns", ORANGE_BAD, ORANGE_PICK),
                 ("Cost", "#8A96A3", NAVY_PICK),
                 ("Crashes avoided", BLUE_GOOD, NAVY_PICK), ("More accidents", ORANGE_BAD, ORANGE_PICK)]
                for sfx in ("", " (on map)")]
SENS_COLOURS = [("Raises net value", BLUE_GOOD), ("Lowers net value", ORANGE_BAD)]
def _sentence(t):
    return t.replace(" only ", " ").replace(" only;", ";").replace(" only,", ",")


COST_SHEETS = [(c[0], _sentence(c[1])) + tuple(c[2:]) for c in COST_SHEETS]
COST_WS = "".join(cost_ws(c[0], c[1], c[2], c[3], c[4], c[6], c[7]) for c in COST_SHEETS) + sens_ws()


PICKER_WS = f"""<worksheet name='Option picker'>
<table><view>
<datasources><datasource caption='map_points' name='{MAP_DS}' /><datasource name='Parameters' /></datasources>
<datasource-dependencies datasource='Parameters'>{PARAM_COL}</datasource-dependencies>
{COST_DEPS}
{OPTION_CALCS}{YEAR_CALCS}{OPENED_COL}
<column-instance column='[Calc_OptionPicked]' derivation='None' name='[none:Calc_OptionPicked:nk]' pivot='key' type='nominal' />
<column-instance column='[Calc_Bar]' derivation='User' name='[usr:Calc_Bar:qk]' pivot='key' type='quantitative' />
</datasource-dependencies>
{member_filter('none:Type:nk', ['Cost'])}
{member_filter('none:Label:nk', ['Picker'])}
{option_sort()}
<slices><column>{M}.[none:Type:nk]</column><column>{M}.[none:Label:nk]</column></slices>
<aggregation value='true' />
</view>
{base_style("<style-rule element='axis'><format attr='display' class='0' field='" + M + ".[usr:Calc_Bar:qk]' scope='rows' value='false' /></style-rule>")}
<panes><pane selection-relaxation-option='selection-relaxation-allow'>
<view><breakdown value='auto' /></view>
<mark class='Shape' />
<mark-sizing mark-sizing-setting='marks-scaling-off' />
<encodings><shape column='{M}.[none:Calc_OptionPicked:nk]' /></encodings>
{tooltip(run('Show ', 9, T1), run('<' + M + '.[none:Crash Window:nk]>', 9, T1, True), run(' on the map', 9, T1))}
<style><style-rule element='mark'><format attr='mark-labels-show' value='false' /><format attr='size' value='1.6' /></style-rule></style>
</pane></panes>
<rows>{M}.[usr:Calc_Bar:qk]</rows>
<cols>{M}.[none:Crash Window:nk]</cols>
</table>
<simple-id uuid='{sid()}' />
</worksheet>"""


ACTIONS = f"""<actions>
<edit-parameter-action caption='Pick a year' name='[Action_PickYear]'>
<activation type='on-select' />
<source dashboard='I-80 and TRIC' type='sheet' worksheet='Year bar' />
<agg-type type='attr' />
<clear-option type='do-nothing' value='i:1' />
<params>
<param name='source-field' value='{M}.[none:Calc_YearNum:nk]' />
<param name='target-parameter' value='[Parameters].[Parameter 1]' />
</params>
</edit-parameter-action>
{''.join(f'''<edit-parameter-action caption='Show option on map ({i})' name='[Action_PickOption{i}]'>
<activation type='on-select' />
<source dashboard='I-80 and TRIC' type='sheet' worksheet='{c[0]}' />
<agg-type type='attr' />
<clear-option type='do-nothing' value='i:1' />
<params>
<param name='source-field' value='{M}.[none:Crash Window:nk]' />
<param name='target-parameter' value='[Parameters].[Parameter 2]' />
</params>
</edit-parameter-action>''' for i, c in enumerate(COST_SHEETS))}
{''.join(f'''<edit-parameter-action caption='Test option below ({i})' name='[Action_TestOption{i}]'>
<activation type='on-select' />
<source dashboard='I-80 and TRIC' type='sheet' worksheet='{c[0]}' />
<agg-type type='attr' />
<clear-option type='do-nothing' value='i:1' />
<params>
<param name='source-field' value='{M}.[none:Crash Window:nk]' />
<param name='target-parameter' value='[Parameters].[Parameter 3]' />
</params>
</edit-parameter-action>''' for i, c in enumerate(COST_SHEETS))}
</actions>"""
# owner removed the option picker above the map; clicking an option's bar in the charts below shows it on the map


MAP_WS = f"""<worksheet name='TRIC growth map'>
{title("As TRIC grew, I-80 traffic and crashes climbed",
       "From 2027 showing: <[Parameters].[Parameter 2]>  Â·  Click a year below or an option's bar in the charts. Drag to move, scroll to zoom.")}
<table><view>
<datasources><datasource caption='map_points' name='{MAP_DS}' /><datasource name='Parameters' /></datasources>
<mapsources><mapsource name='Tableau' /></mapsources>
<datasource-dependencies datasource='Parameters'>{PARAM_COL}</datasource-dependencies>
<datasource-dependencies datasource='{MAP_DS}'>
{YEAR_CALCS}{OPTION_CALCS}
<column caption='Option' datatype='string' name='[Crash Window]' role='dimension' type='nominal' />
<column datatype='string' name='[Label]' role='dimension' type='nominal' />
<column aggregation='Avg' datatype='real' name='[Latitude]' role='measure' semantic-role='[Geographical].[Latitude]' type='quantitative' />
<column caption='Tooltip text' datatype='string' name='[Location Precision]' role='dimension' type='nominal' />
<column caption='Year' datatype='string' name='[Opened]' role='dimension' type='nominal' />
<column aggregation='Avg' datatype='real' name='[Longitude]' role='measure' semantic-role='[Geographical].[Longitude]' type='quantitative' />
<column datatype='string' name='[Name]' role='dimension' type='nominal' />
<column datatype='string' name='[Type]' role='dimension' type='nominal' />
<column-instance column='[Latitude]' derivation='Avg' name='[avg:Latitude:qk]' pivot='key' type='quantitative' />
<column-instance column='[Longitude]' derivation='Avg' name='[avg:Longitude:qk]' pivot='key' type='quantitative' />
<column-instance column='[Crash Window]' derivation='None' name='[none:Crash Window:nk]' pivot='key' type='nominal' />
<column-instance column='[Label]' derivation='None' name='[none:Label:nk]' pivot='key' type='nominal' />
<column datatype='real' name='[Corridor Crashes Per Year]' role='measure' type='quantitative' />
<column-instance column='[Corridor Crashes Per Year]' derivation='Sum' name='[sum:Corridor Crashes Per Year:qk]' pivot='key' type='quantitative' />
<column-instance column='[Location Precision]' derivation='Attribute' name='[attr:Location Precision:nk]' pivot='key' type='nominal' />
<column-instance column='[Name]' derivation='None' name='[none:Name:nk]' pivot='key' type='nominal' />
<column-instance column='[Opened]' derivation='None' name='[none:Opened:nk]' pivot='key' type='nominal' />
<column-instance column='[Type]' derivation='None' name='[none:Type:nk]' pivot='key' type='nominal' />
<column-instance column='[Calc_ShowYear]' derivation='None' name='[none:Calc_ShowYear:nk]' pivot='key' type='nominal' />
<column-instance column='[Calc_ShowOption]' derivation='None' name='[none:Calc_ShowOption:nk]' pivot='key' type='nominal' />
</datasource-dependencies>
<filter class='categorical' column='{M}.[none:Calc_ShowYear:nk]'><groupfilter function='member' level='[none:Calc_ShowYear:nk]' member='true' user:ui-domain='database' user:ui-enumeration='inclusive' user:ui-marker='enumerate' /></filter>
{bool_filter('none:Calc_ShowOption:nk')}
{draw_order_sort()}
<slices><column>{M}.[none:Calc_ShowYear:nk]</column><column>{M}.[none:Calc_ShowOption:nk]</column></slices>
<aggregation value='true' />
</view>
{base_style("<style-rule element='axis'>"
            f"<encoding attr='space' class='1' field='{M}.[avg:Latitude:qk]' field-type='quantitative' fold='true' scope='rows' synchronized='true' type='space' />"
            "</style-rule>"
            "<style-rule element='map'><format attr='washout' value='0.15' /><format attr='map-style' value='streets' /></style-rule>")}
<panes><pane selection-relaxation-option='selection-relaxation-allow'>
<view><breakdown value='auto' /></view>
<mark class='Automatic' />
</pane>
<pane id='1' selection-relaxation-option='selection-relaxation-allow' y-axis-name='{M}.[avg:Latitude:qk]'>
<view><breakdown value='auto' /></view>
<mark class='Line' />
<mark-sizing mark-sizing-setting='marks-scaling-off' />
<encodings>
<color column='{M}.[none:Type:nk]' />
<size column='{M}.[sum:Corridor Crashes Per Year:qk]' />
<lod column='{M}.[none:Name:nk]' />
<tooltip column='{M}.[attr:Location Precision:nk]' />
<path column='{M}.[none:Label:nk]' />
</encodings>
{tooltip(run('<' + M + '.[attr:Location Precision:nk]>', 9, T1))}

<style><style-rule element='mark'>
<format attr='mark-labels-show' value='false' />
<format attr='mark-markers-mode' value='none' />
<format attr='size' value='0.7' />
</style-rule></style>
</pane>
<pane id='2' selection-relaxation-option='selection-relaxation-allow' y-axis-name='{M}.[avg:Latitude:qk]' y-index='1'>
<view><breakdown value='auto' /></view>
<mark class='Shape' />
<mark-sizing mark-sizing-setting='marks-scaling-off' />
<encodings>
<shape column='{M}.[none:Type:nk]' />
<lod column='{M}.[none:Name:nk]' />
<tooltip column='{M}.[attr:Location Precision:nk]' />
</encodings>
{tooltip(run('<' + M + '.[attr:Location Precision:nk]>', 9, T1))}
<style><style-rule element='mark'>
<format attr='mark-labels-show' value='false' />
<format attr='size' value='3.2' />
</style-rule></style>
</pane></panes>
<rows>({M}.[avg:Latitude:qk] + {M}.[avg:Latitude:qk])</rows>
<cols>{M}.[avg:Longitude:qk]</cols>
</table>
<simple-id uuid='{sid()}' />
</worksheet>"""


def cap_col(n, dt="integer", role="measure", typ="quantitative", extra=""):
    return f"<column datatype='{dt}'{extra} name='[{n}]' role='{role}' type='{typ}' />"


CAP_LOD = (f"<lod column='{C}.[sum:Capacity High:qk]' />"
           f"<lod column='{C}.[sum:Capacity Low:qk]' />")
BAR_STYLE = ("<format attr='mark-labels-show' value='true' />"
             "<format attr='mark-labels-cull' value='true' />"
             "<format attr='size' value='0.55' />")
HIDE_AXES = ("<style-rule element='axis'>"
             f"<format attr='display' class='0' field='{C}.[sum:Daily Vehicles:qk]' scope='rows' value='false' />"
             f"<format attr='display' class='0' field='{C}.[sum:Region Population:qk]' scope='rows' value='false' />"
             "</style-rule>")

CAP_DEPS = f"""<datasources><datasource caption='capacity' name='{CAP_DS}' /></datasources>
<datasource-dependencies datasource='{CAP_DS}'>
{cap_col('Daily Vehicles', extra=" default-format='n#,##0'")}
{cap_col('Kind', 'string', 'dimension', 'nominal')}
{cap_col('Pct of Capacity')}
{cap_col('Region Population', extra=" default-format='n#,##0'")}
{cap_col('Year', 'integer', 'dimension', 'ordinal')}
<column-instance column='[Kind]' derivation='None' name='[none:Kind:nk]' pivot='key' type='nominal' />
<column-instance column='[Year]' derivation='None' name='[none:Year:ok]' pivot='key' type='ordinal' />
<column-instance column='[Daily Vehicles]' derivation='Sum' name='[sum:Daily Vehicles:qk]' pivot='key' type='quantitative' />
<column-instance column='[Pct of Capacity]' derivation='Sum' name='[sum:Pct of Capacity:qk]' pivot='key' type='quantitative' />
<column-instance column='[Region Population]' derivation='Sum' name='[sum:Region Population:qk]' pivot='key' type='quantitative' />
</datasource-dependencies>"""


def hide_axis(inst):
    return f"<style-rule element='axis'><format attr='display' class='0' field='{C}.[{inst}]' scope='rows' value='false' /></style-rule>"


def cap_refline(value, label, scope="per-table", z=1):
    v = f"{C}.[sum:Daily Vehicles:qk]"
    return (f"<reference-line axis-column='{v}' enable-instant-analytics='true' formula='constant' id='capline{value}' "
            f"label='{q(label)}' label-type='custom' scope='{scope}' value='{value}' value-column='{v}' z-order='{z}' />")


def _lockwood_title():
    """Owner: titles stay true when the model changes."""
    rows = capacity_rows()
    over = [r[0] for r in rows if r[2] >= SM.CAP_2LANE]
    if over:
        return f"I-80 at Lockwood is full at rush hour by about {over[0]}"
    top = max(rows, key=lambda r: r[0])
    return f"I-80 at Lockwood is {top[2] / SM.CAP_2LANE:.0%} full at rush hour by {top[0]}, and still climbing"


# owner: two separate charts (traffic, then population) instead of one dual chart; no gray capacity band
TRAFFIC_WS = f"""<worksheet name='I-80 traffic'>
{title(_lockwood_title(),
       "Vehicles a day on I-80 at Lockwood, east of Sparks. Blue = NDOT counts; gray = forecast (NDOT's rush-hour growth, "
       "about 1% a year; NDOT's own 2050 figure here is 70,000). Line = traffic at which the busiest hour fills 2 lanes each way; "
       f"with 3 lanes after widening, about {round(SM.CAP_3LANE, -3):,.0f} a day.")}
<table><view>
{CAP_DEPS}
<aggregation value='true' />
</view>
{base_style(hide_axis('sum:Daily Vehicles:qk').replace("<style-rule element='axis'>", "<style-rule element='axis'>"
     f"<encoding attr='space' class='0' field='{C}.[sum:Daily Vehicles:qk]' field-type='quantitative' max='{SM.CAP_2LANE * 1.12:.0f}' "
     "min='0' range-type='fixed' scope='rows' type='space' />"))}
<panes><pane selection-relaxation-option='selection-relaxation-allow'>
<view><breakdown value='auto' /></view>
<mark class='Bar' />
<encodings>
<color column='{C}.[none:Kind:nk]' />
<text column='{C}.[sum:Daily Vehicles:qk]' />
<tooltip column='{C}.[sum:Pct of Capacity:qk]' />
</encodings>
{cap_refline(SM.CAP_2LANE, f"Full at rush hour with 2 lanes each way (about {round(SM.CAP_2LANE, -3):,.0f} a day)", "per-pane", 2)}
{tooltip(run('<' + C + '.[none:Year:ok]>: <' + C + '.[sum:Daily Vehicles:qk]> vehicles a day (<' + C
             + '.[none:Kind:nk]>), about <' + C + '.[sum:Pct of Capacity:qk]>% of what 2 lanes each way carry at rush hour.', 9, T1))}
<customized-label><formatted-text>{run('<' + C + '.[sum:Daily Vehicles:qk]>', 9, T1, True)}{run(' a day', 8, T2)}</formatted-text></customized-label>
<style><style-rule element='mark'>{BAR_STYLE}</style-rule></style>
</pane></panes>
<rows>{C}.[sum:Daily Vehicles:qk]</rows>
<cols>{C}.[none:Year:ok]</cols>
</table>
<simple-id uuid='{sid()}' />
</worksheet>"""

POP_WS = f"""<worksheet name='Region population'>
{title("More people living nearby",
       "People living in Washoe, Lyon and Storey counties: the commuters behind the traffic.")}
<table><view>
{CAP_DEPS}
<aggregation value='true' />
</view>
{base_style(hide_axis('sum:Region Population:qk'))}
<panes><pane selection-relaxation-option='selection-relaxation-allow'>
<view><breakdown value='auto' /></view>
<mark class='Bar' />
<encodings>
<text column='{C}.[sum:Region Population:qk]' />
</encodings>
{tooltip(run('<' + C + '.[none:Year:ok]>: <' + C + '.[sum:Region Population:qk]> people in Washoe, Lyon and Storey counties.', 9, T1))}
<customized-label><formatted-text>{run('<' + C + '.[sum:Region Population:qk]>', 9, T1, True)}{run(' people', 8, T2)}</formatted-text></customized-label>
<style><style-rule element='mark'>{BAR_STYLE}<format attr='mark-color' value='{GRAY}' /></style-rule></style>
</pane></panes>
<rows>{C}.[sum:Region Population:qk]</rows>
<cols>{C}.[none:Year:ok]</cols>
</table>
<simple-id uuid='{sid()}' />
</worksheet>"""

CAP_WS = TRAFFIC_WS  # owner: population chart removed


# =====================================================================
# 4. Dashboard (1200 px wide, gray page, white cards, legends + notes under each chart)
# =====================================================================
W, H = 1200, 1792 - 104 + 338 + 16 + 40  # owner: cost card 486 + sensitivity row 330 + its title/dropdown row 40


def box(x, y, w, h):
    u = lambda v, t: round(v / t * 100000)
    return f"h='{u(h, H)}' w='{u(w, W)}' x='{u(x, W)}' y='{u(y, H)}'"


def zstyle(bg=None, margin=0, padding=0):
    b = f"<format attr='background-color' value='{bg}' />" if bg else ""
    return (f"<zone-style><format attr='border-style' value='none' /><format attr='border-width' value='0' />"
            f"<format attr='margin' value='{margin}' /><format attr='padding' value='{padding}' />{b}</zone-style>")


HEADER_TXT = (run("USA PARKWAY'S TRAFFIC PROBLEM", 20, T1, True, font=SEMI) + NL  # owner's title
              + run("TRIC's growth is filling I-80. The widening is funded; a commuter train on the existing tracks would cut "
                    "traffic and crashes further. Click an option in the charts below to see it on the map.", 10, T2))
MAP_NOTE = run(
    "Sources: NDOT crash records 2021â€“25; NHTSA FARS fatal crashes 2010â€“24; NDOT traffic counts 2010â€“25; OpenStreetMap. "
    "One crash icon per route or town per year. 2010â€“20 crashes are estimates; 2026+ are forecasts from the 2025 counts "
    "(I-80: NDOT's growth, about 1% a year; other roads: 2016â€“25 trend, then 1.5% a year). From 2027, I-80 Vistaâ€“USA Pkwy "
    "follows the option shown and matches the charts below; road colours "
    "show how full the busiest hour is. "
    "Year line: dashed after 2032 = every 5 years. Shows timing, not proof TRIC caused crashes.",
    9, T3, italic=True)
CAP_NOTE = run("Sources: NDOT traffic counts at Lockwood (station 0310070); 2050: NDOT 2025 public meeting (70,000 a day). "
               f"Capacity (Highway Capacity Manual style): {SM.LANE_CAP:,} vehicles an hour per lane in the busiest hour; NDOT counts "
               f"about {SM.PEAK_NOW:,} an hour westbound at rush hour now, {SM.peak_factor():.1%} of a day's traffic.", 9, T3, italic=True)

# owner: keep the map / year line at the width Tableau gave it before the right charts were changed (~1000 px).
# The MAP card is fixed so edits to the right-hand chart can't squeeze the year line again.
LX, RX, LW, RW = 16, 1016, 984, 168
TOP, MAPH, LEGH, NOTEH = 96, 560, 120, 92  # map legend has 6 entries


PAGERH = 76  # owner: ticks/symbols bigger (size 4.6), more room; room for the project factories under the year line
PICKH = 0  # owner removed the option picker above the map
COSTH = 486  # owner: 4 charts, one bar per option; owner: room for 15 net bars; owner: 3 net bars per option (2050/2060/2070); cost card below (taller so titles and notes aren't cut off)


def legend_pair(zid, x, y, w, sheet, param, color_pane, shape_pane):
    h = w // 2
    return (f"<zone fixed-size='{LEGH}' is-fixed='true' {box(x, y, w, LEGH)} id='{zid + 5}' param='horz' type-v2='layout-flow'>"
            f"<zone {box(x, y, h, LEGH)} id='{zid + 2}' name='{q(sheet)}' pane-specification-id='{color_pane}' "
            f"param='{param}' show-title='false' type-v2='color'>{zstyle()}</zone>"
            f"<zone {box(x + h, y, w - h, LEGH)} id='{zid + 6}' name='{q(sheet)}' pane-specification-id='{shape_pane}' "
            f"param='{param}' show-title='false' type-v2='shape'>{zstyle()}</zone>{zstyle()}</zone>")


KEY_IMAGE = "Image/map_key.png"  # drawn by make_key.py; packed into the .twbx


def card(zid, x, w, sheet, legend_param, pane_id, note, pager=False, shape_pane=None, key_image=None, fixed=False):
    y1, y2, y3 = TOP, TOP + MAPH, TOP + MAPH + LEGH
    vh = MAPH - PAGERH - PICKH if pager else MAPH
    pz = (f"<zone fixed-size='{PAGERH}' is-fixed='true' {box(x, TOP + vh, w, PAGERH)} id='{zid + 4}' "
          f"name='Year bar' show-title='false'>{zstyle()}</zone>") if pager else ''
    fx = f"fixed-size='{w}' is-fixed='true' " if fixed else ""
    return (f"<zone {fx}{box(x, TOP, w, MAPH + LEGH + NOTEH)} id='{zid}' param='vert' type-v2='layout-flow'>"
            + f"<zone {box(x, y1 + (PICKH if pager else 0), w, vh)} id='{zid + 1}' name='{q(sheet)}'>{zstyle()}</zone>{pz}"
            + (f"<zone fixed-size='{LEGH}' is-centered='0' is-fixed='true' is-scaled='1' {box(x, y2, w, LEGH)} id='{zid + 2}' "
               f"param='{key_image}' type-v2='bitmap'>{zstyle()}</zone>" if key_image else
               legend_pair(zid, x, y2, w, sheet, legend_param, pane_id, shape_pane) if shape_pane else
               f"<zone fixed-size='{LEGH}' is-fixed='true' {box(x, y2, w, LEGH)} id='{zid + 2}' name='{q(sheet)}' "
               f"pane-specification-id='{pane_id}' param='{legend_param}' show-title='false' type-v2='color'>{zstyle()}</zone>") +
            f"<zone fixed-size='{NOTEH}' is-fixed='true' {box(x, y3, w, NOTEH)} id='{zid + 3}' type-v2='text'>"
            f"<formatted-text>{note}</formatted-text>{zstyle()}</zone>"
            f"{zstyle(CARD, 8, 12)}</zone>")


def traffic_card(zid):
    """Owner: the I-80 traffic chart, full width under the map, with its source note."""
    x, w, nh = LX, W - 32, 34
    return (f"<zone fixed-size='{TRAFH}' is-fixed='true' {box(x, TRAF_TOP, w, TRAFH)} id='{zid}' param='vert' type-v2='layout-flow'>"
            f"<zone {box(x, TRAF_TOP, w, TRAFH - nh)} id='{zid + 1}' name='I-80 traffic'>{zstyle()}</zone>"
            f"<zone fixed-size='{nh}' is-fixed='true' {box(x, TRAF_TOP + TRAFH - nh, w, nh)} id='{zid + 3}' type-v2='text'>"
            f"<formatted-text>{CAP_NOTE}</formatted-text>{zstyle()}</zone>"
            f"{zstyle(CARD, 8, 12)}</zone>")


def sens_card(zid):
    """Owner: what moves the answer (tornado) for the option on the map, full width under the cost charts."""
    x, w = LX, W - 32
    # owner: the chart's title is a dashboard text zone ("What could change the answer for"), then the option dropdown
    # right after it, so the dropdown reads as the end of the title; no other text in the row. Design manual: title
    # Tableau Semibold 12 pt #1F2328; Tableau's own control title hidden; white card, no extra borders.
    ph, tw, pw = SENS_HEADH, 312, 240
    head = run("One-way sensitivity analysis of NPV for", 12, T1, True, font=SEMI)  # owner: technical name of what it shows
    return (f"<zone fixed-size='{SENSH}' is-fixed='true' {box(x, SENS_TOP, w, SENSH)} id='{zid}' param='vert' type-v2='layout-flow'>"
            f"<zone fixed-size='{ph}' is-fixed='true' {box(x, SENS_TOP, w, ph)} id='{zid + 2}' param='horz' type-v2='layout-flow'>"
            f"<zone fixed-size='{tw}' is-fixed='true' {box(x, SENS_TOP, tw, ph)} id='{zid + 4}' type-v2='text'>"
            f"<formatted-text>{head}</formatted-text>{zstyle(None, 4, 4)}</zone>"
            f"<zone fixed-size='{pw}' is-fixed='true' {box(x + tw, SENS_TOP, pw, ph)} id='{zid + 3}' mode='compact' "
            f"param='[Parameters].[Parameter 3]' show-title='false' type-v2='paramctrl'>{zstyle(CARD, 4, 0)}</zone>"
            # no name= on a paramctrl zone (a name hides it; see VideoGameDashboard)
            f"<zone {box(x + tw + pw, SENS_TOP, w - tw - pw, ph)} id='{zid + 5}' type-v2='empty'>{zstyle()}</zone>"
            f"{zstyle()}</zone>"
            f"<zone {box(x, SENS_TOP + ph, w, SENSH - ph)} id='{zid + 1}' name='What moves the answer'>{zstyle(None, 0, 6)}</zone>"
            f"{zstyle(CARD, 8, 12)}</zone>")


def gauge_card(zid, x, w):
    """Owner: the traffic chart (population chart removed), then the source note."""
    total = MAPH + LEGH + NOTEH
    h1 = total - NOTEH
    return (f"<zone {box(x, TOP, w, total)} id='{zid}' param='vert' type-v2='layout-flow'>"
            f"<zone {box(x, TOP, w, h1)} id='{zid + 1}' name='I-80 traffic'>{zstyle()}</zone>"
            f"<zone fixed-size='{NOTEH}' is-fixed='true' {box(x, TOP + h1, w, NOTEH)} id='{zid + 3}' type-v2='text'>"
            f"<formatted-text>{CAP_NOTE}</formatted-text>{zstyle()}</zone>"
            f"{zstyle(CARD, 8, 12)}</zone>")


def _cost_heading():
    if all(_R[o]["npv"] < 0 for o in SM.OPTIONS[1:]):
        return "By USDOT's rules, none of the options pays back its cost"
    best = max(SM.OPTIONS[1:], key=lambda o: _R[o]["npv"])
    return f"{best} is the best value by USDOT's rules"


def _cost_summary():
    best = max(SM.OPTIONS[1:], key=lambda o: _R[o]["bcr"])
    safest = max(SM.OPTIONS[1:], key=lambda o: _R[o]["fewer"])
    top = _SENS and max(_SENS, key=lambda t: abs(t[1][best][1] - t[1][best][0]))[0]
    txt = (f"I-80 Vista Blvd to USA Parkway vs doing nothing, {SM.YEARS[0]}-{SM.END_YEAR}, today's dollars at 7%. "
           f"{best} returns the most per dollar (${_R[best]['bcr']:.2f} for every $1); {safest.lower()} prevents the most accidents. "
           f"The biggest unknown is {top.lower()}: see the last chart. ")
    return txt + "Hover for details; click a bar to show that option on the map."


COST_SUMMARY = _sentence(_cost_summary())
COST_TITLE = (run(_cost_heading(), 12, T1, True, font=SEMI) + NL
              + run(COST_SUMMARY, 9, T2))
COST_NOTE = run("USDOT benefit-cost method (2025-26 guidance): 7% discount rate to 2024, building plus 30 years of use "
                f"({SM.YEARS[0]}-{SM.END_YEAR}), value left at the end counted, fares left out (a transfer); crash costs, value of time "
                "and driving cost from USDOT. Widening $494M (NDOT); starter train $175M and $11M/yr, 14,500 rides a day (RTC Washoe "
                "rail study 2026); full build-out $900M+ (RTC); assumed: starter 2030, full 2036 with 19,000 rides rising 2%/yr, $25M/yr. "
                "Crashes: NDOT's Highway Safety Manual study for this stretch (widening -20%), scaled to NDOT's 2021-25 records. "
                f"Rush-hour capacity {SM.LANE_CAP:,} an hour a lane. New lanes, or room the train frees, fill {SM.INDUCED:.0%} of the way "
                "with new traffic within 10 years (single-project research, Cervero 2003). Riders lose 10 minutes a ride. "
                "Not counted: freight benefits of a second track.", 8, T3, italic=True)
_OLD_COST_NOTE = run("Crash costs, value of time, driving cost and the 3.1% discount rate: USDOT Benefit-Cost Analysis Guidance 2025. "
                "Widening $494M (NDOT); starter train $175M and $11M/yr, 14,500 rides a day (RTC Washoe rail study 2026); full "
                "build-out $900M+ (RTC). Assumed: starter opens 2030, full build-out 2036 with 19,000 rides a day rising 2%/yr, "
                "$25M/yr to run. Crashes: 216 a year in NDOT records 2021-25, rising with traffic. Ranges: riders \u00b125%, "
                "widening crash cut 10-30%, growth 1-2% a year after 2032. New room (lanes or cars the train takes off) fills with new "
                "traffic: 30% of it within 10 years (range 15-50%; less than the ~50-100% found for city highways, Duranton & Turner 2011). I-80 carries at most 125% of its capacity "
                "a day (115-135%); trips beyond that go elsewhere and stay delayed. Crash rate rises 10% per 10 points over 85% full "
                "(range 5-15%). Train riders pay a $2 fare (it also pays part of the running cost) and lose 10 minutes a ride (5-15). "
                "Not counted: freight benefits of a second track.", 8, T3, italic=True)
TRAFH = 300  # owner: I-80 traffic chart row (moved from the narrow right column; the map keeps its size or grows)
TRAF_TOP = TOP + MAPH + LEGH + NOTEH + 8
COST_TOP = TRAF_TOP + TRAFH + 8
SENS_HEADH = 40  # owner: the tornado's title + option dropdown row (not PICKH: that name is the old map picker's, used by card())
SENSH = 330 + SENS_HEADH  # owner: sensitivity (tornado) chart row, plus its dropdown
SENS_TOP = COST_TOP + COSTH + 8


def cost_card(zid):
    x, w = LX, W - 32
    th, nh = 70, 86  # (note got longer: demand assumptions) owner: room so the title and source note aren't cut off
    ch = COSTH - th - nh
    charts, cx = "", x
    for i, (n, *_r) in enumerate(COST_SHEETS):
        share = _r[4]
        cw = round(w * share)
        charts += f"<zone {box(cx, COST_TOP + th, cw, ch)} id='{zid + 3 + i}' name='{n}'>{zstyle(None, 0, 6)}</zone>"
        cx += cw
    return (f"<zone fixed-size='{COSTH}' is-fixed='true' {box(x, COST_TOP, w, COSTH)} id='{zid}' param='vert' type-v2='layout-flow'>"
            f"<zone fixed-size='{th}' is-fixed='true' {box(x, COST_TOP, w, th)} id='{zid + 1}' type-v2='text'>"
            f"<formatted-text>{COST_TITLE}</formatted-text>{zstyle()}</zone>"
            f"<zone {box(x, COST_TOP + th, w, ch)} id='{zid + 2}' param='horz' type-v2='layout-flow'>{charts}{zstyle()}</zone>"
            f"<zone fixed-size='{nh}' is-fixed='true' {box(x, COST_TOP + th + ch, w, nh)} id='{zid + 8}' type-v2='text'>"
            f"<formatted-text>{COST_NOTE}</formatted-text>{zstyle()}</zone>"
            f"{zstyle(CARD, 8, 12)}</zone>")


DASHBOARD = f"""<dashboard enable-sort-zone-taborder='true' name='I-80 and TRIC'>
<style><style-rule element='table'><format attr='background-color' value='{PAGE}' /></style-rule></style>
<size maxheight='{H}' maxwidth='{W}' minheight='{H}' minwidth='{W}' sizing-mode='fixed' />
<zones><zone h='100000' id='1' type-v2='layout-basic' w='100000' x='0' y='0'>
<zone {box(8, 8, W - 16, H - 16)} id='2' param='vert' type-v2='layout-flow'>
<zone fixed-size='80' is-fixed='true' {box(8, 8, W - 16, 80)} id='3' type-v2='text'>
<formatted-text>{HEADER_TXT}</formatted-text>{zstyle(None, 8, 4)}</zone>
<zone {box(8, TOP, W - 16, MAPH + LEGH + NOTEH)} id='4' param='horz' type-v2='layout-flow'>
{card(10, LX, W - 32, 'TRIC growth map', M + '.[none:Type:nk]', 1, MAP_NOTE, pager=True, key_image=KEY_IMAGE, fixed=True)}
{zstyle()}</zone>
{traffic_card(20)}
{cost_card(40)}
{sens_card(60)}
{zstyle()}</zone>
{zstyle(None, 8, 0)}</zone></zones>
<simple-id uuid='{sid()}' />
</dashboard>"""

WINDOWS_XML = f"""<windows source-height='51'>
<window class='dashboard' maximized='true' name='I-80 and TRIC'>
<viewpoints>
<viewpoint name='I-80 traffic'><zoom type='entire-view' /></viewpoint>

<viewpoint name='TRIC growth map'><default-map-tool-selection tool='1' /></viewpoint>
<viewpoint name='Year bar'><zoom type='entire-view' /></viewpoint>
{''.join(f"<viewpoint name='{c[0]}'><zoom type='entire-view' /></viewpoint>" for c in COST_SHEETS)}
<viewpoint name='What moves the answer'><zoom type='entire-view' /></viewpoint>
</viewpoints>
<active id='-1' />
<simple-id uuid='{sid()}' />
</window>
<window class='worksheet' hidden='true' name='TRIC growth map'><cards /><simple-id uuid='{sid()}' /></window>
<window class='worksheet' hidden='true' name='Year bar'><cards /><viewpoint><zoom type='entire-view' /></viewpoint><simple-id uuid='{sid()}' /></window>
{''.join(f"<window class='worksheet' hidden='true' name='{c[0]}'><cards /><viewpoint><zoom type='entire-view' /></viewpoint><simple-id uuid='{sid()}' /></window>" for c in COST_SHEETS)}
<window class='worksheet' hidden='true' name='What moves the answer'><cards /><viewpoint><zoom type='entire-view' /></viewpoint><simple-id uuid='{sid()}' /></window>
<window class='worksheet' hidden='true' name='I-80 traffic'><cards /><viewpoint><zoom type='entire-view' /></viewpoint><simple-id uuid='{sid()}' /></window>

</windows>"""


def external_shapes():
    import base64
    imgs = "".join(f"<shape name='{name}'>{base64.b64encode((HERE / 'icons' / f).read_bytes()).decode()}</shape>"
                   for name, f in SHAPES.items())
    return f"<external><shapes>{imgs}</shapes></external>"


def swap(s, start_tag, end_tag, new):
    i = s.find(start_tag)
    j = s.find(end_tag, i) + len(end_tag)
    assert i >= 0 and j > i, start_tag
    return s[:i] + new + s[j:]


# =====================================================================
# 5. Build
# =====================================================================
def main():
    if WORK.exists():
        shutil.rmtree(WORK)
    with zipfile.ZipFile(SRC) as z:
        z.extractall(WORK)
        names = z.namelist()
    twb = WORK / "I80_TRIC.twb"
    s = twb.read_text(encoding="utf-8")
    # owner: the base file's workbook-wide text colour is near-white (#e6efe8, left from an old dark theme); parameter
    # controls use it, so the dropdown text was white on white. The page is light now: dark text everywhere by default.
    s = s.replace("<style-rule element='all'>\n      <format attr='color' value='#e6efe8' />",
                  f"<style-rule element='all'>\n      <format attr='color' value='{T1}' />")

    rows = ROWS
    hyper = WORK / MAP_HYPER
    tmp = WORK / "map_new.hyper"
    write_map_data(rows, hyper, tmp)
    shutil.move(tmp, hyper)
    write_cap_data(capacity_rows(), WORK / CAP_HYPER)

    s = edit_datasources(s, LABELS)
    assert "name='Parameters'" not in s
    s = s.replace("<datasources>", "<datasources>" + PARAM_DS, 1)
    # Tableau only accepts <edit-parameter-action> when the manifest declares the ParameterAction file-format flag
    # (error D2E8DA72 'no declaration found for element edit-parameter-action' otherwise)
    if "<ParameterAction />" not in s:
        s = s.replace("<SchemaViewerObjectModel />", "<ParameterAction />\n    <ParameterActionClearSelection />\n    <SchemaViewerObjectModel />", 1)
        assert "<ParameterAction />" in s
    s = swap(s, "<worksheets>", "</worksheets>", f"{ACTIONS}<worksheets>{MAP_WS}{YEAR_WS}{COST_WS}{CAP_WS}</worksheets>")
    s = swap(s, "<dashboards>", "</dashboards>", f"<dashboards>{DASHBOARD}</dashboards>")
    s = swap(s, "<windows", "</windows>", WINDOWS_XML + external_shapes())
    s = re.sub(r"<thumbnails>.*?</thumbnails>", "", s, flags=re.S)
    ET.fromstring(s.split("?>", 1)[1].encode("utf-8"))  # well-formed check
    twb.write_text(s, encoding="utf-8")

    out = OUT
    try:
        zf = zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED)
    except PermissionError:
        out = HERE / "I80_TRIC_new.twbx"
        zf = zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED)
    (WORK / "Image").mkdir(exist_ok=True)
    shutil.copy(HERE / "icons" / "map_key.png", WORK / KEY_IMAGE)
    names = [n for n in names if n != KEY_IMAGE] + [KEY_IMAGE]
    with zf:
        for n in names:
            zf.write(WORK / n, n)
    print(f"built {out.name}: {len(rows)} map rows, twb {len(s):,} chars")


if __name__ == "__main__":
    main()

