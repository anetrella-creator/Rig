#!/usr/bin/env python3
"""Post-filter an existing build to the continental US and rewrite manifest.
Usage: python3 -I filter_conus.py SRC_OUTDIR DST_OUTDIR"""
import sys, os, json, gzip, glob, hashlib, time, collections
SRC, DST = sys.argv[1], sys.argv[2]
C = {"min_lat": 24.3, "max_lat": 49.5, "min_lon": -125.0, "max_lon": -66.9}
src_m = json.load(open(os.path.join(SRC, "manifest.json")))
out_tiles = os.path.join(DST, "tiles", "v1")
stats = collections.Counter(); key_counts = collections.Counter(); parsed = collections.Counter()
region_counts = collections.Counter(); tiles = []
kept_ids = set()
for f in sorted(glob.glob(os.path.join(SRC, "tiles", "v1", "*", "*.json.gz"))):
    la = int(os.path.basename(os.path.dirname(f))); lo = int(os.path.basename(f).split(".")[0])
    if not (la + 1 > C["min_lat"] and la < C["max_lat"] and lo + 1 > C["min_lon"] and lo < C["max_lon"]):
        stats["tiles_outside_conus_dropped"] += 1
        continue
    recs = []
    with gzip.open(f, "rt", encoding="utf-8") as g:
        for line in g:
            r = json.loads(line)
            lats = [p[1] for p in r["geom"]]; lons = [p[0] for p in r["geom"]]
            clat = (min(lats) + max(lats)) / 2; clon = (min(lons) + max(lons)) / 2
            if not (C["min_lat"] <= clat <= C["max_lat"] and C["min_lon"] <= clon <= C["max_lon"]):
                stats["records_excluded_outside_conus"] += 1
                continue
            recs.append(line)
            if r["id"] not in kept_ids:
                kept_ids.add(r["id"])
                region_counts[r["src"]] += 1
                for k in r["tags"]:
                    if k in ("maxheight", "maxheight:physical", "maxheight:forward", "maxheight:backward"):
                        key_counts[k] += 1
                for k in r["maxheight_m"]:
                    parsed[k] += 1
    if not recs:
        continue
    os.makedirs(os.path.join(out_tiles, str(la)), exist_ok=True)
    dst = os.path.join(out_tiles, str(la), f"{lo}.json.gz")
    with gzip.open(dst, "wt", encoding="utf-8", compresslevel=9) as w:
        w.writelines(recs)
    with open(dst, "rb") as h:
        digest = hashlib.sha256(h.read()).hexdigest()
    tiles.append({"path": f"v1/{la}/{lo}.json.gz", "lat": la, "lon": lo, "ways": len(recs),
                  "bytes": os.path.getsize(dst), "sha256": digest})
m = dict(src_m)
m.update({"generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
          "coverage": "continental US only (Alaska and Hawaii excluded); centroid inside lat 24.3-49.5, lon -125.0 to -66.9",
          "per_region_ways": dict(region_counts), "maxheight_key_counts": dict(key_counts.most_common()),
          "parsed_height_counts": dict(parsed), "stats": dict(stats) | {"unique_ways_kept": len(kept_ids)},
          "tiles": tiles})
json.dump(m, open(os.path.join(DST, "manifest.json"), "w"), indent=1)
print(json.dumps({"unique_ways": len(kept_ids), "tiles": len(tiles), "stats": dict(stats),
                  "compressed_bytes": sum(t["bytes"] for t in tiles)}))
