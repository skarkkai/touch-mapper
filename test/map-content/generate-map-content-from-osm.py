#!/usr/bin/env python3

from __future__ import annotations

import argparse
import atexit
import contextlib
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, TypedDict
from types import ModuleType
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from converter.print_dimensions import add_print_dimension_arguments, normalize_dimension_arguments
from converter.print_heights import applied_print_heights
from converter.tactile_constants import BORDER_WIDTH_MM, BORDER_HORIZONTAL_OVERLAP_MM


def load_request_helpers() -> ModuleType:
    """Use production local filtering/PDF functions without requiring AWS clients."""
    spec = importlib.util.spec_from_file_location(
        "regression_request", str(REPO_ROOT / "converter/process-request.py"))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # The functions used here do not use boto3. Any accidental AWS call fails
    # immediately because this module deliberately provides no client/resource.
    with patch.dict(sys.modules, {"boto3": ModuleType("boto3")}):
        spec.loader.exec_module(module)
    # This CLI emits a single JSON object; the production worker's exit log
    # would otherwise append a second line after it.
    atexit.unregister(module.log_exit_progress)
    return module

class ClipOutputs(TypedDict):
    reportPath: str
    meshPaths: List[str]


def _stage_start(log_prefix: str, name: str) -> float:
    now = time.time()
    print(f"{log_prefix}START {name}", file=sys.stderr)
    return now


def _stage_done(log_prefix: str, name: str, start: float) -> float:
    duration = time.time() - start
    print(f"{log_prefix}DONE {name} ({duration:.2f}s)", file=sys.stderr)
    return duration


def run_cmd(cmd: List[str], cwd: Path, env: Dict[str, str] | None = None) -> None:
    env_vars = os.environ.copy()
    if env:
        env_vars.update(env)
    completed = subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env_vars,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        if completed.stdout:
            print(completed.stdout, file=sys.stderr, end="")
        raise subprocess.CalledProcessError(completed.returncode, cmd, output=completed.stdout)


def _parse_env_bool(name: str) -> bool | None:
    raw = os.environ.get(name)
    if raw is None:
        return None
    normalized = raw.strip().lower()
    if normalized in ("1", "true", "yes", "on"):
        return True
    if normalized in ("0", "false", "no", "off"):
        return False
    return None


def pretty_json_enabled(pretty_arg: bool | None) -> bool:
    if pretty_arg is not None:
        return pretty_arg
    forced = _parse_env_bool("TOUCH_MAPPER_PRETTY_JSON")
    if forced is not None:
        return forced
    # This tool is development-only under test/map-content; default to pretty output.
    return True


def rewrite_json(path: Path, pretty_json: bool) -> None:
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    with path.open("w", encoding="utf-8") as handle:
        if pretty_json:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            return
        json.dump(payload, handle, separators=(",", ":"), ensure_ascii=False)


def compute_clip_bounds(boundary: Dict[str, float], scale: int, no_borders: bool) -> Dict[str, float]:
    clip_min_x = boundary["minX"]
    clip_min_y = boundary["minY"]
    clip_max_x = boundary["maxX"]
    clip_max_y = boundary["maxY"]
    if not no_borders:
        mm_to_units = float(scale) / 1000.0
        space = (BORDER_WIDTH_MM - BORDER_HORIZONTAL_OVERLAP_MM) * mm_to_units
        clip_min_x += space
        clip_min_y += space
        clip_max_x -= space
        clip_max_y -= space
    if clip_min_x >= clip_max_x or clip_min_y >= clip_max_y:
        raise ValueError("Invalid clip bounds after border inset")
    return {
        "minX": clip_min_x,
        "minY": clip_min_y,
        "maxX": clip_max_x,
        "maxY": clip_max_y,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate map-content.json from a map.osm file using OSM2World + converter.map_desc."
    )
    parser.add_argument("--osm", required=True, help="Path to input .osm file")
    parser.add_argument("--out-dir", required=True, help="Directory for generated files")
    parser.add_argument("--scale", type=int, default=1400, help="TOUCH_MAPPER_SCALE for OSM2World")
    parser.add_argument("--target-road-density", type=float, default=10,
                        help="UI road retention (1–100), converted by production request code")
    parser.add_argument(
        "--content-mode",
        choices=["normal", "no-buildings", "only-big-roads", "only-named-roads"],
        default="normal",
        help="Apply production OSM filtering; no-buildings also enables OSM2World building exclusion.",
    )
    parser.add_argument(
        "--with-blender",
        action="store_true",
        help="Also run Blender tactile export to produce STL/SVG/BLEND outputs.",
    )
    add_print_dimension_arguments(parser)
    parser.add_argument(
        "--no-borders",
        action="store_true",
        help="Pass --no-borders to obj-to-tactile.py when running with --with-blender.",
    )
    parser.add_argument(
        "--marker1",
        help="Marker JSON passed through to obj-to-tactile.py when running with --with-blender.",
    )
    parser.add_argument(
        "--pretty-json",
        dest="pretty_json",
        action="store_true",
        default=None,
        help="Write generated JSON with indentation.",
    )
    parser.add_argument(
        "--compact-json",
        dest="pretty_json",
        action="store_false",
        help="Write generated JSON without indentation.",
    )
    parser.add_argument("--log-prefix", default="", help="Optional log prefix for stage timing output")
    return parser.parse_args()


