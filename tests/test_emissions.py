"""Tests for the emissions rules. No internet needed: every test uses small
made-up tables where we already know the right answer.

Run from the project folder with:  pytest -v
"""
import numpy as np
import pandas as pd
import pytest

from trucks_co2 import (CAR_G_PER_MILE, COMBINATION_G_PER_MILE,
                        SINGLE_UNIT_G_PER_MILE, add_co2, assign_truck_shares,
                        clean_counts)
from no2_monitors import meters_between, traffic_near


def counts(**cols):
    """A small table of count points; defaults fill whatever a test leaves out."""
    n = len(next(iter(cols.values())))
    base = {"rid": ["005"] * n, "arm": [1.0] * n, "year": [2025] * n,
            "single": [5.0] * n, "double": [10.0] * n, "triple": [1.0] * n}
    base.update(cols)
    return pd.DataFrame(base)


# ---------- clean_counts: turning raw WSDOT counts into usable shares ----------

def test_percents_become_fractions():
    out = clean_counts(counts(single=[5.0], double=[10.0], triple=[1.0]))
    assert out["single"].iloc[0] == pytest.approx(0.05)
    assert out["combination"].iloc[0] == pytest.approx(0.11)   # doubles + triples


def test_values_already_fractions_are_not_divided_again():
    out = clean_counts(counts(single=[0.05], double=[0.10], triple=[0.01]))
    assert out["single"].iloc[0] == pytest.approx(0.05)


def test_latest_year_wins_at_the_same_spot():
    out = clean_counts(counts(year=[2022, 2025], single=[4.0, 6.0]))
    assert len(out) == 1
    assert out["single"].iloc[0] == pytest.approx(0.06)


def test_newer_year_with_no_truck_data_does_not_erase_older_data():
    out = clean_counts(counts(year=[2022, 2025], single=[4.0, np.nan],
                              double=[10.0, np.nan], triple=[1.0, np.nan]))
    assert len(out) == 1
    assert out["year"].iloc[0] == 2022


def test_impossible_truck_share_is_dropped():
    out = clean_counts(counts(arm=[1.0, 2.0], single=[5.0, 60.0], double=[10.0, 50.0]))
    assert list(out["arm"]) == [1.0]


# ---------- assign_truck_shares: matching count points to segments ----------

SEG = pd.DataFrame({"rid": ["005", "005", "005", "090"],
                    "begin": [0.0, 10.0, 50.0, 0.0], "end": [10.0, 20.0, 60.0, 10.0],
                    "miles": [10.0, 10.0, 10.0, 10.0], "aadt": [1000] * 4})
PTS = pd.DataFrame({"rid": ["005", "005"], "arm": [5.0, 22.0],
                    "single": [0.04, 0.08], "combination": [0.10, 0.20]})


def test_count_on_the_segment_is_used():
    out = assign_truck_shares(SEG, PTS)
    assert out["truck_source"].iloc[0] == "count on segment"
    assert out["single_unit_share"].iloc[0] == pytest.approx(0.04)


def test_nearest_count_within_the_limit_is_used():
    # Segment 10-20 (midpoint 15) has no count on it. ARM 22 is 7 miles away, ARM 5 is 10.
    out = assign_truck_shares(SEG, PTS, max_gap=8.0)
    assert out["truck_source"].iloc[1] == "nearest count on route"
    assert out["single_unit_share"].iloc[1] == pytest.approx(0.08)


def test_count_too_far_away_falls_back_to_route_median():
    out = assign_truck_shares(SEG, PTS, max_gap=5.0)    # segment 50-60: nearest is 33 mi away
    assert out["truck_source"].iloc[2].startswith("route median")
    assert out["single_unit_share"].iloc[2] == pytest.approx(0.06)


def test_route_with_no_counts_uses_statewide_median():
    out = assign_truck_shares(SEG, PTS)
    assert out["truck_source"].iloc[3].startswith("statewide median")


