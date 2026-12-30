# Map-Content Verification

This is the authoritative source for verification commands and content/locale review workflow.

Use this workflow when changing converter map-description logic or related UI description-model code.

## Core suite
- Use tests under `test/map-content/`.
- Canonical workflow and CLI details live in `doc/map-description-introspection.md`.
- Run `make test-regression` for the under-30-second offline deployment gate.
  On macOS this also tests native `/usr/bin/time -l`; if an agent sandbox blocks
  its `sysctl kern.clockrate` call, run with
  `sandbox_permissions: "require_escalated"`. The suite remains offline.
- Run `make test-regression-full` for the OSM2World output snapshot, fixture
  pipeline, tactile STL/SVG/PDF checks, and one local Chromium browser flow.
  The full command is offline after the one-time Playwright installation
  described below. In a socket-restricted agent sandbox, run this command with
  `exec_command`'s `sandbox_permissions: "require_escalated"` from the first
  invocation: its browser flow starts and connects to the local preview on
  `127.0.0.1:9000`. Use the same permission for the standalone browser smoke
  and local preview checks. The quick suite needs no socket access.
- Cached geographic inspection command (requires previously downloaded OSM):
  - `node test/map-content/run-tests.js --category average --offline --jobs 1`
- Prefer `simple`/`average` for routine checks.
- Use `complex` mainly for performance profiling.

## Blender visual regression artifacts
The quick suite's `SVG orientation` check exports asymmetric real Blender meshes
with square and offset rectangular bounds. It verifies north-up feature layers,
matching line overlays, east-west ordering, clipping bounds, physical dimensions,
and the north-east marker used by both SVG and derived PDF maps.

Run with `--with-blender` to generate geometry regression snapshots in `test/map-content/out/<category>/pipeline/`:
- `map-wireframe-flat.png`: before geometry modifications (flat source geometry).
- `map-wireframe.png`: after geometry modifications.

## Content and language checks
- `roundabout_connections.py` and its browser-model companion run in the quick
  suite. They verify split-ring identity, separation across ordinary connecting
  roads, clipping, member names, inferred approach junctions, and all five
  locales' named/unnamed roundabout counts without duplicated generic road counts
  or invented cross-roundabout street connections.
- `road_border_locations.js` is registered in the quick suite. Across all five
  locales it checks fragmented through-roads, one-crossing roads ending at a
  junction or dead end, internal same-road splits, branches, repeated source
  buckets, same-edge crossings, corner contacts, unknown termini, and the
  no-crossing fallback. Roads with multiple crossings must have only the border
  sentence for location; one-crossing roads additionally label known endpoints.
- The quick suite's `map_description_semantics.js`, `area_semantics.js`, and
  `poi_semantics.js` execute production browser selectors and formatters with
  synthetic inputs in all five locales. They cover deliberate translation
  collisions, changed wording, selected-location equivalence, route/edge order,
  length buckets, exact contact measurements, unknown data, source names,
  counts, totals, and retained filtering references. Existing area and fragmented
  route output baselines remain unchanged. Run these Node scripts individually
  when a platform prerequisite prevents the overall suite from reaching them;
  that is focused coverage, not a passing full regression gate.
- `make test-regression` includes anonymized area-group fixtures in all five
  locales: seven multi-building groups verify counts, complete member locations
  and contacts, summed coverage, and suppressed group shape/orientation. Separate
  baselines protect singleton buildings and water areas. The fixtures contain
  synthetic identity fields and no source-map references or request metadata.
- Current UI grouping for linear features is roads + non-road linear groups (`paths`, `railways`, `waterways`, `otherLinear`) plus buildings.
- For result-page filtering, check that section tri-state controls include collapsed entries, aggregate entries carry all contributing OSM references, and a filtered rerun updates tactile output and descriptions from the same post-preset OSM source without another fetch. The editor should remain open after regeneration with removed entries still visible and unticked; checking one and applying again should restore it. The quick regression suite covers stored-source reuse and upstream exclusion; the offline browser smoke covers selection, request submission, and regenerated-result navigation.
- Empty tiles are valid, including borderless multipart parts and maps produced by filtering out the last feature. The quick suite converts a featureless OSM area into a base-only STL and empty `map-content.json`. The full filter regression excludes the only road and restores it from the stored source. The quick empty-description test checks consistent category visibility and the single localized empty-map message. The browser smoke checks that message in every locale, a separate unavailable message on failed fetches, the absent filter action for an originally empty map, and restoration through the filter editor on a filtered empty map.
- If map content UI strings changed, inspect `simulated.txt` in each locale output for natural language quality.
- For railway-related changes, verify rail-rich fixtures produce railway entries in both `normal` and `only-big-roads` modes.
- For railway connectivity changes, verify railway junction/intersection narration is absent in simulated text output.
- For an explicit mode check on one rail-rich OSM source, run:
  - `node test/map-content/check-railway-modes.js --osm test/map-content/out/complex/source/map.osm --locale en`