def ensure_paths(repo_root: Path, osm_path: Path) -> Path:
    if not osm_path.exists():
        raise FileNotFoundError(f"Input OSM file not found: {osm_path}")
    if osm_path.suffix.lower() != ".osm":
        raise ValueError(f"Input file must end with .osm: {osm_path}")
    jar_path = repo_root / "OSM2World" / "build" / "OSM2World.jar"
    if not jar_path.exists():
        raise FileNotFoundError(f"OSM2World jar not found: {jar_path}")
    return jar_path


def read_boundary(raw_meta_path: Path) -> Dict[str, float]:
    with raw_meta_path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    boundary = payload.get("meta", {}).get("boundary")
    if not isinstance(boundary, dict):
        raise ValueError(f"map-meta-raw.json missing meta.boundary object: {raw_meta_path}")

    result: Dict[str, float] = {}
    for key in ("minX", "minY", "maxX", "maxY"):
        value = boundary.get(key)
        if not isinstance(value, (int, float)):
            raise ValueError(f"meta.boundary.{key} missing or non-numeric in {raw_meta_path}")
        result[key] = float(value)
    return result


def run_clip_2d(
    repo_root: Path,
    obj_path: Path,
    boundary: Dict[str, float],
    args: argparse.Namespace,
) -> ClipOutputs:
    clip_bounds = compute_clip_bounds(boundary, int(args.scale), bool(args.no_borders))
    clip_script_path = repo_root / "converter" / "clip-2d.js"
    clip_report_path = obj_path.parent / "map-clip-report.json"
    if not clip_script_path.exists():
        raise FileNotFoundError(f"clip-2d.js not found: {clip_script_path}")
    clip_cmd = [
        "node",
        str(clip_script_path),
        "--input-obj",
        str(obj_path),
        "--out-dir",
        str(obj_path.parent),
        "--basename",
        "map-clip",
        "--report",
        str(clip_report_path),
        "--min-x",
        str(clip_bounds["minX"]),
        "--min-y",
        str(clip_bounds["minY"]),
        "--max-x",
        str(clip_bounds["maxX"]),
        "--max-y",
        str(clip_bounds["maxY"]),
    ]
    run_cmd(clip_cmd, cwd=repo_root)
    if not clip_report_path.exists():
        raise FileNotFoundError(f"clip-2d did not produce report: {clip_report_path}")
    with clip_report_path.open("r", encoding="utf-8") as handle:
        report = json.load(handle)
    file_entries = report.get("files")
    if not isinstance(file_entries, list):
        raise ValueError(f"clip-2d report missing files list: {clip_report_path}")
    mesh_paths: List[str] = []
    for entry in file_entries:
        file_path = entry.get("path") if isinstance(entry, dict) else None
        if not isinstance(file_path, str) or not file_path:
            raise ValueError(f"clip-2d report has invalid mesh path: {clip_report_path}")
        if not Path(file_path).exists():
            raise FileNotFoundError(f"clip-2d output missing: {file_path}")
        mesh_paths.append(file_path)
    return {
        "reportPath": str(clip_report_path),
        "meshPaths": mesh_paths,
    }


