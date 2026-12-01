# I-80 Traffic Troubles from Sparks to TRIC (Tableau)

Did car crashes on I-80 east of Sparks rise as the Tahoe-Reno Industrial Center (TRIC) and USA Parkway grew? Is traffic outgrowing the freeway's two lanes each way? And which fix is worth the money: widening I-80, a commuter train, or both?

**[View the interactive dashboard on Tableau Public →](https://public.tableau.com/app/profile/chris.mcleod6376/viz/I-80TrafficTroublesfromSparkstoTRIC/I-80andTRIC)**

**Tools:** Python (pandas, NumPy, statsmodels, Tableau Hyper API) · Tableau · public government data (NHTSA, NDOT) and OpenStreetMap

## Summary

As TRIC grew, I-80 between Sparks and TRIC filled up and fatal crashes followed. Traffic keeps growing, and by 2050 the freeway is expected to run at about 90% of its capacity at rush hour if nothing changes. I compared six options with a cost-benefit model. None of them pays for itself by 2061 under federal (USDOT) discounting rules, but they trade off cost and safety very differently.

## Key findings

- **Fatal crashes on the roads into TRIC rose 85%:** 20 in 2010-14, 26 in 2015-19 and 37 in 2020-24 (NHTSA FARS). A Poisson regression puts the trend at about **+6.5% a year** (p = 0.015).
- **I-80 is filling up.** With no changes, the stretch from Vista Blvd to USA Parkway reaches about **90% of rush-hour capacity by 2050**.
- **The starter train returns the most per dollar:** about **$0.88 back for every $1** spent, with about 650 fewer crashes over 2027-2061.
- **Widening + a full train prevents the most crashes,** about **1,240 fewer (9 fewer fatal)**, but costs the most. It keeps I-80 at about 65% of capacity in 2050.
- **Widening alone does the least:** new lanes fill with new traffic (induced demand), so it returns about $0.15 per $1.
- **The biggest unknown is how much extra time train riders spend** compared with driving. The sensitivity chart shows which assumptions could change the answer.

## The dashboard

| Section | What it shows |
| --- | --- |
| **Map** | An animated streets map by year, from 2010 into the forecast years. Real road shapes are colored by daily traffic, with fatal crashes, NDOT crash clusters, TRIC projects and towns. Click an option in the charts to see its future on the map. |
| **Traffic by option** | I-80's share of capacity in 2050 for each of the six options. |
| **Cost and benefit charts** | Net present value, return per dollar and crashes avoided for each option vs doing nothing. Click a bar to show that option on the map. |
| **One-way sensitivity analysis** | How much the result moves when each assumption changes (ridership, capital cost, discount rate, induced demand and more). |

## How I built it

1. **Collected the data:** Python scripts pull fatal crashes from NHTSA FARS (2010-2024), every reported crash from NDOT's public crash service (2021-2025), traffic counts from NDOT's TRINA map service (2007-2025) and road shapes from OpenStreetMap.
2. **Cleaned and joined it:** kept crashes in Washoe, Storey and Lyon counties, matched each road segment to its nearest traffic counter, and filled a retired counter's missing years from a neighboring one (labeled "estimated").
3. **Forecast:** straight-line trends per counter for traffic (2020 left out because of COVID) and a Poisson regression for fatal crashes, with 80% prediction ranges.
4. **Modeled the options:** a cost-benefit model following USDOT guidance, with crash costs, travel delay, driving costs, upkeep, train ridership, induced demand and a 7% discount rate over 2027-2061. Crash predictions start from NDOT's own safety analysis and are calibrated to the 2021-2025 crash records.
5. **Checked it:** `audit_consistency.py` checks every number on the dashboard against the model.
6. **Built the workbook with code:** `build_workbook.py` writes the Tableau workbook and its data extracts.

The full method, data sources and known issues are in [`BUILD_GUIDE.md`](BUILD_GUIDE.md).

## Files

| File | What it does |
| --- | --- |
| `I80_TRIC.twbx` | The Tableau workbook (open in Tableau Public or Desktop) |
| `fetch_fars.py`, `fetch_ndot_crashes.py`, `fetch_trina.py`, `fetch_roads.py` | Download the crash, traffic and road data |
| `add_retired_station.py` | Fills in the retired I-80 traffic counter |
| `forecast.py` | Traffic and crash forecasts |
| `scenario_model.py` | The cost-benefit model for the six options |
| `make_icons.py`, `make_key.py` | Map icons and the map key |
| `build_workbook.py` | Builds the workbook |
| `audit_consistency.py` | Checks the dashboard numbers against the model |

## Limitations

- **Crash forecasts are totals.** They can't be placed on the map.
- **NDOT publishes crash-by-crash records only for the last 5 years.** For 2010-2020, I-80 crash counts come from NDOT stretch totals and are labeled as estimates.
- **Several inputs are estimates:** the two-lane capacity limit, train ridership and costs, and some map marker locations. The sensitivity chart shows how much each one matters.
- **A straight-line trend can't foresee** a recession, new TRIC tenants or other big changes.
- **Rising crashes and growing traffic go together, but this doesn't prove one caused the other.**

## Data

- NHTSA Fatality Analysis Reporting System (FARS), 2010-2024
- Nevada DOT: public crash data, TRINA traffic counts, county traffic reports, I-80 East Widening documents
- Nevada State Demographer (population)
- Road shapes © OpenStreetMap contributors (ODbL)

*A personal analysis, not affiliated with NDOT or any agency.*
