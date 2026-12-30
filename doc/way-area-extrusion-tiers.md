# Way/Area Extrusion Tiers (Low / High / Building)

This is the authoritative source for tactile extrusion tier constants and mappings.

This document records how way/area features are rendered into tactile height tiers in the Blender conversion step.

It is derived from:

- `converter/obj-to-tactile.py` (actual `bpy.ops.mesh.extrude_region_move` usage and heights)
- `OSM2World/src/org/osm2world/core/target/obj/ObjTarget.java` (how `::pedestrian` suffix is assigned)
- `OSM2World/src/org/osm2world/core/map_data/object_info/TouchMapperCategory.java` (category naming)
- `converter/map_desc/map-description-classifications.json` (user-facing way/area subtype names)

## Tier Definitions

- `low`: raised/depressed with the lower relief values
- `high`: raised with the higher non-building relief values
- `building`: dedicated building extrusion height

Default feature heights in `converter/print_heights.py` and water constants in
`converter/tactile_constants.py`:

- `ROAD_HEIGHT_CAR_MM = 0.82`
- `ROAD_HEIGHT_PEDESTRIAN_MM = 1.5`
- `BUILDING_HEIGHT_MM = 2.9`
- Railway default: `0.81` mm
- `WATERWAY_DEPTH_MM = 0.55`
- `WATER_AREA_DEPTH_MM = 1.5` (wave pattern height target)

## Source-of-Truth Mapping by OBJ Category

These are the categories/prefixes actually handled in `process_objects(...)`.

| OBJ category/prefix | Way/Area kind | Tier | How it is extruded |
|---|---|---|---|
| `Road*` with no `::pedestrian` suffix | way/area | `low` | `raise_ob(..., heights['roads'] * mm_to_units)` |
| `Road*::pedestrian` | way/area | `high` | `raise_ob(..., heights['paths'] * mm_to_units)` |
| `Rail*` | way | `low` | `do_ways(..., heights['railways'] * mm_to_units)` |
| `Waterway*` or `River*` | way | `low` (depressed) | `raise_ob(..., WATERWAY_DEPTH_MM * mm_to_units)` |
| `Water*` or `AreaFountain*` | area | `high` | `water_wave_pattern(..., WATER_AREA_DEPTH_MM * mm_to_units, ...)` after remesh prep extrusion |
| `Building*` | area | `building` | `extrude_building(..., heights['buildings'] * mm_to_units)` |

Notes:

- `BuildingEntrance*` is deleted before extrusion and is not rendered as its own tactile tier.
- `low` and `high` describe default tiers; custom heights may be equal or reversed.
- Junction classification counts enabled branches so omitted paths cannot suppress an enabled road junction.
- Unknown/unhandled object prefixes are not sent through `raise_ob(...)` / `extrude_building(...)`; they remain un-extruded by this stage.

## Map Page Height Note Mapping

Map page section notes are shown directly below each section heading. Notes of
`roads`, `paths`, `railways`, `otherLinear`, and `buildings` come from the features
listed in the section, not from the section or subclass name. The converter records
the extrusion profile of each linear feature and building, except water, as
`printHeightProfile`:

| `printHeightProfile` | OSM2World classification |
|---|---|
| `roads` | `tmCategory` is `Road` or `RoadArea`, and `tmRoadType` is `car` |
| `paths` | `tmCategory` is `Road` or `RoadArea`, and `tmRoadType` is `pedestrian` |
| `railways` | `tmCategory` is `Rail`, or a railway subclass has a `Rail` representation (rails in a street) |
| `buildings` | `tmCategory` is `Building` |
| `varying` | Any other or missing classification, except water |
| absent | Water, which has its own relief |

The browser looks up each profile in `metadata.printHeightsMm` before comparing:

| Map page section | Note text rule |
|---|---|
| Raised section, all features at one height | `Raised __mm__ mm (≈ __inches__ inches)` |
| Raised section, different heights, or any height not known | `Raised by varying amounts` |
| `waterways`, `waterAreas` | `Waved surface` |
| POI sections | `Textual information only` |
| Any section without features | No note |

Entries hidden behind "Show more" count too. With the default heights, a `roads`
section with both a residential street and a service road is `Raised by varying amounts`.

## How "Pedestrian" vs "Car" Is Decided

The suffix `::pedestrian` is assigned in OSM2World (`ObjTarget.java`) when a way/node is path-like. Path-like detection includes, among others:

- `highway=path|footway|cycleway|service|bridleway|living_street|pedestrian|track|steps`
- `footway=*`, `foot=yes|designated`
- `tourism=attraction`, `man_made=pier|breakwater`

`obj-to-tactile.py` then uses that suffix (`road_name.endswith("::pedestrian")`) to choose the `high` tier for `Road*` and `RoadArea*`.

## Mapping to Current Map-Description Way/Area Subtypes

