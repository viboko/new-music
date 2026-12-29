// Builds site/map.json: pre-projected SVG path data for the album map.
import fs from 'node:fs';
import * as topojson from 'topojson-client';
import { presimplify, simplify, quantile } from 'topojson-simplify';
import { geoPath, geoCentroid, geoArea, geoNaturalEarth1 } from 'd3-geo';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const wc = require('world-countries');
const OUT = new URL('../../site/map.json', import.meta.url);

const topo = require('world-atlas/countries-50m.json');
const pre = presimplify(topo);
const t = simplify(pre, quantile(pre, 0.12));

const W = 960;
const fc = topojson.feature(t, t.objects.countries);
fc.features = fc.features.filter(f => f.id !== '010'); // no Antarctica
// Fit to land, then crop the empty ocean: keep latitudes 78N..56S and the land's x-extent.
const proj = geoNaturalEarth1().fitWidth(1000, fc);
const tmp = geoPath(proj);
const b = tmp.bounds(fc);
const yTop = proj([0, 78])[1], yBot = proj([0, -56])[1];
const k = W / (b[1][0] - b[0][0]);
proj.scale(proj.scale() * k);
const [tx, ty] = proj.translate();
proj.translate([tx * k - b[0][0] * k, ty * k - yTop * k]);
const H2 = Math.round((yBot - yTop) * k);
const path = geoPath(proj).digits(1);

const byNum = Object.fromEntries(wc.map(c => [c.ccn3, c]));
const contOf = c => {
  if (!c) return null;
  if (c.region === 'Americas') return c.subregion === 'South America' ? 'South America' : 'North America';
  if (c.region === 'Antarctic') return null;
  return c.region; // Africa, Asia, Europe, Oceania
};
const fallback = { Kosovo: ['XKX', 'Europe'], 'N. Cyprus': ['CYN', 'Asia'], Somaliland: ['SOL', 'Africa'] };

const countries = [];
const geomsByCont = {};
t.objects.countries.geometries.forEach((g, i) => {
  if (g.id === '010') return;
  if (g.properties.name === 'Ashmore and Cartier Is.') return; // uninhabited, and shares Australia's code
  const c = byNum[g.id];
  let iso = c?.cca3, cont = contOf(c), name = c?.name?.common ?? g.properties.name;
  if (!c && fallback[g.properties.name]) [iso, cont] = fallback[g.properties.name];
  if (iso === 'TUR') cont = 'Europe';
  if (!cont) return;
  const f = topojson.feature(t, g);
  // label point: centroid of largest polygon
  let big = f;
  if (f.geometry.type === 'MultiPolygon') {
    let best = 0;
    for (const p of f.geometry.coordinates) {
      const pf = { type: 'Feature', geometry: { type: 'Polygon', coordinates: p } };
      const a = geoArea(pf);
      if (a > best) { best = a; big = pf; }
    }
  }
  const [cx, cy] = proj(geoCentroid(big)).map(v => Math.round(v * 10) / 10);
  countries.push({ iso, name, cont, d: path(f), cx, cy });
  (geomsByCont[cont] ||= []).push(g);
});

const conts = {};
for (const [k, gs] of Object.entries(geomsByCont)) conts[k] = path(topojson.merge(t, gs));

// zoom boxes in lon/lat -> projected [x, y, w, h]
const boxes = {
  Europe: [-12, 71, 46, 35], Asia: [34, 55, 148, -11], Africa: [-20, 38, 53, -36],
  'North America': [-128, 60, -58, 12], 'South America': [-85, 13, -33, -56], Oceania: [110, 0, 180, -48]
};
const zoom = {};
for (const [k, [w, n, e, s]] of Object.entries(boxes)) {
  const pts = [];
  for (let lon = w; lon <= e; lon += (e - w) / 10) for (let lat = s; lat <= n; lat += (n - s) / 10) pts.push(proj([lon, lat]));
  const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
  const x0 = Math.min(...xs), y0 = Math.min(...ys);
  zoom[k] = [x0, y0, Math.max(...xs) - x0, Math.max(...ys) - y0].map(v => Math.round(v));
}
const labels = { Europe: [15, 52], Asia: [95, 42], Africa: [20, 4], 'North America': [-100, 45], 'South America': [-60, -15], Oceania: [135, -25] };
const lab = Object.fromEntries(Object.entries(labels).map(([k, ll]) => [k, proj(ll).map(Math.round)]));

const out = { W, H: H2, countries, conts, zoom, lab };
fs.writeFileSync(OUT, JSON.stringify(out) + '\n');
console.log(`Wrote site/map.json: ${countries.length} countries, ${fs.statSync(OUT).size} bytes`);