def test_shares_add_up_to_one():
    out = assign_truck_shares(SEG, PTS)
    total = out["car_share"] + out["single_unit_share"] + out["combination_share"]
    assert np.allclose(total, 1.0)


# ---------- add_co2: the emissions math ----------

def one_segment(single, combo, aadt=1000, miles=2.0):
    return pd.DataFrame({"aadt": [aadt], "miles": [miles], "single_unit_share": [single],
                         "combination_share": [combo], "car_share": [1 - single - combo]})


def test_all_cars_matches_the_cars_only_version():
    out = add_co2(one_segment(0.0, 0.0))
    assert out["co2_tons_per_year"].iloc[0] == pytest.approx(out["co2_cars_only_version"].iloc[0])


def test_co2_matches_a_hand_calculation():
    out = add_co2(one_segment(0.10, 0.20))
    vmt = 1000 * 2.0 * 365
    expected = vmt * (0.70 * CAR_G_PER_MILE + 0.10 * SINGLE_UNIT_G_PER_MILE
                      + 0.20 * COMBINATION_G_PER_MILE) / 1e6
    assert out["co2_tons_per_year"].iloc[0] == pytest.approx(expected)


def test_trucks_raise_co2():
    cars = add_co2(one_segment(0.0, 0.0))["co2_tons_per_year"].iloc[0]
    trucks = add_co2(one_segment(0.05, 0.10))["co2_tons_per_year"].iloc[0]
    assert trucks > cars


# ---------- NO2 monitors: distance and nearby traffic ----------

def test_one_degree_of_latitude_is_about_111_km():
    assert meters_between(-122.0, 47.0, -122.0, 48.0) == pytest.approx(111_195, rel=1e-3)


NO2_SEG = pd.DataFrame({"rid": ["005", "405"], "begin": [0.0, 0.0], "end": [10.0, 10.0],
                        "aadt": [200000, 100000],
                        "single_unit_share": [0.04, 0.02], "combination_share": [0.06, 0.03]})
MON = {"lon": -122.0, "lat": 47.0}


def pt(rid, arm, north_m):
    """A highway point a given number of meters north of the monitor."""
    return {"rid": rid, "arm": arm, "lon": -122.0, "lat": 47.0 + north_m / 111_195}


def test_ramps_are_not_counted_as_the_nearest_highway():
    pts = pd.DataFrame([pt("005Q1", 5.0, 10), pt("005", 5.0, 200)])
    out = traffic_near(MON, pts, NO2_SEG)
    assert out["nearest_route"] == "005"
    assert out["nearest_highway_m"] == pytest.approx(200, abs=2)


def test_two_nearby_highways_add_their_traffic():
    pts = pd.DataFrame([pt("005", 5.0, 100), pt("005", 5.01, 110), pt("405", 2.0, 300)])
    out = traffic_near(MON, pts, NO2_SEG)
    assert out["aadt_within_500m"] == 300000      # each route counted once
    assert out["truck_aadt_within_500m"] == pytest.approx(200000 * 0.10 + 100000 * 0.05)


def test_traffic_beyond_500_m_is_ignored():
    pts = pd.DataFrame([pt("005", 5.0, 800)])
    out = traffic_near(MON, pts, NO2_SEG)
    assert out["aadt_within_500m"] == 0
    assert out["nearest_highway_m"] == pytest.approx(800, abs=2)


def test_a_route_counts_once_using_its_busiest_segment():
    # I-5 passes the monitor on two segments with different traffic.
    seg = pd.concat([NO2_SEG, pd.DataFrame({"rid": ["005"], "begin": [10.0], "end": [20.0],
                                            "aadt": [150000], "single_unit_share": [0.04],
                                            "combination_share": [0.06]})], ignore_index=True)
    pts = pd.DataFrame([pt("005", 5.0, 100), pt("005", 15.0, 120)])
    out = traffic_near(MON, pts, seg)
    assert out["aadt_within_500m"] == 200000      # not 150,000 (last seen) or 350,000 (both)