Required for POI/type-label/i18n changes:
- Run `inspect-map-description` against `test/map-content/out/complex/pipeline/map-content.json` for `en`, `de`, `fi`, and `nl`.
- Render simulation text from resulting `mapDescriptionModel` and review POI lines in each locale.
- Treat leftover English suffixes in non-English outputs as validation failures unless the borrowed word is intentionally identical in that locale.

## 3D preview sizing

The quick suite checks initial sizing and responsive resizing at device pixel ratios
1 and 2. The canvas CSS dimensions must match its container while the drawing
buffer retains high-density resolution. Visually check the rotating map remains
inside the preview on high-density displays.

## Browser level testing

After changes affecting UI appearance, capture and visually inspect screenshots of the affected views in the local preview at `http://127.0.0.1:9000/en/`. Check layout, spacing, text wrapping, clipping, and visible keyboard focus against `doc/ui-visual-baseline.md`. Automated DOM assertions alone are insufficient. Store screenshots under `.tmp/` using `bin/tmpctl` to create artifact directories.

Playwright UI validation can be run with `bash test/e2e/run-touch-mapper-settings-regression.sh`.
The settings regression also verifies big-roads density visibility (shown only for `only-big-roads`) and value persistence across area -> map -> area navigation.


Named-road checks are registered in `make test-regression`: shared Python/JS
name fixtures, actual OSM filtering, request dispatch, and browser description
semantics. Names in any input language must qualify, regardless of UI locale.
Run `NODE_PATH=.tmp/e2e-playwright-runtime/node_modules node test/e2e/named-roads-settings.js http://127.0.0.1:9000` (using the existing Playwright runtime) against a local web build for settings,
keyboard focus, absence of the removed explanation, retention persistence, request payload, and all-locale checks.
Full conversion validation can use `generate-map-content-from-osm.py` with
`--content-mode only-named-roads --with-blender --size 17 --diameter 238 --scale 1400`.
Keep full conversions and browser tests outside the quick regression suite.

## Full offline regression setup

For macOS runtime installation, Rosetta, the Blender app launcher, compatible
Java selection, and SVG/PDF dependencies, follow
[development-setup.md](development-setup.md). The quick suite has been verified
on Apple Silicon/Rosetta; the full suite's Linux screenshot baselines still
require the matching browser/font environment described below.

The full suite uses the existing OSM2World jar, Blender 2.78, CairoSVG, Python 3.10+
for development scripts, and installed web build dependencies. Rebuild the jar
with `make osm2world` after Java changes; the harness does not rebuild it implicitly.
If the snapshot differs after a Java change, rebuild the jar before changing the
expected output.
Blender inspection remains compatible with its bundled Python 3.5.
Install Playwright and Chromium once:

```bash
python3 bin/tmpctl mkdir .tmp/e2e-playwright-runtime
npm install --prefix .tmp/e2e-playwright-runtime --no-audit --no-fund playwright@1.58.2
.tmp/e2e-playwright-runtime/node_modules/.bin/playwright install chromium
```

Subsequent `make test-regression-full` runs make no external requests and install
no dependencies. It runs the quick gate, the OSM2World output snapshot, the
fixture pipeline and assertions, `make -C web build-offline`, and the Chromium
smoke. Run the snapshot alone with `bash test/run-osm2world-regression.sh`; on
failure it keeps the generated files under `.tmp/osm2world-regression/` for
comparison. The browser stubs search,
queue submission, IP lookup, conversion polling, and generated map assets;
all other external requests are blocked. It uses real keyboard Tab/Enter/Space
events for search, settings, Create, and description expansion. The application's
own polling navigates to the result page, which must load the generated STL and
show the expected description. The preview stays running at
http://127.0.0.1:9000/en/.

The full suite also runs `python3 test/map-content/check-content-filter.py`.
It uses the production stored-source and conversion entry points to check road
removal/restoration, retained lake geometry when a shared road is excluded, and
independent exclusion/restoration of generated coastal water areas. Assertions
cover description identities, actual STL surface heights, SVG polygons, and
PDF generation. Artifacts remain in `.tmp/filter-regression/`; the browser smoke
serves its original and regenerated road artifacts, and checks that selection
controls stay disabled during regeneration and become available again on failure.
Run this converter check before running the browser smoke alone.

The three synthetic OSM inputs live in `test/map-content/fixtures/`:

| Case | Main assertions |
| --- | --- |
| `mixed` | Car road, pedestrian path, building, pond, and road/path junction; matching categories and browser sections in every locale. |
| `no-buildings` | Production OSM filtering removes the building while retaining roads, path, pond and railway; no building in metadata, SVG or Blender geometry. |
| `big-roads` | Local/service roads are pruned, a residential middle segment of a major named route survives, and water/rail remain while buildings disappear. The quick test proves that the middle segment is pruned when given an unrelated name. |

