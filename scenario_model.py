"""Six options for I-80 Sparks-TRIC: traffic, delay, crashes and their costs, USDOT benefit-cost style (owner request).

Options: Do nothing / Widening only / Widening + starter train / Widening + full train.
All money in millions of 2023 dollars. Every assumption is a named constant below and is listed in BUILD_GUIDE.md.
Sources: USDOT Benefit-Cost Analysis Guidance 2025 (Appendix A: crash costs, value of travel time, occupancy,
vehicle operating cost, 3.1% discount rate); NDOT (144 crashes/yr today, 183 no-build vs 146 build in 2030,
$475M + $19M preconstruction); RTC Washoe workforce rail study 2026 (starter ~$175M, 14,500 daily rides,
$11.0M/yr O&M; full build-out over $900M).
"""
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
OPTIONS = ["Do nothing", "Widening only", "Starter train only", "Full train only",
           "Widening + starter train", "Widening + full train"]


def widens(option):
    return option is not None and option.startswith("Widening")


def has_train(option):
    return option is not None and "train" in option


def full_train(option):
    return option is not None and "Full train" in option or (option or "").endswith("full train")
YEARS = list(range(2027, 2062))       # owner (USDOT practice): building 2027-31, then 30 years of use (2032-2061)
END_YEAR = YEARS[-1]
YEARS_LONG = list(range(2027, 2081))  # only for 'when would it pay off' (same trends carried on)
BASE_YEAR = 2024                      # USDOT: discount to a 2024 base year

# traffic: corridor average of the three I-80 count stations between Vista Blvd and USA Parkway
CORRIDOR_STATIONS = ["0310070", "0310071", "0312290"]
GROWTH_AFTER_2032 = 0.015           # other roads on the map, after their trend forecast ends
# owner (audit): I-80 Vista-USA Pkwy follows NDOT's forecast: rush hour about 2,800 an hour now, 3,600 by 2050 (+29%,
# NDOT 2025 public meeting), which also matches NDOT's 70,000 a day at Lockwood in 2050. Starts from the 2025 counts.
PEAK_2050 = 3600
GROWTH_I80 = (3600 / 2800) ** (1 / 25) - 1   # about 1.0% a year (tests 0.5% and 1.5%)
WIDEN_OPEN = 2032                   # NDOT: construction Q3 2027 - summer 2031
WORKZONE_YEARS = range(2028, 2032)  # work-zone years (assumption)
WORKZONE_CAPACITY = 0.90            # 10% less capacity during construction (assumption)
WORKZONE_CRASHES = 1.10             # 10% more crashes during construction (assumption)

# owner (USDOT/HCM practice): capacity is checked at the busiest hour in the busiest direction, not over a day.
# NDOT (2025 public meeting): about 2,800 vehicles an hour westbound in the PM peak just east of Vista Blvd today.
# PEAK_FACTOR = that hour's share of a day's two-way traffic (from the 2025 corridor count). LANE_CAP: HCM basic freeway
# capacity (~2,400 passenger cars/hour/lane at 65-70 mph) cut for ~20% trucks and the canyon grades (assumption, range
# 1,800-2,200). A road's daily-equivalent capacity = lanes each way x LANE_CAP / PEAK_FACTOR, so V/C = peak-hour V/C.
PEAK_NOW, LANE_CAP = 2800, 2000
MAX_VC = 1.0       # the peak hour can't carry more than capacity; the rest moves to other times or roads (range 0.95-1.05)
PEAK_SHARE, OFFPEAK_RATIO = 0.35, 0.6   # share of a day's trips in the busy hours, and how full the road is otherwise
# owner (research): new room fills with new traffic. NCST (UC Davis, used by Caltrans) finds a long-run elasticity of
# vehicle-miles to lane-miles near 1.0 for interstates, rural ones too (Duranton & Turner 2011). Applied to new lanes and
# to room the train frees, phased in over RAMP_YEARS. New trips get the rule-of-half benefit (USDOT), not a delay charge.
INDUCED, RAMP_YEARS = 0.4, 10       # owner: project level (Cervero 2003, 24 California freeway projects: lower than
                                    # region-wide studies); tests: 1.0 (region-wide research) and 0 (NDOT's model)

