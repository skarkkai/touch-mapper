'use strict';
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const repo = path.resolve(__dirname, '../..');
const load = name => JSON.parse(fs.readFileSync(path.join(process.argv[2], name, 'map-content.json')));

// One listed group per subclass, whose members use the given print height profiles.
function payload(printHeightsMm, subclasses) {
  const content = {metadata: {printHeightsMm}, A: {subclasses: []}, C: {subclasses: []}};
  for (const [key, ...profiles] of subclasses) {
    const isBuilding = key.startsWith('C');
    const members = profiles.map((printHeightProfile, index) => ({osmType: 'way', osmId: index + 1,
      label: 'Example', isNamed: true, printHeightProfile}));
    content[key[0]].subclasses.push({key, kind: isBuilding ? 'building' : 'linear', groups: [{
      label: 'Example', displayLabel: 'Example', isNamed: true, totalLength: 100,
      [isBuilding ? 'items' : 'ways']: members,
      visibleGeometry: members.map(member => ({osmId: member.osmId, segments: [{events: []}]}))
    }]});
  }
  return content;
}

const sandbox = {window: {TM: {}, location: {pathname: '/en/map'}}, console};
vm.createContext(sandbox);
for (const file of ['converter/road-names.js', 'web/src/scripts/map-desc-ways.js', 'web/src/scripts/map-desc-areas.js',
  'web/src/scripts/map-desc-pois.js', 'web/src/scripts/map-description.js']) {
  vm.runInContext(fs.readFileSync(path.join(repo, file), 'utf8'), sandbox);
}
for (const locale of ['en', 'fi', 'de', 'es', 'nl']) {
  const translations = JSON.parse(fs.readFileSync(path.join(repo, 'web/locales', locale, 'tm.json')));
  const notes = data => sandbox.window.TM.mapDescription.buildModel(data,
    {t: (key, fallback) => translations[key] || fallback}).ui.sectionHeightNotes;
  const raised = (millimeters, inches) => translations.map_content_height_note_raised_mm
    .replace('__millimeters__', millimeters).replace('__inches__', inches);
  const varying = translations.map_content_height_note_varying;
  const waved = translations.map_content_height_note_waved_surface;

  // Real converter output: streets at two heights, then only those that are printed like paths.
  const all = notes(load('all'));
  assert.strictEqual(all.roads, varying);
  assert.strictEqual(all.paths, raised('1.5', '0.059'));
  assert.strictEqual(all.railways, raised('0.81', '0.032'));
  assert.strictEqual(all.buildings, raised('2.9', '0.114'));
  assert.strictEqual(all.waterways, waved);
  assert.strictEqual(all.waterAreas, waved);
  for (const section of ['otherLinear', 'poiFamiliar', 'poiDaily', 'poiTransport']) {
    assert.strictEqual(all[section], '', section + ' is empty');
  }
  assert.strictEqual(notes(load('no-roads')).roads, raised('3', '0.118'));

  // Members of one named group count separately, and equal heights are uniform whatever their profile.
  const mixed = [['A1_local_streets', 'roads', 'paths']];
  assert.strictEqual(notes(payload({roads: .82, paths: 1.5}, mixed)).roads, varying);
  assert.strictEqual(notes(payload({roads: 2, paths: 2}, mixed)).roads, raised('2', '0.079'));
  // Hidden entries count too: only the last of many streets differs.
  const many = payload({roads: 1, paths: 2}, Array.from({length: 12}, () => ['A1_local_streets', 'roads'])
    .concat([['A1_service_roads', 'paths']]));
  many.A.subclasses.forEach((subclass, index) => { subclass.groups[0].label = 'Street ' + index; });
  assert.strictEqual(notes(many).roads, varying);
  // Reversed heights stay with their own features; other linear features follow the same rule.
  const reversed = notes(payload({roads: 5, paths: .5}, [['A1_local_streets', 'roads'],
    ['A2_footpaths_trails', 'paths'], ['A_other_ways', 'paths']]));
  assert.strictEqual(reversed.roads, raised('5', '0.197'));
  assert.strictEqual(reversed.paths, raised('0.5', '0.02'));
  assert.strictEqual(reversed.otherLinear, raised('0.5', '0.02'));
  // Buildings and the applied railway offset, in both units.
  const applied = notes(payload({railways: 1.99, buildings: 50.8}, [['A3_rail_lines', 'railways'],
    ['C3_other_buildings', 'buildings', 'buildings']]));
  assert.strictEqual(applied.railways, raised('1.99', '0.078'));
  assert.strictEqual(applied.buildings, raised('50.8', '2'));
  // A height is never guessed from the section name.
  for (const [heights, profile] of [[{roads: 1}, 'varying'], [{roads: 1}, undefined], [{}, 'roads'], [undefined, 'roads']]) {
    assert.strictEqual(notes(payload(heights, [['A1_local_streets', 'roads', profile]])).roads, varying);
  }
  const places = notes({D: {subclasses: [{key: 'D3_commercial', kind: 'poi', groups: [{label: 'Corner Shop',
    displayLabel: 'convenience: Corner Shop', items: [{osmType: 'node', osmId: 1, label: 'Corner Shop'}]}]}]}});
  assert.strictEqual(places.poiDaily, translations.map_content_height_note_text_only);
}
console.log('Section height notes match the printed features in all five locales');
