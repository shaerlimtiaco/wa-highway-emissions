"""Lesson 1: vehicle miles traveled (VMT) and CO2 for every highway segment.

Reuses the 1,622 combined segments from the wa-highway-lrs project
(each has a route, begin/end mile, length, speed limit and daily traffic).

  daily VMT   = vehicles per day (AADT) x segment length in miles
  annual VMT  = daily VMT x 365
  CO2 (tons)  = annual VMT x grams of CO2 per mile / 1,000,000

First version: every vehicle counted as a typical passenger vehicle
(EPA: about 400 g CO2 per mile). Trucks come in Lesson 2.

Run it in your wa-highway-emissions folder. Needs pandas.
"""
import pandas as pd

SEGMENTS = "../wa-highway-lrs/outputs/speed_traffic_segments.csv"
CO2_G_PER_MILE = 400  # EPA, typical passenger vehicle (EPA-420-F-23-014)

seg = pd.read_csv(SEGMENTS, dtype={"rid": str})
seg["daily_vmt"] = seg["aadt"] * seg["miles"]
seg["annual_vmt"] = seg["daily_vmt"] * 365
seg["co2_tons_per_year"] = seg["annual_vmt"] * CO2_G_PER_MILE / 1_000_000
# Per mile of highway, so long rural segments and short urban ones can be compared fairly
seg["co2_tons_per_mile"] = seg["co2_tons_per_year"] / seg["miles"]
seg.to_csv("outputs/segment_vmt_co2.csv", index=False)

print(f"Segments: {len(seg):,} covering {seg['miles'].sum():,.0f} miles of highway")
print(f"Vehicle miles traveled: {seg['daily_vmt'].sum():,.0f} per day | {seg['annual_vmt'].sum() / 1e9:,.2f} billion per year")
print(f"CO2 if every vehicle were a typical passenger car: {seg['co2_tons_per_year'].sum():,.0f} metric tons per year\n")

by_route = (seg.groupby("rid")
              .agg(miles=("miles", "sum"), daily_vmt=("daily_vmt", "sum"), co2_tons=("co2_tons_per_year", "sum"))
              .sort_values("co2_tons", ascending=False))
by_route["share_of_co2"] = (by_route["co2_tons"] / by_route["co2_tons"].sum() * 100).round(1)
by_route["share_of_miles"] = (by_route["miles"] / by_route["miles"].sum() * 100).round(1)
by_route.round(0).to_csv("outputs/route_vmt_co2.csv")
print("Top 10 routes by CO2 (tons per year):")
print(by_route.head(10).round({"miles": 1, "daily_vmt": 0, "co2_tons": 0}).to_string(), "\n")

print("Most CO2 per mile of highway (the densest traffic):")
cols = ["rid", "begin", "end", "miles", "speed_mph", "aadt", "co2_tons_per_mile"]
print(seg.sort_values("co2_tons_per_mile", ascending=False)[cols].head(10).round({"begin": 2, "end": 2, "miles": 2, "co2_tons_per_mile": 0}).to_string(index=False))
print("\nSaved: outputs/segment_vmt_co2.csv, outputs/route_vmt_co2.csv")