All three cases run OSM2World → clip-2d → Blender → metadata enrichment through
the existing `test/map-content` harness. Local filtering and PDF generation reuse
`process-request.py` helpers with AWS clients disabled. Requests use consistent
17 cm / 1:1400 / 238 m settings. The fourth UI mode, `only-named-roads`, retains
its existing quick regression coverage.

Geometry checks inspect evaluated world coordinates in millimetres and sample
the actual exported STL above the base surface. Expected road/path/building
reliefs are independent values of 0.82/1.5/2.9 mm (0.08 mm tolerance includes
intentional mesh fattening/base overlap). Base thickness is 0.6 mm; printed
width/height must be within 1 mm of 170 mm, allowing projection differences.
Water must have a varying surface, not just a nonempty mesh. Main and split
STLs must parse with finite coordinates; SVG must have the expected feature
layers, physical size and orientation marker. The PDF check is deliberately
limited to CairoSVG's one-page output: page size, header/trailer, and a decodable
nonempty content stream. No manifoldness or whole-file snapshots are required.

Run just the converter assertions with `python3 test/map-content/check-regression.py`.
For regeneration without assertions, use
`node test/map-content/run-tests.js --suite regression-tests.json --all --offline --with-blender --jobs 1`.
Outputs remain under ignored `test/map-content/out/regression-*`; each pipeline
includes `geometry-measurements.json` for diagnostics. Browser failures save a
screenshot under `.tmp/e2e/offline-smoke/`. Tests do not retry failed assertions.

Characterization on 2026-09-18: three consecutive runs gave identical semantic
JSON and selected geometry/SVG measurements. The mixed fixture measured relief
of approximately 0.831 mm, 1.511 mm and 2.911 mm, with a 169.57 × 169.86 mm base.
A failure probe that removed car-road relief from the STL was rejected. The
full developer command took about 9.8 seconds here; the quick gate took about
2.3 seconds. These are local test-suite timings.

## Rectangular footprints

`make test-regression-full` includes `test/map-content/check-rectangular-maps.py`
and `test/e2e/rectangular-maps.js`. See [non-square-maps.md](non-square-maps.md)
for supported inputs, compatibility, measurements and screenshot artifacts.

## Broad UI regression checks

The full suite also runs `test/e2e/ui-regression.spec.js` with pinned Playwright
1.58.2. Five reviewed screenshots compare basic settings, focused advanced
landscape settings, focused portrait settings on mobile, and 2D/3D result pages.
Missing baselines and visual differences fail; normal runs never update them.
WebGL pixels are masked, but the viewer layout is checked. All service responses
use local fixtures. See [baseline review instructions](../test/e2e/screenshots/README.md)
for artifacts, environment requirements, intentional updates and a failure probe.

These views also check visible control labels and horizontal overflow/clipped
controls. Separate behavioral checks cover reload/persistence, printing technology,
Advanced, square presets, multipart reset, and visible validation alerts. They are
focused accessibility checks, not a complete WCAG audit. The quick gate retains
its offline geometry matrix across dimensions, scales, hemispheres and independent
multipart shifts; it does not launch a browser.

## Custom print heights

The quick suite registers `print_heights.py` and `print_heights.js` for defaults,
finite-number validation without converter range limits, UI unit limits,
invalid-height failure status before OSM fetching,
epsilon omissions, enabled-branch junction classification, railway matching offsets,
CLI forwarding, telemetry/Glue
columns, rounded persistence (two decimals in mm, three in inches), and localized
result height notes with the same display precision. Reset coverage checks all
four defaults, saved settings, unit displays, and clearing invalid edits. It stays offline.
`section_height_notes.py` compares the `printHeightProfile` of each described feature with
the object names OSM2World writes to `map.obj`, and `section_height_notes.js` checks the
resulting notes in all locales, including mixed, equal, reversed, and unknown heights.

The full suite runs `python3 test/map-content/check-print-heights.py` through
OSM2World → clip-2d → Blender → enrichment. Cases cover custom and maximum
heights, independently enabled railways, zero railways, and all four categories
omitted; actual STL/Blender relief, raw omissions, final entries, water, and base
are checked. Artifacts remain under `.tmp/print-heights/`.

After building the local UI, run
`NODE_PATH=.tmp/e2e-playwright-runtime/node_modules node test/e2e/print-heights.js`
with socket permission. It checks native 0.05-inch arrow steps from converted and
typed heights, real inputs, active-unit errors, hidden/2D
settings, submitted values, restoration, all locales, and the tall-model result.
Inspect its screenshots under `.tmp/print-heights/screenshots/` for spacing,
wrapping, clipping, and visible keyboard focus. The preview must remain running.
