"""Lesson 3: does the air near busy highways measure more NO2?

Our CO2 numbers are estimates. Nitrogen dioxide (NO2) is different: EPA
monitors actually MEASURE it, and most NO2 in cities comes from vehicle
exhaust, especially diesel trucks. So it's a way to check our traffic
picture against the real air.

  1. Download EPA's yearly summary for every monitor in the US (AirData
     pre-generated file) and keep Washington's NO2 monitors.
     Value used: the annual average NO2 in parts per billion (ppb).
  2. For each monitor, ask WSDOT's route points layer which highway points
     are within 1 km. That gives distance to the nearest state highway, and
     (through the milepost) the traffic on it from our segments.
  3. Compare: do monitors near heavy traffic read higher?

A careful analyst's note: Washington only has a handful of NO2 monitors, so
this is a reality check, not proof. Weather, industry, ports and the
monitor's height all matter too.

Run it in your wa-highway-emissions folder. Needs pandas, numpy, requests.
"""
import io
import os

import numpy as np
import pandas as pd
import requests

SEGMENTS = "outputs/segment_co2_by_vehicle.csv"   # from Lesson 2
AIRDATA = "https://aqs.epa.gov/aqsweb/airdata/annual_conc_by_monitor_{year}.zip"
YEARS_TO_TRY = [2025, 2024, 2023]                 # newest complete year wins
ROUTE_POINTS = ("https://data.wsdot.wa.gov/arcgis/rest/services/Shared/"
                "AllStateRoutePoints/FeatureServer/0/query")
SEARCH_M = 1000    # look for highway points within 1 km of each monitor
NEAR_M = 500       # traffic within 500 m counts as "near the monitor"
NO2_CODE = 42602   # EPA's parameter code for nitrogen dioxide


def download_no2():
    """Washington NO2 monitors: one row per site, annual mean in ppb."""
    os.makedirs("data", exist_ok=True)
    for year in YEARS_TO_TRY:
        path = f"data/annual_conc_by_monitor_{year}.zip"
        if not os.path.exists(path):
            r = requests.get(AIRDATA.format(year=year), timeout=600)
            if r.status_code != 200:
                print(f"No {year} file yet (HTTP {r.status_code}), trying the year before.")
                continue
            with open(path, "wb") as f:
                f.write(r.content)
        df = pd.read_csv(path, compression="zip", low_memory=False)
        wa = df[(df["State Name"] == "Washington") & (df["Parameter Code"] == NO2_CODE)]
        annual = wa[wa["Pollutant Standard"].astype(str).str.contains("Annual", na=False)]
        if annual.empty:
            annual = wa[wa["Sample Duration"].astype(str).str.upper().str.contains("1 HOUR", na=False)]
        if annual.empty:
            print(f"{year}: no Washington NO2 rows, trying the year before.")
            continue
        sites = (annual.groupby(["State Code", "County Code", "Site Num"])
                       .agg(site=("Local Site Name", "first"), city=("City Name", "first"),
                            lat=("Latitude", "first"), lon=("Longitude", "first"),
                            no2_ppb=("Arithmetic Mean", "mean"),
                            complete=("Completeness Indicator", "first"))
                       .reset_index())
        sites["year"] = year
        return sites
    raise SystemExit("Could not get an EPA annual file for any year tried.")


def highway_points_near(lon, lat, radius_m=SEARCH_M):
    """WSDOT route points (route, ARM, lon/lat) within radius_m of a spot."""
    page = requests.get(ROUTE_POINTS, params={
        "geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "inSR": 4326,
        "spatialRel": "esriSpatialRelIntersects", "distance": radius_m,
        "units": "esriSRUnit_Meter", "outFields": "RouteID,ARM,Longitude,Latitude",
        "returnGeometry": "false", "f": "json",
    }, timeout=120).json()
    if "error" in page:
        raise SystemExit(f"WSDOT returned an error: {page['error']}")
    pts = pd.DataFrame([f["attributes"] for f in page.get("features", [])])
    if pts.empty:
        return pd.DataFrame(columns=["rid", "arm", "lon", "lat"])
    return pts.rename(columns={"RouteID": "rid", "ARM": "arm",
                               "Longitude": "lon", "Latitude": "lat"})


