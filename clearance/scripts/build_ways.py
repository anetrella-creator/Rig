#!/usr/bin/env python3
"""
RigRange nationwide low-clearance extractor.

Usage (run with -I, input PBFs are untrusted data):
  python3 -I build_ways.py OUTDIR us-west=/path/us-west.osm.pbf us-south=/path/... ...

Selects EVERY way carrying any key starting with 'maxheight' (maxheight,
maxheight:physical, maxheight:forward/backward/lanes, maxheight:conditional, ...),
keeps all of its tags (road identification: highway, ref, name, ...), rebuilds the
complete geometry from node coordinates, parses heights to metres where possible,
and writes gzipped 1x1-degree tiles plus a manifest.

Pass 1: stream ways from each region -> ways.jsonl, collect referenced node ids.
Pass 2: stream nodes from each region -> coordinates for referenced nodes only.
Pass 3: join, geometry, tile, gzip, manifest.
"""
import sys, os, json, re, gzip, hashlib, math, time, collections
import numpy as np
import osmium

CLEARANCE_KEYS = {"maxheight", "maxheight:physical", "maxheight:forward", "maxheight:backward"}
ROAD_ID_KEYS = {"highway", "name", "ref", "int_ref", "nat_ref", "destination:ref", "tunnel", "bridge"}
KEEP_KEYS = CLEARANCE_KEYS | ROAD_ID_KEYS
# Continental US only (Alaska and Hawaii excluded). Way kept if its centroid lies inside this box.
CONUS = {"min_lat": 24.3, "max_lat": 49.5, "min_lon": -125.0, "max_lon": -66.9}
OUT = sys.argv[1]
REGIONS = [a.split("=", 1) for a in sys.argv[2:]]
os.makedirs(OUT, exist_ok=True)
WAYS = os.path.join(OUT, "ways.jsonl")
TILE_TMP = os.path.join(OUT, "tiles_tmp")
TILE_OUT = os.path.join(OUT, "tiles")
t0 = time.time()

def log(*a):
    print(f"[{time.time()-t0:7.0f}s]", *a, flush=True)