# owner: count riders' extra time (walk, wait, transfer), EXTRA_MIN a ride at the USDOT personal value of time.
# Fares ($2 a ride assumed) are a transfer from riders to the train, so USDOT leaves them out of the totals.
FARE, EXTRA_MIN = 2.00, 10          # range 5-15 minutes

# delay: BPR curve on the peak-hour volume/capacity ratio, 13 miles at 65 mph free flow
MILES, FREE_SPEED = 13, 65
CAR_SHARE, TRUCK_SHARE = 0.80, 0.20 # assumption
OCCUPANCY = 1.34                    # USDOT Table A-3, weekday peak
VTTS_PERSONAL, VTTS_TRUCK = 19.40, 35.70   # USDOT Table A-2 ($/hour)
VALUE_PER_VEH_HOUR = CAR_SHARE * OCCUPANCY * VTTS_PERSONAL + TRUCK_SHARE * VTTS_TRUCK

# crashes (owner: use NDOT's own study): NDOT I-80 East Widening safety analysis (HSM Chapters 18-19 via IHSDM, no local
# calibration): no-build 184.4 crashes a year in 2030 and 230.5 in 2050; build about 20% fewer. Calibrated to the NDOT
# crash records (1,078 in 2021-25 = 216 a year), as the HSM recommends: NDOT's trend at 2023 is about 168, so x ~1.28.
# Crashes then follow the vehicles each option carries (trips pushed elsewhere crash on other roads at the same rate).
NDOT_NOBUILD = {2030: 184.4, 2050: 230.5}
CRASHES_2021_25, WIDEN_CUT = 1078 / 5, 0.20   # widening cut: range 15-25%
# severity mix of NDOT-recorded I-80 crashes, Vista Blvd - USA Parkway, 2021-2025 (known severity only)
FATAL_SHARE, INJURY_SHARE, PDO_SHARE = 8 / 1101, 366 / 1101, 727 / 1101
COST_FATAL, COST_INJURY, COST_PDO = 14.806, 0.3295, 0.0095    # USDOT Table A-1, $M per crash
COST_PER_CRASH = FATAL_SHARE * COST_FATAL + INJURY_SHARE * COST_INJURY + PDO_SHARE * COST_PDO

# train
WEEKDAYS = 250
TRIP_MILES = 18                     # average driving trip avoided (Reno/Sparks to TRIC is 13-22 miles)
VOC_PER_MILE = 0.56                 # USDOT Table A-4, light-duty vehicles
STARTER_OPEN, STARTER_RIDES = 2030, 14500        # my estimate of earliest service; RTC study ridership
FULL_OPEN, FULL_RIDES, FULL_RIDE_GROWTH = 2036, 19000, 0.02   # assumption: ~25% of ~35,000 TRIC workers, rising
COST = {  # $M: (build spread over years, yearly operating cost from opening)
    "widening": (494, range(2027, 2032), 0.0),          # $475M construction + $19M preconstruction
    "starter": (175, range(2028, 2030), 11.0),          # RTC: ~$175M; $11.0M/yr O&M
    "full": (725, range(2032, 2036), 25.0),             # RTC: over $900M total incl. starter; O&M is my assumption
}
COST_FACTOR = 1.0                   # build-cost overrun or saving (range 0.8-1.3)
DISCOUNT = 0.07                     # USDOT 2025-26 guidance (OMB A-94 of 1992): 7% for all benefits and costs
# road upkeep: ~$24,000 per lane-mile per year to keep a lane in good repair (MnDOT figure cited to the MN Legislature;
# no NDOT per-lane-mile figure found). 13 miles x 4 lanes = 52 lane-miles today, 78 after the widening.
# Trains take cars off, but pavement wear comes almost all from trucks, so upkeep is not lowered for trains.
UPKEEP_PER_LANE_MILE = 0.024   # $M a year
LIFE = {"widening": 40, "starter": 40, "full": 40}   # years of useful life (assumption); residual value is straight-line