This section maps the user-facing subtype names to tactile tiers as currently rendered.
The subtype does not decide the extrusion: service roads, tracks, and living streets are
listed under Roads but use the pedestrian extrusion, and so does any other street with
`foot=yes` or `foot=designated`.

### Linear subclasses (`A*`)

| Subclass | Tier |
|---|---|
| `A1_road_construction` | `low` |
| `A1_major_roads` | `low` |
| `A1_secondary_roads` | `low` |
| `A1_local_streets` | `low`; `high` for `highway=living_street` |
| `A1_service_roads` | `high` |
| `A1_track_roads` | `high` |
| `A1_vehicle_unspecified` | `low` |
| `A2_pedestrian_streets` | `high` |
| `A2_footpaths_trails` | `high` |
| `A2_cycleways` | `high` |
| `A2_steps_ramps` | `high` |
| `A2_pedestrian_unspecified` | `high` |
| `A3_rail_lines` | `low` |
| `A3_tram_light_rail` | `low` |
| `A3_subway_metro` | `low` |
| `A3_rail_yards_sidings` | `low` |
| `A4_rivers` | `low` |
| `A4_streams_canals` | `low` |
| `A4_ditches_drains` | `low` |
| `A4_other_waterways` | `low` |
| `A_other_ways` | usually unhandled by extrusion unless represented as one of the handled prefixes above |

`A5_connectivity_nodes` is node-only, not a way/area extrusion tier.

### Areal subclasses (`B*`)

| Subclass | Tier |
|---|---|
| `B1_lakes` | `high` (water area wave pattern) |
| `B1_ponds` | `high` (water area wave pattern) |
| `B1_reservoirs` | `high` (water area wave pattern) |
| `B1_sea_coast` | `high` (water area wave pattern when represented as `Water*`/`AreaFountain*`) |
| `B1_riverbanks` | `high` (water area wave pattern) |
| `B1_other_water` | `high` (water area wave pattern) |
| `B2_parks_recreation` | not explicitly extruded in `obj-to-tactile.py` (unhandled area family) |
| `B2_forests` | not explicitly extruded in `obj-to-tactile.py` (unhandled area family) |
| `B2_fields_open` | not explicitly extruded in `obj-to-tactile.py` (unhandled area family) |
| `B3_residential` | not explicitly extruded in `obj-to-tactile.py` (unhandled area family) |
| `B3_commercial` | not explicitly extruded in `obj-to-tactile.py` (unhandled area family) |
| `B3_industrial` | not explicitly extruded in `obj-to-tactile.py` (unhandled area family) |
| `B_other_areas` | not explicitly extruded in `obj-to-tactile.py` (unhandled area family) |

### Building subclasses (`C*`)

| Subclass | Tier |
|---|---|
| `C1_landmark` | `building` |
| `C2_public` | `building` |
| `C3_other_buildings` | `building` |

## Relevant Code Pointers

- Height constants: `converter/obj-to-tactile.py:19`
- Building extrusion: `converter/obj-to-tactile.py:299`
- Generic raise extrusion: `converter/obj-to-tactile.py:359`
- Water area remesh prep extrusion: `converter/obj-to-tactile.py:367`
- Feature bucketing + tier application: `converter/obj-to-tactile.py:598`
- Pedestrian suffix logic: `OSM2World/src/org/osm2world/core/target/obj/ObjTarget.java:96`
- Category naming: `OSM2World/src/org/osm2world/core/map_data/object_info/TouchMapperCategory.java:24`

## Custom heights and omission

Advanced 3D settings expose `roadHeightMm`, `pathHeightMm`, `buildingHeightMm`,
and `railwayHeightMm`, independently, with the defaults above. Each has editable
mm/inch inputs (1 inch = 25.4 mm). The UI accepts zero (including 0–0.01 mm) or
heights of at least 0.1 mm, with a maximum of 50 mm in an edited mm field or
2 inches in an edited inch field. The converted companion is not independently
validated: entering 2 inches legitimately displays 50.8 mm. Height limits are
UI-only; the worker and CLIs require finite numbers but impose no range or order.

A chosen height with `abs(height) <= 0.01` mm omits the entire category, including
road areas and junctions, at OSM2World representation creation. Disabled features
never enter OBJ/clip meshes or raw feature metadata and are absent from the
printed model, SVG, descriptions, and selectable result entries. Existing source
OSM is retained, allowing restoration through map recreation. Water, base,
borders, north corner, and location marker keep their existing heights.

Railways use their independent height. When both roads and railways are enabled
and their chosen heights match within 1e-9 mm, railway extrusion is 0.01 mm below
its chosen height to avoid coincident surfaces during slicing. Omission is decided
before this offset. This replaces the old road-height × 0.99 rule. Existing
geometry fattening is retained, so final surface heights include its small offset.

`metadata.printHeightsMm` reports resolved physical extrusion values for `roads`,
`paths`, `buildings`, and `railways`; result notes display these in both units.
Chosen values remain in `metadata.requestBody` for accurate regeneration.
