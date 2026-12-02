import { createHash } from "node:crypto";
import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { isDate } from "../model.mjs";
import { fetchFacilities } from "./cnes.mjs";
import {
  diseases,
  cnesApi,
  sinanApi,
  sinanCity,
  sinanCityCode,
  sinanYear,
} from "../backend/sinan-source.mjs";

const limit = 1000;
const maxPages = 40;
const destination = fileURLToPath(
  new URL("../data/sinan-recife-2026.json", import.meta.url),
);

async function readPage(endpoint, page) {
  const query = new URLSearchParams({
    nu_ano: String(sinanYear),
    id_municip: sinanCityCode,
    limit: String(limit),
    offset: String((page - 1) * limit),
    pagina: String(page),
  });
  for (let attempt = 1; ; attempt++) {
    try {
      const response = await fetch(sinanApi + "/" + endpoint + "?" + query, {
        headers: { Accept: "application/json" },
        signal: AbortSignal.timeout(60_000),
      });
      if (!response.ok) throw new Error("HTTP " + response.status);
      const rows = (await response.json())[endpoint];
      if (!Array.isArray(rows) || rows.length > limit)
        throw new Error("Formato inesperado da API");
      return rows;
    } catch (error) {
      if (attempt === 2)
        throw new Error(endpoint + " página " + page + ": " + error.message);
      await new Promise((resolve) => setTimeout(resolve, 1500));
    }
  }
}

function recordKey(row) {
  return createHash("sha256")
    .update(JSON.stringify(row, Object.keys(row).sort()))
    .digest("hex");
}

async function summarize(disease) {
  const keys = new Set();
  const monthly = new Map();
  const byFacility = new Map();
  let through = null;
  let omittedDates = 0;
  for (let page = 1; page <= maxPages; page++) {
    const rows = await readPage(disease.endpoint, page);
    const before = keys.size;
    for (const row of rows) {
      if (
        String(row.id_municip) !== sinanCityCode ||
        String(row.nu_ano) !== String(sinanYear)
      )
        throw new Error(
          disease.name + ": a API retornou registros fora do recorte.",
        );
      const key = recordKey(row);
      if (keys.has(key)) continue;
      keys.add(key);
      const date = String(row.dt_notific ?? "").slice(0, 10);
      if (!isDate(date) || !date.startsWith(sinanYear + "-")) {
        omittedDates++;
        continue;
      }
      if (!through || date > through) through = date;
      const month = date.slice(0, 7);
      if (!monthly.has(month))
        monthly.set(month, { month, notified: 0, confirmed: 0 });
      const totals = monthly.get(month);
      const confirmed = disease.confirmed.includes(Number(row.classi_fin))
        ? 1
        : 0;
      totals.notified++;
      totals.confirmed += confirmed;
      const code = String(row.id_unidade ?? "")
        .trim()
        .padStart(7, "0");
      if (/^\d{7}$/.test(code) && code !== "0000000") {
        const unitMonth = code + ":" + month;
        if (!byFacility.has(unitMonth))
          byFacility.set(unitMonth, { code, month, notified: 0, confirmed: 0 });
        const unitTotals = byFacility.get(unitMonth);
        unitTotals.notified++;
        unitTotals.confirmed += confirmed;
      }
    }
    if (rows.length && keys.size === before)
      throw new Error(
        disease.name + ": a paginação repetiu registros sem avançar.",
      );
    if (rows.length < limit) {
      console.log(
        disease.name +
          ": " +
          keys.size +
          " registros únicos em " +
          page +
          " página(s).",
      );
      return {
        through,
        omittedDates,
        byFacility: [...byFacility.entries()]
          .sort(([a], [b]) => a.localeCompare(b))
          .map(([, row]) => row),
        months: [...monthly.values()].sort((a, b) =>
          a.month.localeCompare(b.month),
        ),
      };
    }
  }
  throw new Error(
    disease.name +
      ": limite de páginas atingido. A base anterior foi preservada.",
  );
}

const series = await Promise.all(
  diseases.map(async (disease) => [disease.id, await summarize(disease)]),
);
const codes = [
  ...new Set(
    series.flatMap(([, disease]) =>
      disease.byFacility.map((unit) => unit.code),
    ),
  ),
].sort();
const previous = await readFile(destination, "utf8")
  .then(JSON.parse)
  .catch(() => ({}));
const facilities = await fetchFacilities(codes, previous.facilities);
const snapshot = {
  year: sinanYear,
  city: sinanCity,
  municipalityCode: sinanCityCode,
  capturedAt: new Date().toISOString(),
  source: sinanApi,
  coordinateSource: cnesApi,
  facilities,
  diseases: Object.fromEntries(series),
};
await mkdir(dirname(destination), { recursive: true });
const temporary = destination + "." + process.pid + ".tmp";
await writeFile(temporary, JSON.stringify(snapshot, null, 2) + "\n", {
  flag: "wx",
});
await rename(temporary, destination);
console.log("Agregados mensais atualizados.");