def station_years(st):
    """{year: (AADT, kind, low, high)} for 2010-2050. kind = 'count' (NDOT), 'filled' (gap), 'forecast'.
    Owner (audit): every forecast starts from the station's 2025 count (no drop between 2025 and 2026).
    I-80 Vista-USA Pkwy stations: NDOT's growth (GROWTH_I80). Other stations: the shape of forecast.py's trend,
    shifted to start at the 2025 count, then GROWTH_AFTER_2032 a year."""
    vals = {}
    estimated = set((st.get("EstimatedYears") or "").split(";"))
    for y in range(2010, 2026):
        if st.get(str(y)):
            vals[y] = (int(float(st[str(y)])), "filled" if str(y) in estimated else "count", None, None)
    for y in range(2010, 2026):  # fill any gap with the nearest counted year
        if y not in vals:
            near = min(vals, key=lambda k: abs(k - y))
            vals[y] = (vals[near][0], "filled", None, None)
    last = vals[2025][0]
    if st["Station"] in CORRIDOR_STATIONS:
        for y in range(2026, 2051):
            vals[y] = (int(round(last * (1 + GROWTH_I80) ** (y - 2025), -2)), "forecast", None, None)
        return vals
    fc = {}
    for r in csv.DictReader(open(HERE / "forecast_traffic.csv", encoding="utf-8")):
        if r["Station"] == st["Station"]:
            fc[int(r["Year"])] = (float(r["Forecast"]), float(r["Low80"]), float(r["High80"]))
    if fc:
        y0 = min(fc)
        g = fc[y0 + 1][0] / fc[y0][0] if y0 + 1 in fc else 1.0
        scale = last * g / fc[y0][0]          # the trend's shape, starting one year's growth above the 2025 count
        for y, (f, lo, hi) in fc.items():
            vals[y] = (int(round(f * scale, -2)), "forecast", int(round(lo * scale, -2)), int(round(hi * scale, -2)))
    end = max(vals)
    for y in range(end + 1, 2051):
        vals[y] = (int(round(vals[y - 1][0] * (1 + GROWTH_AFTER_2032), -2)), "forecast", None, None)
    return vals

_BASE = None


def corridor_base():
    """{year: vehicles a day} with no train: average of the corridor count stations (counts, then forecasts)."""
    global _BASE
    if _BASE is None:
        stations = [r for r in csv.DictReader(open(HERE / "aadt_stations.csv", encoding="utf-8")) if r["Station"] in CORRIDOR_STATIONS]
        series = [station_years(st) for st in stations]
        _BASE = {y: sum(s[y][0] for s in series) / len(series) for y in range(2021, 2051)}
        for y in range(2051, 2081):
            _BASE[y] = _BASE[y - 1] * (1 + GROWTH_I80)
    return _BASE


def train_rides(option, y):
    if full_train(option) and y >= FULL_OPEN:
        return FULL_RIDES * (1 + FULL_RIDE_GROWTH) ** (y - FULL_OPEN)
    if has_train(option) and y >= STARTER_OPEN:
        return STARTER_RIDES
    return 0.0


def cars_removed(option, y):
    """Average vehicles a day taken off I-80 (weekday rides -> vehicles -> yearly average)."""
    return train_rides(option, y) / OCCUPANCY * WEEKDAYS / 365


def peak_factor():
    """Share of a day's two-way traffic in the busiest hour, busiest direction (NDOT's 2,800 / 2025 corridor count)."""
    return PEAK_NOW / corridor_base()[2025]


def daily_capacity(lanes_each_way):
    """Vehicles a day the road can take before its busiest hour is full (same V/C as the peak hour)."""
    return lanes_each_way * LANE_CAP / peak_factor()


def ndot_nobuild(y):
    """NDOT's HSM forecast for no-build (straight line through 2030 and 2050, carried on), calibrated to the records."""
    (y0, c0), (y1, c1) = sorted(NDOT_NOBUILD.items())
    raw = c0 + (c1 - c0) * (y - y0) / (y1 - y0)
    cal = CRASHES_2021_25 / (c0 + (c1 - c0) * (2023 - y0) / (y1 - y0))
    return raw * cal


