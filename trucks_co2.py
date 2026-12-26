"""Lesson 2, step 2: CO2 with trucks counted separately from cars.

Step 1 showed that the Traffic Sections layer (our AADT lines) has no truck
fields. The truck percentages live in a different layer: Traffic Counts
(layer 0), which is POINTS where WSDOT counted traffic. So we:

  1. Download the count points on our 31 routes, with their truck percents:
       SingleUnitTruckPct  - box trucks, dump trucks, most buses (one frame)
       DoubleUnitTruckPct  - a semi pulling one trailer
       TripleUnitTruckPct  - a semi pulling two or more trailers
     Double + triple = "combination trucks."
  2. Give every highway segment the truck mix from the count point(s)
     on it, or the nearest one on the same route if none sits on it.
     This is a point-to-line match, using the route milepost (ARM).
  3. Use a separate CO2 rate for each vehicle type:
       cars and other light vehicles   400 g/mile (EPA, typical vehicle)
       single-unit trucks  10,180 g CO2 per gallon of diesel / 8.1 mpg
       combination trucks  10,180 g CO2 per gallon of diesel / 7.1 mpg
     (Diesel factor: EPA. Miles per gallon: FHWA Highway Statistics 2024,
      table VM-1, national averages.)

Run it in your wa-highway-emissions folder. Needs pandas and requests.
"""
import numpy as np
import pandas as pd
import requests

SEGMENTS = "../wa-highway-lrs/outputs/speed_traffic_segments.csv"
COUNTS_URL = ("https://data.wsdot.wa.gov/arcgis/rest/services/Shared/"
              "TrafficData/FeatureServer/0/query")

CAR_G_PER_MILE = 400                      # EPA typical passenger vehicle
DIESEL_G_PER_GALLON = 10_180              # EPA
SINGLE_UNIT_G_PER_MILE = DIESEL_G_PER_GALLON / 8.1   # about 1,257
COMBINATION_G_PER_MILE = DIESEL_G_PER_GALLON / 7.1   # about 1,434

MAX_GAP = 5.0   # miles: farthest a count point can be from a segment and still be used


def download_counts(routes):
    """All count points on our routes, keeping each location's latest year."""
    rows, offset = [], 0
    in_list = ",".join(f"'{r}'" for r in routes)
    while True:
        page = requests.get(COUNTS_URL, params={
            "where": f"RouteIdentifier IN ({in_list})",
            "outFields": ("RouteIdentifier,AccumulatedRouteMile,AADT,ReportingYear,"
                          "SingleUnitTruckPct,DoubleUnitTruckPct,TripleUnitTruckPct"),
            "returnGeometry": "false",
            "resultOffset": offset,
            "resultRecordCount": 2000,
            "orderByFields": "OBJECTID",
            "f": "json",
        }, timeout=120).json()
        if "error" in page:
            raise SystemExit(f"WSDOT returned an error: {page['error']}")
        feats = page.get("features", [])
        rows += [f["attributes"] for f in feats]
        if not page.get("exceededTransferLimit") or not feats:
            break
        offset += len(feats)

    pts = pd.DataFrame(rows).rename(columns={
        "RouteIdentifier": "rid", "AccumulatedRouteMile": "arm",
        "SingleUnitTruckPct": "single", "DoubleUnitTruckPct": "double",
        "TripleUnitTruckPct": "triple", "ReportingYear": "year", "AADT": "count_aadt"})
    pts["rid"] = pts["rid"].astype(str)
    pts.to_csv("outputs/truck_counts_raw.csv", index=False)
    return pts


def clean_counts(pts):
    """Keep points that have truck data; convert percents to fractions."""
    pts = pts.dropna(subset=["arm"]).copy()
    pts = pts.dropna(subset=["single", "double", "triple"], how="all")
    for c in ["single", "double", "triple"]:
        pts[c] = pts[c].fillna(0)
    # WSDOT stores percents (12.5 means 12.5%). Check before dividing.
    pts["truck_total"] = pts["single"] + pts["double"] + pts["triple"]
    if pts["truck_total"].max() > 1.5:
        for c in ["single", "double", "triple", "truck_total"]:
            pts[c] = pts[c] / 100
    # Same location counted in several years: keep the latest.
    pts["arm_key"] = pts["arm"].round(2)
    pts = (pts.sort_values("year")
              .drop_duplicates(["rid", "arm_key"], keep="last")
              .drop(columns="arm_key"))
    # A truck share of 100% or more is impossible; drop it rather than trust it.
    pts = pts[pts["truck_total"] < 1]
    pts["combination"] = pts["double"] + pts["triple"]
    return pts


