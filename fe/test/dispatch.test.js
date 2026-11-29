import test from 'node:test';
import assert from 'node:assert/strict';
import { canOperate } from '../src/utils/access.js';
import { freshPosition, mapCase, selectedRoadRoute } from '../src/utils/dispatch.js';

test('citizens cannot operate rescue UI; missing coordinates remain unknown', () => {
  assert.equal(canOperate({ role: 'citizen' }), false);
  assert.equal(canOperate({ role: 'rescuer' }), true);
  assert.equal(mapCase({ id: 1 }).latitude, null);
});

test('selected route uses provider geometry and preserves co-located households', () => {
  const geometry = { type: 'LineString', coordinates: [[107, 16], [107.1, 16], [107.1, 16.1]] };
  const search = { origin: [107, 16], destinations: [{ case_ids: [1, 2], route: { distance_m: 20000, geometry },
    cases: [1, 2].map((id) => ({ id, coordinate: { coordinates: [107.1, 16.1] } })) }] };
  assert.deepEqual(selectedRoadRoute(search, 2).destinations[0].route.geometry, geometry);
  assert.equal(selectedRoadRoute(search, 2).destinations[0].id, 2);
  assert.equal(selectedRoadRoute(search, 3), null);
});

test('stale positions and invalid coordinates do not appear live', () => {
  const time = Date.now();
  const position = { fresh: true, longitude: 107, latitude: 16, accuracy_m: 12, received_at: new Date(time).toISOString() };
  assert.equal(freshPosition(position, time), true);
  assert.equal(freshPosition(position, time + 91000), false);
  assert.equal(freshPosition({ ...position, longitude: null }, time), false);
});