# ---------- height parsing ----------
FT_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*(?:ft|feet|foot|')\s*(?:(\d+(?:\.\d+)?)\s*(?:in|inch|inches|\")?)?$")
IN_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*(?:in|inch|inches|\")$")
M_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*(?:m|meter|meters|metre|metres)?$")
KEYWORDS = {"default": "default", "none": "none", "below_default": "below_default",
            "no_sign": "unsigned", "unsigned": "unsigned", "no_indications": "unsigned"}

def _one(s):
    m = FT_RE.match(s)
    if m:
        return round((float(m.group(1)) + float(m.group(2) or 0) / 12.0) * 0.3048, 3)
    m = IN_RE.match(s)
    if m:
        return round(float(m.group(1)) * 0.0254, 3)
    m = M_RE.match(s)
    if m:
        return round(float(m.group(1)), 3)
    return None

def parse_height(raw):
    """Returns (metres or None, class or None). Multi-values: most restrictive (minimum)."""
    s = raw.strip().lower().replace(",", ".")
    s = s.replace("’", "'").replace("‘", "'").replace("”", '"').replace("“", '"').replace("''", '"')
    s = re.sub(r"\s+", " ", s)
    if s in KEYWORDS:
        return None, KEYWORDS[s]
    vals = [v for v in (_one(p.strip()) for p in s.split(";")) if v is not None]
    if vals:
        return min(vals), None
    return None, "unparsed"
# ---------- pass 1: ways ----------
seen = set()
noderefs = set()
per_region = collections.Counter()
key_counts = collections.Counter()
with open(WAYS, "w", encoding="utf-8") as wf:
    for region, path in REGIONS:
        log("pass1 ways", region)
        for w in osmium.FileProcessor(path, osmium.osm.WAY).with_filter(osmium.filter.KeyFilter(*CLEARANCE_KEYS)):
            tags = {t.k: t.v for t in w.tags}
            mh_keys = [k for k in tags if k in CLEARANCE_KEYS]
            if not mh_keys:
                continue
            if w.id in seen:          # same way present in overlapping regions
                continue
            seen.add(w.id)
            refs = [nd.ref for nd in w.nodes]
            noderefs.update(refs)
            per_region[region] += 1
            for k in mh_keys:
                key_counts[k] += 1
            tags = {k: v for k, v in tags.items() if k in KEEP_KEYS}
            wf.write(json.dumps({"id": w.id, "src": region, "tags": tags, "refs": refs},
                                ensure_ascii=False) + "\n")
log("unique maxheight ways:", len(seen), "distinct referenced nodes:", len(noderefs))
np.save(os.path.join(OUT, "noderefs.npy"), np.fromiter(noderefs, dtype=np.int64, count=len(noderefs)))

# ---------- pass 2: node coordinates ----------
ids_buf, lon_buf, lat_buf = [], [], []
for region, path in REGIONS:  # coordinates are converted to 1e-7 integers
    log("pass2 nodes", region)
    for n in osmium.FileProcessor(path, osmium.osm.NODE).with_filter(osmium.filter.IdFilter(noderefs)):
        if n.location.valid():
            ids_buf.append(n.id); lon_buf.append(int(round(n.location.lon * 1e7))); lat_buf.append(int(round(n.location.lat * 1e7)))
noderefs = None
ids = np.array(ids_buf, dtype=np.int64); lon = np.array(lon_buf, dtype=np.int32); lat = np.array(lat_buf, dtype=np.int32)
ids_buf = lon_buf = lat_buf = None
order = np.argsort(ids, kind="stable")
ids, lon, lat = ids[order], lon[order], lat[order]
# keep one entry per id
uniq = np.concatenate(([True], ids[1:] != ids[:-1]))
ids, lon, lat = ids[uniq], lon[uniq], lat[uniq]
log("node coordinates resolved:", len(ids))

# ---------- pass 3: geometry + tiles ----------
os.makedirs(TILE_TMP, exist_ok=True)
for la_k in range(-90, 91):
    pass
tile_counts = collections.Counter()
tile_buf = collections.defaultdict(list)
stats = collections.Counter()
parsed_counts = collections.Counter()
bbox_all = [999.0, 999.0, -999.0, -999.0]

def tile_keys(minlat, minlon, maxlat, maxlon):
    for la in range(math.floor(minlat), math.floor(maxlat) + 1):
        for lo in range(math.floor(minlon), math.floor(maxlon) + 1):
            yield la, lo

with open(WAYS, encoding="utf-8") as rf:
    for line in rf:
        rec = json.loads(line)
        refs = np.array(rec["refs"], dtype=np.int64)
        if refs.size == 0:
            stats["no_refs"] += 1
            continue
        pos = np.searchsorted(ids, refs)
        pos_c = np.clip(pos, 0, len(ids) - 1)
        found = ids[pos_c] == refs
        ll = lon[pos_c[found]] / 1e7
        la = lat[pos_c[found]] / 1e7
        if ll.size < 2:
            stats["unresolved_way_dropped"] += 1
            continue
        incomplete = bool((~found).any())
        if incomplete:
            stats["incomplete_geometry"] += 1
        geom = [[round(float(x), 6), round(float(y), 6)] for x, y in zip(ll, la)]
        minlat, maxlat = float(la.min()), float(la.max())
        minlon, maxlon = float(ll.min()), float(ll.max())
        clat, clon = (minlat + maxlat) / 2, (minlon + maxlon) / 2
        if not (CONUS["min_lat"] <= clat <= CONUS["max_lat"] and CONUS["min_lon"] <= clon <= CONUS["max_lon"]):
            stats["excluded_outside_conus"] += 1
            continue
        bbox_all = [min(bbox_all[0], minlat), min(bbox_all[1], minlon),
                    max(bbox_all[2], maxlat), max(bbox_all[3], maxlon)]
        tags = rec["tags"]
        heights, classes = {}, {}
        for k, v in tags.items():
            if k in CLEARANCE_KEYS:
                h, cls = parse_height(v)
                if h is not None:
                    heights[k] = h; parsed_counts[k] += 1
                else:
                    classes[k] = cls; parsed_counts[f"{k}={cls}"] += 1
        out = {"id": f"w{rec['id']}", "tags": tags, "maxheight_m": heights, "geom": geom}
        if classes:
            out["maxheight_class"] = classes
        if incomplete:
            out["incomplete"] = True
        line_out = json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n"
        for la_k, lo_k in tile_keys(minlat, minlon, maxlat, maxlon):
            name = os.path.join(str(la_k), f"{lo_k}.jsonl")
            tile_buf[(la_k, lo_k)].append(line_out)
            tile_counts[(la_k, lo_k)] += 1
        stats["ways_written"] += 1

log("pass3 done; compressing tiles")
os.makedirs(TILE_OUT, exist_ok=True)
manifest = {"generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "source": "OSM France US regional extracts (us-west, us-south, us-midwest, us-northeast), see sources.txt",
            "selection": "ways with maxheight, maxheight:physical, maxheight:forward or maxheight:backward; tags kept = those four plus highway,name,ref,int_ref,nat_ref,destination:ref,tunnel,bridge",
            "coverage": "continental US only (Alaska and Hawaii excluded); centroid inside lat 24.3-49.5, lon -125.0 to -66.9",
            "tile_grid": "1 degree; path v1/{floor(lat)}/{floor(lon)}.json.gz (gzip NDJSON); a way is listed in every tile its bbox touches",
            "record": "{id,src,tags,maxheight_m,incomplete,geom:[[lon,lat],...]}",
            "per_region_ways": dict(per_region), "maxheight_key_counts": dict(key_counts.most_common()),
            "parsed_height_counts": dict(parsed_counts), "stats": dict(stats),
            "bbox_lat_lon": {"min_lat": bbox_all[0], "min_lon": bbox_all[1], "max_lat": bbox_all[2], "max_lon": bbox_all[3]},
            "tiles": []}
for (la_k, lo_k), n in sorted(tile_counts.items()):
    dst_dir = os.path.join(TILE_OUT, "v1", str(la_k)); os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, f"{lo_k}.json.gz")
    with gzip.open(dst, "wt", encoding="utf-8", compresslevel=9) as fo:
        fo.writelines(tile_buf.pop((la_k, lo_k)))
    with open(dst, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    manifest["tiles"].append({"path": f"v1/{la_k}/{lo_k}.json.gz", "lat": la_k, "lon": lo_k,
                              "ways": n, "bytes": os.path.getsize(dst), "sha256": digest})
import shutil; shutil.rmtree(TILE_TMP, ignore_errors=True)
with open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8") as f:
    json.dump(manifest, f, indent=1)
log("DONE tiles:", len(manifest["tiles"]), "ways:", stats["ways_written"],
    "incomplete:", stats["incomplete_geometry"], "dropped:", stats["unresolved_way_dropped"])