def delay_hours(vc):
    """Extra hours per vehicle over the 13 miles (BPR curve): busy hours at the peak V/C, the rest of the day lighter."""
    bpr = lambda x: MILES / FREE_SPEED * 0.15 * x ** 4
    return PEAK_SHARE * bpr(vc) + (1 - PEAK_SHARE) * bpr(vc * OFFPEAK_RATIO)


def model(years=None):
    base = corridor_base()
    cap2, cap3 = daily_capacity(2), daily_capacity(3)
    rows = []
    for opt in OPTIONS:
        widen = widens(opt)
        for y in (years or YEARS):
            removed = cars_removed(opt, y)
            cap = cap3 if (widen and y >= WIDEN_OPEN) else cap2
            if widen and y in WORKZONE_YEARS:
                cap *= WORKZONE_CAPACITY
            induced = 0.0  # new traffic: elasticity x share of room added (new lanes) or freed (train), phased in
            if widen and y >= WIDEN_OPEN:
                induced += INDUCED * (cap3 - cap2) / cap2 * base[y] * min(1, (y - WIDEN_OPEN + 1) / RAMP_YEARS)
            if removed:
                induced += INDUCED * removed * min(1, (y - STARTER_OPEN + 1) / RAMP_YEARS)
            demand = base[y] - removed + induced
            v = min(demand, MAX_VC * cap)                               # what I-80 actually carries
            vc = v / cap                                                # = peak-hour V/C
            delay_h = delay_hours(vc)
            delay_cost = delay_h * (demand - induced) * 365 * VALUE_PER_VEH_HOUR / 1e6
            if induced:  # rule of half: new trips gain half the time saved vs doing nothing
                dn_h = delay_hours(min(base[y], MAX_VC * cap2) / cap2)
                delay_cost -= 0.5 * induced * max(0.0, dn_h - delay_h) * 365 * VALUE_PER_VEH_HOUR / 1e6
            per_vehicle = ndot_nobuild(y) / base[y]                     # NDOT no-build crashes per vehicle that year
            on_i80 = per_vehicle * v
            if widen and y >= WIDEN_OPEN:
                on_i80 *= 1 - WIDEN_CUT
            if widen and y in WORKZONE_YEARS:
                on_i80 *= WORKZONE_CRASHES
            crashes = on_i80 + per_vehicle * (demand - v)               # trips pushed elsewhere crash there
            build = om = 0.0
            parts = ["widening"] if widen else []
            if has_train(opt):
                parts.append("starter")
            if full_train(opt):
                parts.append("full")
            for p in parts:
                total, span, yearly = COST[p]
                if y in span:
                    build += total * COST_FACTOR / len(span)
                opens = {"widening": WIDEN_OPEN, "starter": STARTER_OPEN, "full": FULL_OPEN}[p]
                if yearly and y >= opens:
                    om = yearly  # the full service's operating cost replaces the starter's
            lanes = 6 if (widen and y >= WIDEN_OPEN) else 4
            rides_y = train_rides(opt, y) * WEEKDAYS
            rows.append(dict(Option=opt, Year=y, Vehicles=round(v), Demand=round(demand), Induced=round(induced),
                             Capacity=round(cap), VC=round(vc, 3), Upkeep=MILES * lanes * UPKEEP_PER_LANE_MILE,
                             CarsRemoved=round(removed), DelayCost=delay_cost, Crashes=crashes, CrashesI80=on_i80,
                             FatalCrashes=crashes * FATAL_SHARE, CrashCost=crashes * COST_PER_CRASH,
                             Build=build, Operate=om,
                             DrivingSaved=removed * 365 * TRIP_MILES * VOC_PER_MILE / 1e6,
                             RiderTime=rides_y * EXTRA_MIN / 60 * VTTS_PERSONAL / 1e6,
                             Discount=1 / (1 + DISCOUNT) ** (y - BASE_YEAR)))
    return rows


