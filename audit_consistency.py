"""Cross-checks every number on the dashboard against scenario_model (run: python audit_consistency.py).
Prints MISMATCH lines; nothing else means all checks passed."""
import re
import sys
sys.path.insert(0, r"C:\Users\christopher\OneDrive\Documents\RenoCrashTableau")
import build_workbook as B
import scenario_model as SM

bad = 0


def check(ok, msg):
    global bad
    if not ok:
        bad += 1
        print("MISMATCH:", msg)


def num(s):
    return float(s.replace(",", "").replace("$", "").replace("M", ""))


rows = B.ROWS
R = SM.results()
model = {(r["Option"], r["Year"]): r for r in SM.model()}

# 1. map: I-80 Vista-USA Pkwy lines and crash icons in option years match the model
for r in rows:
    name, typ, opt, tip = r[0].split(' ', 1)[1] if r[0][:2].isdigit() else r[0], r[1], r[5], r[7]
    if opt in SM.OPTIONS and name.startswith("road "):
        y = int(r[4][:4])
        m = model[(opt, y)]
        v = int(num(re.search(r"Traffic: ([\d,]+)", tip).group(1)))
        pct = int(re.search(r"Capacity used: (\d+)%", tip).group(1))
        check(abs(v - round(m["Demand"], -2)) <= 100, f"map traffic {opt} {y}: {v} vs model demand {m['Demand']}")
        check(abs(pct - round(m["Demand"] / m["Capacity"] * 100)) <= 1, f"map % {opt} {y}: {pct} vs {m['Demand'] / m['Capacity']:.0%}")
    if opt in SM.OPTIONS and name.startswith("stretch "):
        y = int(r[4][:4])
        m = model[(opt, y)]
        c = num(re.search(r"Crashes: about ([\d,]+)", tip).group(1))
        check(abs(c - round(m["CrashesI80"])) <= 1, f"map crashes {opt} {y}: {c} vs {m['CrashesI80']:.0f}")
        pct = int(re.search(r"(\d+)% of capacity", tip).group(1))
        check(abs(pct - round(m["Demand"] / m["Capacity"] * 100)) <= 1, f"map icon % {opt} {y}: {pct}")

# 2. no jump between the last pre-option year (2026, map forecast) and 2027 (model) on the I-80 stretch
c26 = sum(num(re.search(r"Crashes: about ([\d,]+)", r[7]).group(1)) for r in rows
          if " stretch 2026 I-80, Sparks to TRIC" in " " + r[0])
c27 = model[("Do nothing", 2027)]["CrashesI80"]
check(abs(c26 - c27) / c27 < 0.12, f"I-80 crashes 2026 map {c26:.0f} vs 2027 model {c27:.0f}")

# 3. bottom charts match results()
cost = {r[5]: r for r in rows if r[1] == B.T_COST}
for r in rows:
    if r[1] != B.T_COST or r[8] in B.SENS_LABELS:
        continue
    o, v, lab = r[5], r[6], r[8]
    if r[0].endswith(" Traffic"):
        check(abs(v - round(R[o]["vc2050"] * 100)) <= 1, f"traffic chart {o}: {v} vs {R[o]['vc2050']:.0%}")
    elif r[0].endswith(" Cost"):
        check(abs(v - R[o]["s"]["Cost"]) <= 1, f"cost chart {o}: {v} vs {R[o]['s']['Cost']:.0f}")
    elif r[0].endswith(" BCR"):
        check(abs(v - R[o]["bcr"]) <= 0.01, f"BCR chart {o}: {v} vs {R[o]['bcr']:.2f}")
    elif r[0].endswith(" Crashes avoided"):
        check(abs(v - R[o]["fewer"]) <= 1, f"accident chart {o}: {v} vs {R[o]['fewer']:.0f}")

# 4. tornado = sensitivity()
sens = {(lab, o): pair for lab, by in SM.sensitivity() for o, pair in by.items()}
for r in rows:
    if r[1] == B.T_COST and r[8] in B.SENS_LABELS:
        o = r[5]
        lab = r[4].split(" (")[0]
        b, g = sens[(lab, o)]
        check(min(abs(r[6] - (b - R[o]["npv"])), abs(r[6] - (g - R[o]["npv"]))) <= 1, f"tornado {o} {lab}: {r[6]}")
        check(r[0].split(" (")[0].endswith(f"${abs(r[6]):,}M"), f"tornado label {o} {lab}: {r[0]} vs {r[6]}")
        check(f"${abs(r[6]):,}M" in r[7], f"tornado tooltip {o} {lab}: {r[7]!r} vs {r[6]}")

# 5. Lockwood chart vs the model's own forecast for that station
st = next(s for s in __import__("csv").DictReader(open(B.HERE / "aadt_stations.csv", encoding="utf-8")) if s["Station"] == B.CAP_STATION)
sv = SM.station_years(st)
for y, kind, v, _, lo, hi, pct in B.capacity_rows():
    if y in sv:
        check(abs(v - sv[y][0]) / sv[y][0] < 0.03, f"Lockwood chart {y}: {v} vs model station {sv[y][0]}")
    check(abs(pct - round(v / SM.CAP_2LANE * 100)) <= 1, f"Lockwood % {y}: {pct} vs {v / SM.CAP_2LANE:.0%} of 2 lanes")

# 6. words in notes and titles match the model's constants
txt = " ".join([B.COST_NOTE, B.CAP_NOTE, B.MAP_NOTE, B.HEADER_TXT, B.COST_SUMMARY])
for want in [f"{SM.LANE_CAP:,}", f"{SM.PEAK_NOW:,}", f"{SM.INDUCED:.0%}", "7%", f"{SM.EXTRA_MIN} minutes",
             "about 1% a year", f"{SM.YEARS[0]}-{SM.END_YEAR}"]:
    check(want in txt, f"notes don't mention {want}")
for stale in ["3.1% discount", "144 a year", "60,700", "91,100", "1:1", "125%"]:
    check(stale not in txt, f"notes still say '{stale}'")
notes = " ".join(B.PROJECT_NOTES.values())
check(f"{SM.WIDEN_CUT:.0%} fewer crashes" in notes, "year-line note on the widening's crash cut")
print("checks done;", bad, "mismatch(es)")
