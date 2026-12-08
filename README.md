# RigRange

Refuel-smart GPS for RVs and large loads · John Louis Anetrella
Live: https://anetrella.com/rigrange/

## Layout
- `app/worker.js` – the live Cloudflare Worker `rigrange` (route `anetrella.com/rigrange*`). The page HTML/JS is embedded as the `HTML` string. Secrets (`EIA_KEY`, `ORS_KEY`, `TT_KEY`) are Worker secrets, never in code.
- `clearance/` – nationwide (continental US) low-clearance dataset pipeline.

## Clearance data
Served free from Cloudflare Pages project `rigrange-clearance`:
- `https://rigrange-clearance.pages.dev/manifest.json` (slim index, 5-min cache)
- `https://rigrange-clearance.pages.dev/v2/{lat}/{lon}.json` (NDJSON, 1° tiles, immutable 1-year cache; Cloudflare compresses on the wire)

Current build (2026-12-08): 56,135 ways · 664 tiles · 3.59 MB gzip / 16.75 MB raw · largest tile 140 KB.
Keys: `maxheight`, `maxheight:physical`, `maxheight:forward`, `maxheight:backward`; kept tags add `highway,name,ref,int_ref,nat_ref,destination:ref,tunnel,bridge`.
`maxheight_m` = parsed metres; `maxheight_class` = `default|none|below_default|unsigned|unparsed`.
Alaska and Hawaii excluded.

The app's low-bridge scan (`findLowClear`) fetches only tiles along the route and caches them in IndexedDB (`rr-clear`), wiped when the manifest version changes.

## Rebuild
```
bash clearance/scripts/fetch.sh                      # OSM France US regional PBFs (~13 GB, Geofabrik is blocked from the build VM)
python3 -I clearance/scripts/build_ways.py out/full us-west=raw/us-west/us-west-latest.osm.pbf us-south=raw/us-south/us-south-latest.osm.pbf us-midwest=raw/us-midwest/us-midwest-latest.osm.pbf us-northeast=raw/us-northeast/us-northeast-latest.osm.pbf   # ~8 min
python3 -I clearance/scripts/validate.py out/full <same region args>
python3 -I clearance/scripts/build_site.py out/full site v3   # bump version each rebuild
cp clearance/site/_headers site/   # edit /v2/* to the new version
npx wrangler pages deploy site --project-name rigrange-clearance --branch main
```
Then nothing in the app changes: it reads `path` from the manifest.

## Fuel prices
No free per-station price feed exists. Trip and stop costs use the EIA weekly US average (via the Worker's `/rigrange/api/eia/` proxy) unless the user enters a price. Google Places pricing runs only when a real Google key (`AIza…`) is set.
