import { cnesApi, sinanCityCode } from "../backend/sinan-source.mjs";
import { hasNotifierPosition } from "../backend/notification-geography.mjs";

async function readFacility(code) {
  const response = await fetch(cnesApi + "/" + code, {
    headers: { Accept: "application/json" },
    signal: AbortSignal.timeout(12_000),
  });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error("HTTP " + response.status);
  const row = await response.json();
  if (
    String(row.codigo_municipio) !== sinanCityCode ||
    String(row.codigo_cnes).padStart(7, "0") !== code
  )
    return null;
  const facility = {
    name: String(
      row.nome_fantasia || row.nome_razao_social || "CNES " + code,
    ).trim(),
    latitude: row.latitude_estabelecimento_decimo_grau ?? null,
    longitude: row.longitude_estabelecimento_decimo_grau ?? null,
  };
  if (!hasNotifierPosition(facility)) return null;
  return facility;
}

export async function fetchFacilities(codes, previous = {}) {
  const found = new Map();
  let failed = 0;
  let next = 0;
  await Promise.all(
    Array.from({ length: 8 }, async () => {
      while (next < codes.length) {
        const code = codes[next++];
        try {
          const facility = await readFacility(code);
          if (facility) found.set(code, facility);
        } catch {
          if (previous[code] && hasNotifierPosition(previous[code])) {
            found.set(code, previous[code]);
          } else {
            failed++;
          }
        }
      }
    }),
  );
  console.log(
    "CNES: " +
      found.size +
      " unidades localizadas de " +
      codes.length +
      " códigos · " +
      failed +
      " consultas sem resposta.",
  );
  return Object.fromEntries(
    codes
      .filter((code) => found.has(code))
      .map((code) => [code, found.get(code)]),
  );
}
