#!/usr/bin/env python3
"""Coverage validation: region header boxes, CONUS corner coverage, and per-state presence.
State boxes are APPROXIMATE rectangles (presence test only, not a boundary test).
Usage: python3 -I validate.py OUTDIR REGION=PATH ...
"""
import sys, json, os
import osmium

OUT = sys.argv[1]
REGIONS = [a.split("=", 1) for a in sys.argv[2:]]
m = json.load(open(os.path.join(OUT, "manifest.json")))
bb = m["bbox_lat_lon"]
report = {"regions": {}, "conus_corners_covered": None, "states_missing": []}

# Header boxes of each source file
hdr_union = [999, 999, -999, -999]
for name, path in REGIONS:
    box = osmium.io.Reader(path).header().box()
    if not (box.bottom_left.valid() and box.top_right.valid()):
        report["regions"][name] = "header has no valid bounding box"
        continue
    b = box.bottom_left, box.top_right
    report["regions"][name] = {"bottomleft": [b[0].lat, b[0].lon], "topright": [b[1].lat, b[1].lon]}
    hdr_union = [min(hdr_union[0], b[0].lat), min(hdr_union[1], b[0].lon),
                 max(hdr_union[2], b[1].lat), max(hdr_union[3], b[1].lon)]
report["header_union_lat_lon"] = hdr_union

# CONUS extent corners must fall inside the union of source boxes
corners = [(24.5, -124.8), (24.5, -66.9), (49.4, -124.8), (49.4, -66.9)]
report["conus_corners_covered"] = all(
    hdr_union[0] <= la <= hdr_union[2] and hdr_union[1] <= lo <= hdr_union[3] for la, lo in corners)

# Approximate state rectangles: (min_lat, min_lon, max_lat, max_lon)
STATES = {
    "AL": (30.2, -88.5, 35.0, -84.9), "AK": (51.0, -170.0, 71.5, -129.9), "AZ": (31.3, -114.8, 37.0, -109.0),
    "AR": (33.0, -94.6, 36.5, -89.6), "CA": (32.5, -124.4, 42.0, -114.1), "CO": (37.0, -109.1, 41.0, -102.0),
    "CT": (41.0, -73.7, 42.1, -71.8), "DE": (38.4, -75.8, 39.8, -75.0), "FL": (24.5, -87.6, 31.0, -80.0),
    "GA": (30.4, -85.6, 35.0, -80.8), "HI": (18.9, -160.3, 22.3, -154.8), "ID": (42.0, -117.2, 49.0, -111.0),
    "IL": (36.9, -91.5, 42.5, -87.5), "IN": (37.8, -88.1, 41.8, -84.8), "IA": (40.4, -96.6, 43.5, -90.1),
    "KS": (37.0, -102.1, 40.0, -94.6), "KY": (36.5, -89.6, 39.1, -82.0), "LA": (29.0, -94.0, 33.0, -89.0),
    "ME": (43.1, -71.1, 47.5, -66.9), "MD": (37.9, -79.5, 39.7, -75.0), "MA": (41.2, -73.5, 42.9, -69.9),
    "MI": (41.7, -90.4, 48.3, -82.1), "MN": (43.5, -97.2, 49.4, -89.5), "MS": (30.2, -91.7, 35.0, -88.1),
    "MO": (36.0, -95.8, 40.6, -89.1), "MT": (44.4, -116.1, 49.0, -104.0), "NE": (40.0, -104.1, 43.0, -95.3),
    "NV": (35.0, -120.0, 42.0, -114.0), "NH": (42.7, -72.6, 45.3, -70.6), "NJ": (38.9, -75.6, 41.4, -73.9),
    "NM": (31.3, -109.1, 37.0, -103.0), "NY": (40.5, -79.8, 45.0, -71.8), "NC": (33.8, -84.3, 36.6, -75.5),
    "ND": (45.9, -104.1, 49.0, -96.6), "OH": (38.4, -84.8, 42.0, -80.5), "OK": (33.6, -103.0, 37.0, -94.4),
    "OR": (42.0, -124.6, 46.3, -116.5), "PA": (39.7, -80.5, 42.3, -74.7), "RI": (41.1, -71.9, 42.0, -71.1),
    "SC": (32.0, -83.4, 35.2, -78.5), "SD": (42.5, -104.1, 45.9, -96.4), "TN": (35.0, -90.3, 36.7, -81.6),
    "TX": (25.8, -106.7, 36.5, -93.5), "UT": (37.0, -114.1, 42.0, -109.0), "VT": (42.7, -73.4, 45.0, -71.5),
    "VA": (36.5, -83.7, 39.5, -75.2), "WA": (45.5, -124.8, 49.0, -116.9), "WV": (37.2, -82.6, 40.6, -77.7),
    "WI": (42.5, -92.9, 47.1, -86.8), "WY": (41.0, -111.1, 45.0, -104.1),
}
# Count per state using manifest tiles would need geometry; instead scan tile records.
import gzip, glob
hits = {s: 0 for s in STATES}
seen = set()
for f in glob.glob(os.path.join(OUT, "tiles", "v1", "*", "*.json.gz")):
    with gzip.open(f, "rt", encoding="utf-8") as g:
        for line in g:
            rec = json.loads(line)
            if rec["id"] in seen:
                continue
            seen.add(rec["id"])
            lons = [p[0] for p in rec["geom"]]; lats = [p[1] for p in rec["geom"]]
            for s, (a, b, c, d) in STATES.items():
                if a <= sum(lats)/len(lats) <= c and b <= sum(lons)/len(lons) <= d:
                    hits[s] += 1
report["state_way_counts_approx_centroid"] = hits
report["states_missing"] = [s for s, n in hits.items() if n == 0]
report["unique_ways_scanned"] = len(seen)
print(json.dumps(report, indent=1))
