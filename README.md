# Washington Highway Vehicle Emissions

[![tests](https://github.com/shaerlimtiaco/wa-highway-emissions/actions/workflows/tests.yml/badge.svg)](https://github.com/shaerlimtiaco/wa-highway-emissions/actions/workflows/tests.yml)

Where do vehicle emissions concentrate on Washington's state highways, and how much of that comes from trucks? This project estimates annual vehicle miles traveled (VMT) and carbon dioxide (CO2) for 1,613 highway segments on 31 routes. Then it checks the estimates against nitrogen dioxide (NO2) measured by EPA air monitors.

It builds on my [wa-highway-lrs](https://github.com/shaerlimtiaco/wa-highway-lrs) project, which joined WSDOT speed limits and 2025 traffic volumes into segments by milepost.

## Key findings

- **22.6 billion vehicle miles a year** on these 31 routes, about 64% of the 35.4 billion WSDOT reports for all state highways, on roughly a fifth of the highway miles.
- **Emissions are concentrated.** I-5 produces 46% of the CO2 on 17% of the miles. US 2 covers 20% of the miles but produces under 5% of the CO2.
- **Trucks are 9.3% of vehicle miles but 25.8% of the CO2.** Counting trucks separately raised the total by 22%, from 9.0 to 11.1 million metric tons a year.
- **I-90 rose the most (+36%)** once trucks were counted. It has the highest truck share (14.7%) as the main freight route over the Cascades.
- **The real air agrees, with caveats.** The two EPA monitors 35–50 m from I-5 recorded the highest annual NO2 (14.6 and 12.9 ppb). The monitor 867 m away recorded the lowest (9.3 ppb). Ranked by NO2, all four monitors fall in the same order as nearby traffic.

## Method

1. **Vehicle miles** (`vmt_co2.py`): daily VMT = AADT (annual average daily traffic) × segment length. First pass: every vehicle counted as a car at EPA's 400 g CO2 per mile.
2. **Check the data before writing the math** (`truck_fields.py`): this showed that the Traffic Sections layer has no truck fields. The truck percentages are in WSDOT's Traffic Counts point layer.
3. **Trucks** (`trucks_co2.py`): match each segment to a count point on it by milepost. If none sits on it, use the nearest count on the same route within 5 miles. Otherwise, use the route's median. A `truck_source` column records which rule each segment used. CO2 rates by vehicle type:

   | Vehicle | g CO2 per mile | Source |
   |---|---|---|
   | Cars and light vehicles | 400 | EPA typical passenger vehicle |
   | Single-unit trucks | about 1,257 | EPA 10,180 g CO2 per gallon of diesel ÷ 8.1 mpg (FHWA Highway Statistics 2024, VM-1) |
   | Combination trucks | about 1,434 | same ÷ 7.1 mpg |

4. **Check against measurements** (`no2_monitors.py`): download EPA's AirData annual summaries and keep Washington's NO2 monitors. A spatial query to WSDOT's route points finds the highway within 1 km of each monitor. Those points are matched to segments by milepost to get the nearby traffic.

## Limits (read before quoting the numbers)

- **This is a screening-level estimate, not a regulatory inventory.** It uses national average fuel economy and ignores speed, congestion, grades and cold starts. A regulatory analysis would use EPA's MOVES model.
- **Truck coverage is uneven.** Only 381 of 1,231 count points had truck classification. About 19% of the highway miles (308 of 1,586) use a route median because no count was within 5 miles.
- **Four monitors can't prove anything.** By chance alone, four monitors fall in a perfect ranking 1 time in 24. The Duwamish monitor reads almost as high as the Tacoma freeway site with far less traffic nearby. That points to the port, industry and rail, which this model doesn't include.

## What I caught along the way

- **Ramps posing as highways.** The first NO2 run reported monitors 13–14 m from I-5. Those points were ramps: WSDOT gives ramps longer route IDs like `005Q116478`. The distances are now measured to the mainline (3-character route IDs), which gives 35–50 m.
- **A missing package.** pandas needs scipy for Spearman correlation. I computed it directly instead: correlate the ranks.
- **Checked against independent totals.** The VMT total and the truck share (9.3% here vs. about 10% from WSDOT's dashboard figures) both line up with WSDOT's published numbers.

## Tests

`pytest -v` runs 18 tests on small made-up tables with known answers. They run automatically on GitHub Actions for every push. They cover:

- Converting percents
- Keeping the latest count year, without letting an empty newer year erase older data
- Dropping impossible truck shares
- Every segment-matching rule
- The CO2 math against a hand calculation
- Distances, and ignoring ramps
- Adding traffic from two nearby highways without double-counting a route

I broke each rule on purpose to confirm a test fails. One broken rule slipped through at first, so I added a test for it.

## Files

| File | What it does |
|---|---|
| `vmt_co2.py` | Vehicle miles and car-only CO2 by segment and route |
| `truck_fields.py` | Lists the fields in WSDOT's traffic layer |
| `trucks_co2.py` | Splits CO2 into cars, single-unit and combination trucks |
| `no2_monitors.py` | EPA NO2 monitors vs. nearby highway traffic |
| `tests/test_emissions.py` | Automated tests |
| `outputs/` | Results as CSV files |

## Run it

```
pip install -r requirements.txt
python vmt_co2.py
python trucks_co2.py
python no2_monitors.py
pytest -v
```

The scripts expect `wa-highway-lrs` in the folder next to this one; it provides `outputs/speed_traffic_segments.csv`. EPA downloads are saved to `data/`, which isn't committed.

## Data sources

- WSDOT: Traffic Sections and Traffic Counts (TrafficData FeatureServer), AllStateRoutePoints
- EPA: AirData annual concentration by monitor; CO2 per gallon of diesel and gasoline; typical passenger vehicle emissions
- FHWA: Highway Statistics 2024, table VM-1 (miles per gallon by vehicle type)
