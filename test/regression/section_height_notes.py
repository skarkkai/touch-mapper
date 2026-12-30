#!/usr/bin/env python3
"""Check that section height notes agree with the geometry OSM2World hands to extrusion."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from converter.map_desc import run_map_desc
from converter.print_heights import applied_print_heights

# Streets listed under Roads, including kinds that are extruded like paths, a tram street and a waterway.
WAYS = [('Side Street', {'highway': 'residential'}), ('Walkable Street', {'highway': 'residential', 'foot': 'yes'}),
        ('Delivery Lane', {'highway': 'service'}), ('Farm Track', {'highway': 'track'}),
        ('Quiet Street', {'highway': 'living_street'}),
        ('Changing Street', {'highway': 'residential'}), ('Changing Street', {'highway': 'residential', 'foot': 'yes'}),
        ('Tram Street', {'highway': 'residential', 'railway': 'tram'}), ('Brook', {'waterway': 'stream'})]


# Add one way with its own nodes; repeating the first point closes it.
def add_way(root, way_id, points, tags):
    way = ET.SubElement(root, 'way', id=str(way_id), version='1')
    nodes = {}
    for lat, lon in points:
        if (lat, lon) not in nodes:
            nodes[lat, lon] = str(way_id * 10 + len(nodes))
            ET.SubElement(root, 'node', id=nodes[lat, lon], version='1', lat=str(lat), lon=str(lon))
        ET.SubElement(way, 'nd', ref=nodes[lat, lon])
    for key, value in tags.items():
        ET.SubElement(way, 'tag', k=key, v=value)


# Extend the shared fixture, which has a road, path, building, railway and pond.
def write_source(path):
    tree = ET.parse(str(REPO / 'test/map-content/fixtures/no-buildings.osm'))
    for index, (name, tags) in enumerate(WAYS):
        lat = 60.0011 + index * 0.0001
        add_way(tree.getroot(), 1000 + index, [(lat, 24.0022), (lat, 24.0026)], dict(tags, name=name))
    add_way(tree.getroot(), 2000, [(60.0003, 24.0006), (60.0003, 24.0011), (60.0006, 24.0011), (60.0006, 24.0006),
                                   (60.0003, 24.0006)], {'highway': 'pedestrian', 'area': 'yes', 'name': 'Square'})
    tree.write(str(path))


# Run the real OSM2World and description stages for one choice of heights.
def describe(work, name, chosen):
    folder = work / name
    folder.mkdir(parents=True)
    write_source(folder / 'map.osm')
    heights = applied_print_heights(chosen)
    env = dict(os.environ, TOUCH_MAPPER_SCALE='1400', TOUCH_MAPPER_EXTRUDER_WIDTH='0.5',
               TOUCH_MAPPER_EXCLUDE_BUILDINGS='false', TOUCH_MAPPER_EXCLUDE_ROADS=str(heights['roads'] == 0).lower())
    result = subprocess.run(['java', '-Xmx1G', '-jar', str(REPO / 'OSM2World/build/OSM2World.jar'),
                             '-i', str(folder / 'map.osm'), '-o', str(folder / 'map.obj')],
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    assert result.returncode == 0, result.stdout.decode()
    raw_path = folder / 'map-meta-raw.json'
    raw = json.loads(raw_path.read_text())
    raw['meta']['printHeightsMm'] = heights
    raw_path.write_text(json.dumps(raw))
    run_map_desc(str(raw_path))
    content = json.loads((folder / 'map-content.json').read_text())
    # obj-to-tactile.py chooses the height from these object names.
    printed = set()
    for kind, label, pedestrian in re.findall(r'^o (Road|RoadArea|Rail|Building) (.+?)(::pedestrian)?$',
                                              (folder / 'map.obj').read_text(), re.M):
        road = 'paths' if pedestrian else 'roads'
        profile = {'Road': road, 'RoadArea': road, 'Rail': 'railways', 'Building': 'buildings'}[kind]
        printed.add((label, profile))
    # A tram street is printed as both, but it is listed under Railways.
    printed.discard(('Tram Street', 'roads'))
    features = [feature for key in ['A', 'C'] for subclass in content[key]['subclasses']
                if subclass['kind'] != 'connectivity' for group in subclass['groups']
                for feature in group.get('ways', group.get('items', []))]
    described = {(feature['label'], feature['printHeightProfile'])
                 for feature in features if 'printHeightProfile' in feature}
    assert described == printed, (described, printed)
    assert [feature['label'] for feature in features if 'printHeightProfile' not in feature] == ['Brook']
    return content


def main():
    work = Path(sys.argv[1]) / 'section-height-notes'
    content = describe(work, 'all', {})
    changing = [group for subclass in content['A']['subclasses'] for group in subclass['groups']
                if group['label'] == 'Changing Street']
    assert sorted(way['printHeightProfile'] for group in changing for way in group['ways']) == ['paths', 'roads']
    describe(work, 'no-roads', {'roadHeightMm': 0, 'pathHeightMm': 3})
    subprocess.run(['node', str(REPO / 'test/regression/section_height_notes.js'), str(work)], check=True)


if __name__ == '__main__':
    main()
