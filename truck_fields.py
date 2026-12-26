"""Lesson 2, step 1: find out which truck fields WSDOT's traffic layer has.

Before writing the truck math, we look at what the data actually contains,
so we don't guess field names. This prints every field in the Traffic
Sections layer, then one sample I-5 record, with the truck-related ones
marked.
"""
import requests

URL = ("https://data.wsdot.wa.gov/arcgis/rest/services/Shared/"
       "TrafficData/FeatureServer/1")
WORDS = ("truck", "trk", "pct", "percent", "single", "double", "triple",
         "combo", "combination", "unit", "class", "fhwa", "aadt")

info = requests.get(URL, params={"f": "json"}, timeout=60).json()
print("Layer:", info.get("name"))
print()
print("Fields (* = looks truck-related):")
for f in info.get("fields", []):
    text = (f["name"] + " " + (f.get("alias") or "")).lower()
    mark = "*" if any(w in text for w in WORDS) else " "
    print(f" {mark} {f['name']:<40} {f.get('alias', ''):<45} {f['type']}")

sample = requests.get(URL + "/query", params={
    "where": "RouteIdentifier='005'",
    "outFields": "*",
    "returnGeometry": "false",
    "resultRecordCount": 1,
    "f": "json",
}, timeout=60).json()

print()
print("One sample I-5 record:")
feats = sample.get("features", [])
if feats:
    for k, v in feats[0]["attributes"].items():
        print(f"   {k:<40} {v}")
else:
    print("   (no records came back)", sample)
