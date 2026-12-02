import { existsSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { isDate } from "../model.mjs";
import { indicators } from "./analytics.mjs";

const year = 2026;
const city = "Recife";
const diseases = [
  { id: "dengue", name: "Dengue", table: "arbo_dengue" },
  { id: "zika", name: "Zika", table: "arbo_zika" },
  { id: "chikungunya", name: "Chikungunya", table: "arbo_chikungunya" },
];

function readNotifications(path) {
  if (!existsSync(path)) return { status: "missing", series: {} };
  let db;
  try {
    db = new DatabaseSync(path, { readOnly: true });
    db.exec("BEGIN");
    const tables = new Set(
      db
        .prepare("SELECT name FROM sqlite_schema WHERE type = 'table'")
        .all()
        .map((row) => row.name),
    );
    const series = {};
    for (const { id, table } of diseases) {
      if (!tables.has(table)) continue;
      series[id] = db
        .prepare(
          `
        SELECT substr(dt_notific, 1, 7) AS month, count(*) AS notified,
               sum(CASE WHEN caso_confirmado = 1 THEN 1 ELSE 0 END) AS confirmed
        FROM ${table}
        WHERE nu_ano = ? AND municipio_notificacao = ?
          AND dt_notific >= ? AND dt_notific < ?
          AND date(dt_notific, '+0 days') = dt_notific
        GROUP BY month
        ORDER BY month
      `,
        )
        .all(year, city, year + "-01-01", year + 1 + "-01-01");
    }
    return { status: "loaded", series };
  } catch (error) {
    console.error("Falha ao ler o SQLite do Sinan:", error.code || error.name);
    return { status: "unreadable", series: {} };
  } finally {
    db?.close();
  }
}

export function arbovirusOverview(path, readings) {
  const { status, series } = readNotifications(path);
  const ovtByMonth = new Map();
  for (const reading of readings) {
    if (reading.imputed || !isDate(reading.collected_on)) continue;
    const month = reading.collected_on.slice(0, 7);
    if (!month.startsWith(year + "-")) continue;
    if (!ovtByMonth.has(month)) ovtByMonth.set(month, []);
    ovtByMonth.get(month).push(reading);
  }
  const months = Array.from({ length: 12 }, (_, index) => {
    const month = year + "-" + String(index + 1).padStart(2, "0");
    const { idv, examined } = indicators(ovtByMonth.get(month) ?? []);
    return {
      month,
      ovt: { idv, examined },
      sinan: Object.fromEntries(
        diseases.map(({ id }) => {
          const row = series[id]?.find((item) => item.month === month);
          return [
            id,
            row ? { notified: row.notified, confirmed: row.confirmed } : null,
          ];
        }),
      ),
    };
  });
  return {
    city,
    year,
    status,
    diseases: diseases.map(({ id, name }) => ({
      id,
      name,
      coverage:
        series[id] === undefined
          ? "missing"
          : series[id].length === 0
            ? "empty"
            : "observed",
    })),
    months,
  };
}