def run_blender_export(
    repo_root: Path,
    mesh_paths: List[str],
    raw_meta_path: Path,
    output_base_path: Path,
    args: argparse.Namespace,
) -> None:
    normalize_dimension_arguments(args)

    blender_dir = repo_root / "converter" / "blender"
    blender_path = blender_dir / "blender"
    obj_to_tactile_path = repo_root / "converter" / "obj-to-tactile.py"
    if not blender_path.exists():
        raise FileNotFoundError(f"Blender binary not found: {blender_path}")
    if not obj_to_tactile_path.exists():
        raise FileNotFoundError(f"obj-to-tactile.py not found: {obj_to_tactile_path}")

    boundary = read_boundary(raw_meta_path)
    blender_cmd = [
        str(blender_path),
        "-noaudio",
        "--factory-startup",
        "--background",
        "--threads", "1",
        "--python-exit-code", "1",
        "--python",
        str(obj_to_tactile_path),
        "--",
        "--scale",
        str(args.scale),
        "--min-x",
        str(boundary["minX"]),
        "--min-y",
        str(boundary["minY"]),
        "--max-x",
        str(boundary["maxX"]),
        "--max-y",
        str(boundary["maxY"]),
        "--print-width-cm",
        str(args.print_width_cm),
        "--print-height-cm",
        str(args.print_height_cm),
        "--base-path",
        str(output_base_path),
    ]
    if args.no_borders:
        blender_cmd.append("--no-borders")
    if args.marker1:
        blender_cmd.extend(["--marker1", args.marker1])
    blender_cmd.append("--export-wireframe-png")
    blender_cmd.extend(mesh_paths)

    inherited_ld_library_path = os.environ.get("LD_LIBRARY_PATH", "")
    combined_ld_library_path = str(blender_dir / "lib")
    if inherited_ld_library_path:
        combined_ld_library_path += ":" + inherited_ld_library_path
    run_cmd(
        blender_cmd,
        cwd=repo_root,
        env={
            "LD_LIBRARY_PATH": combined_ld_library_path,
        },
    )


