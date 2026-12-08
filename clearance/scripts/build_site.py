#!/usr/bin/env python3
"""Turn a build (out/conus or out/full) into the Pages site: plain NDJSON tiles + slim manifest.
Usage: python3 -I build_site.py BUILD_DIR SITE_DIR VERSION   (e.g. out/full2 site v2)"""
import sys, os, json, gzip
src, site, ver = sys.argv[1], sys.argv[2], sys.argv[3]
m = json.load(open(os.path.join(src, "manifest.json")))
tiles = []
for t in m["tiles"]:
    la, lo = t["lat"], t["lon"]
    os.makedirs(os.path.join(site, ver, str(la)), exist_ok=True)
    data = gzip.open(os.path.join(src, "tiles", t["path"])).read()
    open(os.path.join(site, ver, str(la), f"{lo}.json"), "wb").write(data)
    tiles.append([la, lo, t["ways"]])
slim = {"version": ver, "generated_utc": m["generated_utc"], "coverage": m.get("coverage", ""),
        "path": ver + "/{lat}/{lon}.json",
        "format": "NDJSON, one way per line: {id,tags,maxheight_m,maxheight_class?,incomplete?,geom:[[lon,lat],...]}",
        "grid": "1 degree, floor(lat)/floor(lon); a way appears in every tile its bbox touches",
        "ways": m["stats"]["ways_written"], "tiles": tiles}
json.dump(slim, open(os.path.join(site, "manifest.json"), "w"), separators=(",", ":"))
full = dict(m); full["tiles"] = [dict(t, path=f"{ver}/{t['lat']}/{t['lon']}.json") for t in m["tiles"]]
json.dump(full, open(os.path.join(site, "manifest-full.json"), "w"), separators=(",", ":"))
print("tiles", len(tiles), "manifest bytes", os.path.getsize(os.path.join(site, "manifest.json")))
