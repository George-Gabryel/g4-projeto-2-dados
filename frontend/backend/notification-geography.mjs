import { readFileSync } from "node:fs";
import { hasRecifePosition } from "./sinan-source.mjs";

const boundary = JSON.parse(
  readFileSync(
    new URL("../assets/recife-rpa-wgs84.geojson", import.meta.url),
    "utf8",
  ),
);
const polygons = boundary.features.flatMap(({ geometry }) =>
  geometry.type === "Polygon" ? [geometry.coordinates] : geometry.coordinates,
);

function withinRing(longitude, latitude, ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [x1, y1] = ring[i];
    const [x2, y2] = ring[j];
    if (
      y1 > latitude !== y2 > latitude &&
      longitude < x1 + ((latitude - y1) * (x2 - x1)) / (y2 - y1)
    )
      inside = !inside;
  }
  return inside;
}

export function hasNotifierPosition(site) {
  if (!hasRecifePosition(site)) return false;
  const { longitude, latitude } = site;
  return polygons.some(
    ([outer, ...holes]) =>
      withinRing(longitude, latitude, outer) &&
      !holes.some((ring) => withinRing(longitude, latitude, ring)),
  );
}