def assign_truck_shares(seg, pts, max_gap=MAX_GAP):
    """Give each segment a single-unit and combination truck share.

    On the segment -> average of the count points on it.
    Otherwise      -> nearest count point on the same route, if within max_gap miles.
    Otherwise      -> median of that route's points (or of all points).
    The 'truck_source' column records which rule was used, for QA.
    """
    seg = seg.copy()
    overall = pts[["single", "combination"]].median()
    singles, combos, sources = [], [], []
    by_route = {r: g for r, g in pts.groupby("rid")}
    for s in seg.itertuples():
        p = by_route.get(s.rid)
        if p is None or p.empty:
            singles.append(overall["single"]); combos.append(overall["combination"])
            sources.append("statewide median (no counts on route)")
            continue
        on = p[(p["arm"] >= s.begin) & (p["arm"] <= s.end)]
        if len(on):
            singles.append(on["single"].mean()); combos.append(on["combination"].mean())
            sources.append("count on segment")
            continue
        mid = (s.begin + s.end) / 2
        gap = (p["arm"] - mid).abs()
        if gap.min() <= max_gap:
            near = p.loc[gap.idxmin()]
            singles.append(near["single"]); combos.append(near["combination"])
            sources.append("nearest count on route")
        else:
            singles.append(p["single"].median()); combos.append(p["combination"].median())
            sources.append("route median (nearest count too far)")
    seg["single_unit_share"] = singles
    seg["combination_share"] = combos
    seg["car_share"] = 1 - seg["single_unit_share"] - seg["combination_share"]
    seg["truck_source"] = sources
    return seg


def add_co2(seg):
    """Annual VMT and CO2, split by vehicle type."""
    seg = seg.copy()
    seg["annual_vmt"] = seg["aadt"] * seg["miles"] * 365
    seg["truck_vmt"] = seg["annual_vmt"] * (seg["single_unit_share"] + seg["combination_share"])
    seg["co2_cars"] = seg["annual_vmt"] * seg["car_share"] * CAR_G_PER_MILE / 1e6
    seg["co2_single_unit"] = seg["annual_vmt"] * seg["single_unit_share"] * SINGLE_UNIT_G_PER_MILE / 1e6
    seg["co2_combination"] = seg["annual_vmt"] * seg["combination_share"] * COMBINATION_G_PER_MILE / 1e6
    seg["co2_tons_per_year"] = seg["co2_cars"] + seg["co2_single_unit"] + seg["co2_combination"]
    seg["co2_cars_only_version"] = seg["annual_vmt"] * CAR_G_PER_MILE / 1e6
    seg["co2_tons_per_mile"] = seg["co2_tons_per_year"] / seg["miles"]
    return seg


def main():
    seg = pd.read_csv(SEGMENTS, dtype={"rid": str})
    routes = sorted(seg["rid"].unique())

    raw = download_counts(routes)
    pts = clean_counts(raw)
    print(f"Count points downloaded: {len(raw):,} | with truck data (latest year each): {len(pts):,}")
    print(f"Years: {int(pts['year'].min())}-{int(pts['year'].max())} | "
          f"truck share ranges {pts['truck_total'].min():.1%} to {pts['truck_total'].max():.1%} "
          f"(median {pts['truck_total'].median():.1%})\n")

    seg = add_co2(assign_truck_shares(seg, pts))
    seg.to_csv("outputs/segment_co2_by_vehicle.csv", index=False)

    print("How each segment got its truck mix:")
    src = seg.groupby("truck_source")["miles"].agg(segments="count", miles="sum").round(1)
    print(src.to_string(), "\n")

    old, new = seg["co2_cars_only_version"].sum(), seg["co2_tons_per_year"].sum()
    truck_vmt_share = seg["truck_vmt"].sum() / seg["annual_vmt"].sum()
    truck_co2_share = (seg["co2_single_unit"].sum() + seg["co2_combination"].sum()) / new
    print(f"CO2, cars-only version:   {old:,.0f} metric tons per year")
    print(f"CO2, trucks counted:      {new:,.0f} metric tons per year  ({new / old - 1:+.1%})")
    print(f"Trucks are {truck_vmt_share:.1%} of vehicle miles but {truck_co2_share:.1%} of the CO2")
    print(f"  cars and light vehicles {seg['co2_cars'].sum():,.0f} | single-unit trucks "
          f"{seg['co2_single_unit'].sum():,.0f} | combination trucks {seg['co2_combination'].sum():,.0f}\n")

    r = (seg.groupby("rid")
            .agg(miles=("miles", "sum"), annual_vmt=("annual_vmt", "sum"), truck_vmt=("truck_vmt", "sum"),
                 co2_old=("co2_cars_only_version", "sum"), co2_tons=("co2_tons_per_year", "sum"))
            .sort_values("co2_tons", ascending=False))
    r["truck_pct_of_vmt"] = (r["truck_vmt"] / r["annual_vmt"] * 100).round(1)
    r["change_pct"] = ((r["co2_tons"] / r["co2_old"] - 1) * 100).round(1)
    r["share_of_co2"] = (r["co2_tons"] / r["co2_tons"].sum() * 100).round(1)
    r["old_share"] = (r["co2_old"] / r["co2_old"].sum() * 100).round(1)
    r.round(0).to_csv("outputs/route_co2_by_vehicle.csv")
    cols = ["miles", "truck_pct_of_vmt", "co2_tons", "change_pct", "share_of_co2", "old_share"]
    print("Top 10 routes by CO2, with trucks (old_share = cars-only version):")
    print(r[cols].head(10).round({"miles": 1, "co2_tons": 0}).to_string(), "\n")

    print("Biggest jumps once trucks are counted (freight routes):")
    print(r.sort_values("change_pct", ascending=False)[cols].head(5)
           .round({"miles": 1, "co2_tons": 0}).to_string())
    print("\nSaved: outputs/segment_co2_by_vehicle.csv, outputs/route_co2_by_vehicle.csv, "
          "outputs/truck_counts_raw.csv")


if __name__ == "__main__":
    main()