def main() -> int:
    args = parse_args()
    pretty_json = pretty_json_enabled(args.pretty_json)
    repo_root = Path(__file__).resolve().parents[2]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from converter.map_desc import run_map_desc
    request_helpers = load_request_helpers()

    osm_path = Path(args.osm).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    # Preserve caller-provided indentation exactly (do not normalize spaces).
    log_prefix = args.log_prefix if args.log_prefix else ""
    jar_path = ensure_paths(repo_root, osm_path)
    obj_path = out_dir / "map.obj"
    raw_meta_path = out_dir / "map-meta-raw.json"

    # Exercise production upstream filtering without modifying the source fixture.
    if args.content_mode != "normal":
        import xml.etree.ElementTree as ET
        import math
        root = ET.parse(str(osm_path)).getroot()
        bounds = root.find("bounds")
        if bounds is None:
            raise ValueError("Content-mode fixture requires OSM bounds")
        south, north = float(bounds.attrib["minlat"]), float(bounds.attrib["maxlat"])
        west, east = float(bounds.attrib["minlon"]), float(bounds.attrib["maxlon"])
        height_m = (north - south) * 111320
        width_m = (east - west) * 111320 * math.cos(math.radians((north + south) / 2))
        if args.print_width_cm is not None or args.print_height_cm is not None or args.size is not None:
            normalize_dimension_arguments(args)
        filtered_path = out_dir / "filtered.osm"
        filtered_path.write_bytes(osm_path.read_bytes())
        request = {
            "contentMode": args.content_mode, "scale": args.scale,
            "printWidthCm": args.print_width_cm if args.print_width_cm is not None else width_m * 100 / args.scale,
            "printHeightCm": args.print_height_cm if args.print_height_cm is not None else height_m * 100 / args.scale,
            "targetRoadDensity": args.target_road_density,
            "effectiveArea": {"lonMin": west, "lonMax": east, "latMin": south, "latMax": north},
        }
        with contextlib.redirect_stdout(sys.stderr):
            if args.content_mode == "no-buildings":
                request_helpers.filter_osm_file_for_no_buildings(str(filtered_path), request)
            else:
                request_helpers.prune_osm_file_for_simplified_mode_with_node(str(filtered_path), request)
        osm_path = filtered_path

    osm2world_cmd = [
        "java",
        "-Xmx1G",
        "-jar",
        str(jar_path),
        "-i",
        str(osm_path),
        "-o",
        str(obj_path),
    ]
    timings: Dict[str, float] = {}
    clip_report_path: str | None = None

    osm2world_start = _stage_start(log_prefix, "run-osm2world")
    run_cmd(
        osm2world_cmd,
        cwd=repo_root,
        env={
            "TOUCH_MAPPER_SCALE": str(args.scale),
            "TOUCH_MAPPER_EXTRUDER_WIDTH": "0.5",
            "TOUCH_MAPPER_EXCLUDE_BUILDINGS": "true" if args.content_mode == "no-buildings" else "false",
        },
    )
    timings["run-osm2world"] = _stage_done(log_prefix, "run-osm2world", osm2world_start)

    if not raw_meta_path.exists():
        raise FileNotFoundError(f"OSM2World did not produce expected file: {raw_meta_path}")
    # Production adds the applied heights at this point; this tool always uses the defaults.
    raw_meta = json.loads(raw_meta_path.read_text(encoding="utf-8"))
    raw_meta["meta"]["printHeightsMm"] = applied_print_heights({})
    raw_meta_path.write_text(json.dumps(raw_meta, ensure_ascii=False), encoding="utf-8")
    rewrite_json(raw_meta_path, pretty_json)

    clip_outputs: ClipOutputs | None = None
    if args.with_blender:
        clip_start = _stage_start(log_prefix, "run-clip-2d")
        clip_outputs = run_clip_2d(repo_root, obj_path, read_boundary(raw_meta_path), args)
        timings["run-clip-2d"] = _stage_done(log_prefix, "run-clip-2d", clip_start)
        clip_report_path = str(clip_outputs["reportPath"])

        blender_start = _stage_start(log_prefix, "run-blender")
        mesh_paths = clip_outputs["meshPaths"] if clip_outputs else []
        run_blender_export(repo_root, mesh_paths, raw_meta_path, out_dir / "map", args)
        timings["run-blender"] = _stage_done(log_prefix, "run-blender", blender_start)

    # Follow production ordering: geometry first, then metadata enrichment.
    map_desc_start = _stage_start(log_prefix, "run-map-desc")
    map_desc_profile: Dict[str, float] = {}
    run_map_desc(str(raw_meta_path), profile=map_desc_profile, pretty_json=pretty_json)
    for key, value in sorted(map_desc_profile.items()):
        timings["run-map-desc." + key] = value
    timings["run-map-desc"] = _stage_done(log_prefix, "run-map-desc", map_desc_start)

    if args.with_blender:
        pdf_start = _stage_start(log_prefix, "run-svg-to-pdf")
        with contextlib.redirect_stdout(sys.stderr):
            request_helpers.svg_to_pdf(str(out_dir / "map.svg"), str(out_dir / "map.pdf"))
        timings["run-svg-to-pdf"] = _stage_done(log_prefix, "run-svg-to-pdf", pdf_start)

    map_meta_path = out_dir / "map-meta.json"
    map_meta_augmented_path = out_dir / "map-meta.augmented.json"
    map_content_path = out_dir / "map-content.json"
    for generated in [map_meta_path, map_meta_augmented_path, map_content_path]:
        if not generated.exists():
            raise FileNotFoundError(f"converter.map_desc did not produce expected file: {generated}")

    blender_output_paths = {}
    if args.with_blender:
        if clip_report_path is None:
            raise RuntimeError("clip report path missing after clip-2d stage")
        blender_output_paths = {
            "mapClipReportPath": clip_report_path,
            "mapStlPath": str(out_dir / "map.stl"),
            "mapWaysStlPath": str(out_dir / "map-ways.stl"),
            "mapRestStlPath": str(out_dir / "map-rest.stl"),
            "mapSvgPath": str(out_dir / "map.svg"),
            "mapPdfPath": str(out_dir / "map.pdf"),
            "mapBlendPath": str(out_dir / "map.blend"),
            "mapWireframeFlatPath": str(out_dir / "map-wireframe-flat.png"),
            "mapWireframePath": str(out_dir / "map-wireframe.png"),
        }
        for name, file_path in blender_output_paths.items():
            if not Path(file_path).exists():
                raise FileNotFoundError(f"Blender did not produce expected file ({name}): {file_path}")

    result = {
        "repoRoot": str(repo_root),
        "inputOsmPath": str(osm_path),
        "contentMode": args.content_mode,
        "outputDir": str(out_dir),
        "mapObjPath": str(obj_path),
        "mapMetaRawPath": str(raw_meta_path),
        "mapMetaPath": str(map_meta_path),
        "mapMetaAugmentedPath": str(map_meta_augmented_path),
        "mapContentPath": str(map_content_path),
        "timings": timings,
    }
    result.update(blender_output_paths)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
