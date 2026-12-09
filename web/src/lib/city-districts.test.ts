import {expect,it} from "vitest";
import {cityDistrictPositions} from "./city-districts";

it("packs many actual districts into a compact footprint instead of a single distant row",() => {
  const nodes=Array.from({length:49},(_,i) => ({id:String(i),path:`directory-${i}/file.py`}));
  const positions=cityDistrictPositions(nodes),points=[...positions.values()];
  expect(positions.size).toBe(49);
  expect(Math.max(...points.map(point => point.x))).toBeLessThan(45);
  expect(Math.max(...points.map(point => point.z))).toBeLessThan(45);
  expect(new Set(points.map(point => `${point.x}/${point.z}`)).size).toBe(49);
  expect(cityDistrictPositions([...nodes].reverse())).toEqual(positions);
});

it("keeps files distinct within uneven directory groups and handles empty graphs",() => {
  const nodes=Array.from({length:120},(_,i) => ({id:String(i),path:i<117 ? `src/file-${i}.ts` : `other-${i}/file.ts`}));
  const points=[...cityDistrictPositions(nodes).values()];
  expect(new Set(points.map(point => `${point.x}/${point.z}`)).size).toBe(120);
  expect(cityDistrictPositions([]).size).toBe(0);
});
