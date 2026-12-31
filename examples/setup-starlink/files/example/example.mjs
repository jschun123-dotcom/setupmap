import * as satellite from 'satellite.js';

const header = 'OBJECT_NAME,OBJECT_ID,EPOCH,MEAN_MOTION,ECCENTRICITY,INCLINATION,RA_OF_ASC_NODE,ARG_OF_PERICENTER,MEAN_ANOMALY,EPHEMERIS_TYPE,CLASSIFICATION_TYPE,NORAD_CAT_ID,ELEMENT_SET_NO,REV_AT_EPOCH,BSTAR,MEAN_MOTION_DOT,MEAN_MOTION_DDOT';
const lines = [header];
for (let i = 0; i < 1000; i++) {
  const raan = (i % 20) * 18;
  const anomaly = (Math.floor(i / 20) * 7.2 + (i % 20) * 0.36) % 360;
  lines.push(['TEST-' + i, '2026-001A', '2026-12-30T00:00:00.000000', 15.0546, 0.0001, 53, raan, 0, anomaly, 0, 'U', 100000 + i, 999, 1, 0, 0, 0].join(','));
}

const names = lines[0].split(',');
const rows = lines.slice(1).map((line) => Object.fromEntries(line.split(',').map((v, k) => [names[k], v])));

const when = new Date('2026-12-30T06:00:00Z');
const gmst = satellite.gstime(when);
let count = 0;
let maxAbsLat = 0;
let minAlt = Infinity;
let maxAlt = -Infinity;
for (const row of rows) {
  const state = satellite.propagate(satellite.json2satrec(row), when);
  if (!state || !state.position) continue;
  const geo = satellite.eciToGeodetic(state.position, gmst);
  const lat = satellite.degreesLat(geo.latitude);
  if (!Number.isFinite(lat) || !Number.isFinite(geo.height)) continue;
  count += 1;
  maxAbsLat = Math.max(maxAbsLat, Math.abs(lat));
  minAlt = Math.min(minAlt, geo.height);
  maxAlt = Math.max(maxAlt, geo.height);
}
console.log(JSON.stringify({ count, max_abs_lat: maxAbsLat, min_alt_km: minAlt, max_alt_km: maxAlt }));