def residual(option, end=None):
    """$M of useful life left in what was built at the end of the analysis period (straight line, USDOT/GAAP)."""
    end = end or END_YEAR
    parts = ["widening"] if widens(option) else []
    if has_train(option):
        parts.append("starter")
    if full_train(option):
        parts.append("full")
    out = 0.0
    for p in parts:
        total, span, _ = COST[p]
        for y in span:
            out += total * COST_FACTOR / len(span) * max(0.0, 1 - max(0, end - y) / LIFE[p])
    return out


def summary(rows, discounted=False, end=None):
    """{option: totals 2027-end and benefits vs doing nothing}. USDOT layout: costs = build + running + extra upkeep;
    benefits = less delay + fewer crashes + less driving - riders' extra time; residual value counts as a benefit."""
    end = end or END_YEAR
    tot = {}
    for r in rows:
        if r["Year"] > end:
            continue
        f = r["Discount"] if discounted else 1.0
        t = tot.setdefault(r["Option"], dict(Build=0, Operate=0, Upkeep=0, DelayCost=0, CrashCost=0, DrivingSaved=0,
                                             RiderTime=0, Crashes=0, FatalCrashes=0))
        for k in t:
            t[k] += r[k] * (1 if k in ("Crashes", "FatalCrashes") else f)
    dn = tot["Do nothing"]
    for o, t in tot.items():
        t["ExtraUpkeep"] = t["Upkeep"] - dn["Upkeep"]
        t["Cost"] = t["Build"] + t["Operate"] + t["ExtraUpkeep"]
        t["DelaySaved"] = dn["DelayCost"] - t["DelayCost"]
        t["CrashSaved"] = dn["CrashCost"] - t["CrashCost"]
        t["Residual"] = residual(o, end) * (1 / (1 + DISCOUNT) ** (end - BASE_YEAR) if discounted else 1.0)
        t["Benefits"] = t["DelaySaved"] + t["CrashSaved"] + t["DrivingSaved"] - t["RiderTime"] + t["Residual"]
        t["Net"] = t["Benefits"] - t["Cost"]
        t["BCR"] = t["Benefits"] / t["Cost"] if t["Cost"] > 0 else None
        t["Savings"] = t["Benefits"]  # older name
    return tot


def payback_year(rows, option, discounted=True):
    """First year the option's cumulative benefits vs doing nothing exceed its cumulative cost (no residual)."""
    dn = {r["Year"]: r for r in rows if r["Option"] == "Do nothing"}
    cum = 0.0
    for r in (r for r in rows if r["Option"] == option):
        d = dn[r["Year"]]
        f = r["Discount"] if discounted else 1.0
        cum += f * ((d["DelayCost"] - r["DelayCost"]) + (d["CrashCost"] - r["CrashCost"]) + r["DrivingSaved"]
                    - r["RiderTime"] - r["Build"] - r["Operate"] - (r["Upkeep"] - d["Upkeep"]))
        if cum > 0 and r["Year"] >= 2030:
            return r["Year"]
    return None


# ---- assumptions that move: the main case, one-at-a-time tests (tornado chart) and all-low / all-high cases
_MID = dict(RIDES=1.0, WIDEN_CUT=0.20, GROWTH_I80=GROWTH_I80, INDUCED=0.4, MAX_VC=1.0, EXTRA_MIN=10,
            LANE_CAP=2000, COST_FACTOR=1.0, DISCOUNT=0.07)
