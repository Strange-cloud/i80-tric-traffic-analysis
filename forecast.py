"""Statistical forecasts to 2030.

Traffic: per NDOT count station, ordinary least squares trend on 2016-2025 (2020 left out: COVID), 80% prediction
interval -> forecast_traffic.csv.
Fatal crashes on the roads into TRIC (FARS, inside the map box): Poisson regression on (a) year and (b) corridor
traffic; the better-fitting model (AIC) gives the forecast, with an 80% prediction interval from simulation
-> forecast_crashes.csv. Prints a summary for the build guide.
"""
import csv
from pathlib import Path

import numpy as np
import statsmodels.api as sm

import build_workbook as b

HERE = Path(__file__).resolve().parent
FUT = list(range(2026, 2033))  # to 2032: first full year after the I-80 widening (~2031)
rng = np.random.default_rng(42)

# ---------------- traffic ----------------
stations = list(csv.DictReader(open(HERE / "aadt_stations.csv", encoding="utf-8")))
rows = []
for st in stations:
    est = set((st.get("EstimatedYears") or "").split(";"))
    yrs = [y for y in range(2016, 2026) if y != 2020 and st[str(y)] and str(y) not in est]  # counts only
    x = np.array(yrs, float)
    yv = np.array([float(st[str(y)]) for y in yrs])
    m = sm.OLS(yv, sm.add_constant(x)).fit()
    pr = m.get_prediction(sm.add_constant(np.array(FUT, float))).summary_frame(alpha=0.20)
    for y, (_, r) in zip(FUT, pr.iterrows()):
        rows.append([st["Station"], st["Route"], y, round(r["mean"], -2), round(max(r["obs_ci_lower"], 0), -2),
                     round(r["obs_ci_upper"], -2), round(m.params[1]), round(m.rsquared, 2)])
    print(f"{st['Station']} {st['Route']:<12} trend {m.params[1]:+,.0f}/yr  R2={m.rsquared:.2f}  2025={st['2025']}  "
          f"2030={rows[-1][3]:,.0f} ({rows[-1][4]:,.0f}-{rows[-1][5]:,.0f})")
with open(HERE / "forecast_traffic.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["Station", "Route", "Year", "Forecast", "Low80", "High80", "TrendPerYear", "R2"])
    w.writerows(rows)

# ---------------- crashes ----------------
fars = [r for r in b.load_fars() if b.on_route(r)]
years = list(range(2010, 2025))
counts = np.array([sum(1 for r in fars if r["yr"] == y) for y in years], float)
# corridor traffic index: mean AADT of the I-80 and USA Parkway stations each year (thousands)
corr = [st for st in stations if st["Route"] in ("I-80", "USA Parkway")]
def tindex(y):
    v = [float(st[str(y)]) for st in corr if st.get(str(y)) and str(y) not in (st.get("EstimatedYears") or "").split(";")]
    return np.mean(v) / 1000
ti = np.array([tindex(y) for y in years])
X_year = sm.add_constant(np.array(years, float) - 2010)
X_traf = sm.add_constant(ti)
m_year = sm.GLM(counts, X_year, family=sm.families.Poisson()).fit()
m_traf = sm.GLM(counts, X_traf, family=sm.families.Poisson()).fit()
disp = m_year.pearson_chi2 / m_year.df_resid
print("\ncrashes per year", dict(zip(years, counts.astype(int))))
print(f"Poisson ~ year:    {np.exp(m_year.params[1]) - 1:+.1%}/yr  p={m_year.pvalues[1]:.3f}  AIC={m_year.aic:.1f}")
print(f"Poisson ~ traffic: {np.exp(m_traf.params[1]) - 1:+.1%} per +1,000 vehicles/day  p={m_traf.pvalues[1]:.3f}  AIC={m_traf.aic:.1f}")
print(f"dispersion (Pearson chi2/df) = {disp:.2f}  (about 1 = Poisson fits)")
use_traffic = m_traf.aic < m_year.aic
model = m_traf if use_traffic else m_year
fut_all = [2025] + FUT
if use_traffic:
    ft = {}
    for y in fut_all:
        v = [float(st[str(y)]) if y == 2025 else next(r[3] for r in rows if r[0] == st["Station"] and r[2] == y) for st in corr]
        ft[y] = np.mean(v) / 1000
    Xf = sm.add_constant(np.array([ft[y] for y in fut_all]), has_constant="add")
else:
    Xf = sm.add_constant(np.array(fut_all, float) - 2010, has_constant="add")
beta = rng.multivariate_normal(model.params, model.cov_params(), 20000)
mu = np.exp(beta @ Xf.T)
sims = rng.poisson(mu)
# share of TRIC-road fatal crashes that are on the I-80 stretch being widened (Vista Blvd to USA Parkway)
def widened_i80(r):
    return "80" in r["Road"] and -119.70 <= r["lon"] <= -119.48
share = sum(1 for r in fars if widened_i80(r)) / len(fars)
WIDEN_DONE, CUT = 2032, 0.20  # NDOT: construction ~2027-2031; about 20% fewer crashes than with no improvements
print(f"share of TRIC-road fatal crashes on the I-80 stretch being widened: {share:.0%}")
out = []
for i, y in enumerate(fut_all):
    e = float(np.exp(Xf[i] @ model.params))
    f = 1 - CUT * share if y >= WIDEN_DONE else 1.0
    lo, hi = np.percentile(rng.poisson(mu[:, i] * f), [10, 90])
    out.append([y, round(e, 1), int(np.percentile(sims[:, i], 10)), int(np.percentile(sims[:, i], 90)),
                round(e * f, 1), int(lo), int(hi)])
    print(f"{y}: expected {out[-1][1]} (80% {out[-1][2]}-{out[-1][3]}); with widening {out[-1][4]} ({out[-1][5]}-{out[-1][6]})")
print("model used:", "traffic" if use_traffic else "year")
with open(HERE / "forecast_crashes.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["Year", "Expected", "Low80", "High80", "WithWidening", "WLow80", "WHigh80", "Model"])
    for r in out:
        w.writerow(r + ["Poisson ~ corridor traffic" if use_traffic else "Poisson ~ year"])
tot = [sum(o[1] for o in out if 2026 <= o[0] <= 2030)]
print(f"2026-2030 expected total: {tot[0]:.0f} (2020-24 actual {int(counts[-5:].sum())})")