def meters_between(lon1, lat1, lon2, lat2):
    """Great-circle (haversine) distance in meters."""
    lon1, lat1, lon2, lat2 = map(np.radians, (lon1, lat1, lon2, lat2))
    a = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2)
    return 6_371_000 * 2 * np.arcsin(np.sqrt(a))


def traffic_near(mon, pts, seg, near_m=NEAR_M):
    """Nearest highway distance, and traffic on state highways within near_m.

    pts: route points near this monitor. Each point is matched to the segment
    whose begin-end mileposts contain its ARM (a point-to-line event match).
    If two routes pass nearby (say I-5 and I-405), their traffic is added:
    the busiest segment of each route counts once.
    """
    out = {"nearest_highway_m": np.nan, "nearest_route": None,
           "aadt_within_500m": 0, "truck_aadt_within_500m": 0.0}
    if pts.empty:
        return out
    pts = pts.copy()
    pts["rid"] = pts["rid"].astype(str).str.strip()
    pts["dist_m"] = meters_between(mon["lon"], mon["lat"], pts["lon"], pts["lat"])
    # Route IDs longer than 3 characters (like 005Q116478) are ramps and
    # collector roads. Measure distance to the main highway only.
    main = pts[pts["rid"].str.len() == 3]
    if not main.empty:
        nearest = main.loc[main["dist_m"].idxmin()]
        out["nearest_highway_m"] = round(float(nearest["dist_m"]))
        out["nearest_route"] = nearest["rid"]

    close = pts[pts["dist_m"] <= near_m]
    best = {}
    for p in close.itertuples():
        s = seg[(seg["rid"] == p.rid) & (seg["begin"] <= p.arm) & (seg["end"] >= p.arm)]
        if s.empty:
            continue                       # a route or ramp outside our 31 routes
        s = s.iloc[0]
        trucks = s["aadt"] * (s["single_unit_share"] + s["combination_share"])
        if p.rid not in best or s["aadt"] > best[p.rid][0]:
            best[p.rid] = (s["aadt"], trucks)
    out["aadt_within_500m"] = int(sum(v[0] for v in best.values()))
    out["truck_aadt_within_500m"] = round(sum(v[1] for v in best.values()))
    return out


def main():
    seg = pd.read_csv(SEGMENTS, dtype={"rid": str})
    mons = download_no2()
    print(f"EPA year: {mons['year'].iloc[0]} | Washington NO2 monitors: {len(mons)}\n")

    rows = []
    for m in mons.itertuples():
        pts = highway_points_near(m.lon, m.lat)
        rows.append(traffic_near({"lon": m.lon, "lat": m.lat}, pts, seg))
    mons = pd.concat([mons, pd.DataFrame(rows)], axis=1)
    mons.to_csv("outputs/no2_monitors_traffic.csv", index=False)

    cols = ["site", "city", "no2_ppb", "nearest_route", "nearest_highway_m",
            "aadt_within_500m", "truck_aadt_within_500m"]
    print("Monitors, highest NO2 first:")
    print(mons.sort_values("no2_ppb", ascending=False)[cols]
              .round({"no2_ppb": 1}).to_string(index=False), "\n")

    near = mons["aadt_within_500m"] > 0
    if near.any() and (~near).any():
        print(f"Average NO2 with a state highway within {NEAR_M} m: "
              f"{mons.loc[near, 'no2_ppb'].mean():.1f} ppb ({near.sum()} monitors)")
        print(f"Average NO2 without:                          "
              f"{mons.loc[~near, 'no2_ppb'].mean():.1f} ppb ({(~near).sum()} monitors)")
    if len(mons) >= 4:
        # Spearman rank correlation = ordinary correlation of the ranks.
        # Done by hand so we don't need the scipy package.
        no2_rank = mons["no2_ppb"].rank()
        rho = no2_rank.corr(mons["aadt_within_500m"].rank())
        rho_t = no2_rank.corr(mons["truck_aadt_within_500m"].rank())
        print(f"\nRank correlation of NO2 with nearby traffic: {rho:+.2f} "
              f"| with nearby trucks: {rho_t:+.2f}")
        print("(+1 = more traffic always means more NO2, 0 = no pattern. "
              f"Only {len(mons)} monitors, so treat this as a hint, not proof.)")
    print("\nSaved: outputs/no2_monitors_traffic.csv")


if __name__ == "__main__":
    main()