_RIDES0 = dict(STARTER_RIDES=STARTER_RIDES, FULL_RIDES=FULL_RIDES)
TESTS = [  # (row label, key, value that hurts, value that helps, words for each) - owner: short, plain wording
    ("Ridership", "RIDES", 0.75, 1.25, "25% fewer", "25% more"),
    ("Widening crash modification factor", "WIDEN_CUT", 0.15, 0.25, "15%", "25%"),
    ("I-80 traffic growth rate", "GROWTH_I80", 0.005, 0.015, "0.5% a year", "1.5% a year"),
    ("Induced demand", "INDUCED", 1.0, 0.0, "all of it", "none"),
    ("Peak-hour lane capacity", "LANE_CAP", 2200, 1800, "2,200", "1,800 an hour"),
    ("Transit travel-time penalty", "EXTRA_MIN", 15, 5, "15 min", "5 min"),
    ("Capital cost", "COST_FACTOR", 1.3, 0.8, "30% over", "20% under"),
    ("Discount rate", "DISCOUNT", 0.07, 0.031, "7%", "3.1% a year"),
]
TEST_WORDS = {t[0]: (t[4], t[5]) for t in TESTS}
CASES = {"mid": {}, "low": {t[1]: t[2] for t in TESTS}, "high": {t[1]: t[3] for t in TESTS}}


def set_params(**kw):
    """Set assumptions (keys of _MID); anything not given goes back to the main case."""
    global STARTER_RIDES, FULL_RIDES, WIDEN_CUT, GROWTH_I80, INDUCED, MAX_VC, EXTRA_MIN, LANE_CAP, COST_FACTOR
    global DISCOUNT, _BASE
    p = dict(_MID, **kw)
    STARTER_RIDES = _RIDES0["STARTER_RIDES"] * p["RIDES"]
    FULL_RIDES = _RIDES0["FULL_RIDES"] * p["RIDES"]
    WIDEN_CUT, GROWTH_I80, INDUCED, MAX_VC = p["WIDEN_CUT"], p["GROWTH_I80"], p["INDUCED"], p["MAX_VC"]
    EXTRA_MIN, LANE_CAP, COST_FACTOR, DISCOUNT = p["EXTRA_MIN"], p["LANE_CAP"], p["COST_FACTOR"], p["DISCOUNT"]
    _BASE = None


def use_case(name):
    set_params(**CASES[name])


def results(case="mid", **kw):
    """{option: npv, bcr, totals, accidents prevented, 2050 peak V/C of demand, payback} under one set of assumptions."""
    set_params(**(dict(CASES[case], **kw)))
    try:
        rows = model(YEARS)
        s, u = summary(rows, True), summary(rows, False)
        long_rows = model(YEARS_LONG)
        dn = s["Do nothing"]
        r50 = {r["Option"]: r for r in rows if r["Year"] == 2050}
        return {o: dict(npv=s[o]["Net"], bcr=s[o]["BCR"], net_undisc=u[o]["Net"], s=s[o],
                        fewer=dn["Crashes"] - s[o]["Crashes"], fewer_fatal=dn["FatalCrashes"] - s[o]["FatalCrashes"],
                        vc2050=r50[o]["Demand"] / r50[o]["Capacity"],
                        payback=payback_year(long_rows, o) if o != "Do nothing" else None) for o in OPTIONS}
    finally:
        set_params()


_SENS_CACHE = None


def sensitivity_full():
    """[(label, results with the first value tried, results with the second)], one assumption at a time (cached)."""
    global _SENS_CACHE
    if _SENS_CACHE is None:
        _SENS_CACHE = [(label, results(**{key: bad}), results(**{key: good})) for label, key, bad, good, *_ in TESTS]
    return _SENS_CACHE


def sensitivity():
    """[(label, {option: (npv with the first value tried, npv with the second)})], one at a time."""
    return [(label, {o: (rb[o]["npv"], rg[o]["npv"]) for o in OPTIONS[1:]}) for label, rb, rg in sensitivity_full()]


set_params()
CAP_2LANE, CAP_3LANE = round(daily_capacity(2)), round(daily_capacity(3))   # main case, for the dashboard



if __name__ == "__main__":
    R = results()
    print(f"peak factor {peak_factor():.4f}; daily-equivalent capacity 2 lanes {CAP_2LANE:,}, 3 lanes {CAP_3LANE:,}")
    for o in OPTIONS[1:]:
        m = R[o]
        print(f"{o:26s} NPV {m['npv']:6.0f}  BCR {m['bcr']:.2f}  accidents prevented {m['fewer']:5.0f}  2050 peak {m['vc2050']:.0%}  pays {m['payback']}")
