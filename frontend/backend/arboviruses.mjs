import { existsSync, readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { isDate } from "../model.mjs";
import {
  diseases,
  sinanYear as year,
  sinanCity as city,
  sinanApi,
} from "./sinan-source.mjs";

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
               max(dt_notific) AS through,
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

function notificationSource(dbPath, snapshotPath) {
  const pipeline = readNotifications(dbPath);
  if (
    Object.values(pipeline.series).some((rows) => rows.length > 0) ||
    !existsSync(snapshotPath)
  )
    return pipeline;
  try {
    const snapshot = JSON.parse(readFileSync(snapshotPath, "utf8"));
    if (
      snapshot.city !== city ||
      snapshot.year !== year ||
      snapshot.source !== sinanApi
    )
      throw new Error("Recorte incompatível");
    const series = {};
    for (const { id } of diseases) {
      const data = snapshot.diseases[id];
      if (!Array.isArray(data?.months)) throw new Error("Série ausente");
      series[id] = data.months.map(({ month, notified, confirmed }) => {
        if (
          !isDate(month + "-01") ||
          !month.startsWith(year + "-") ||
          !Number.isSafeInteger(notified) ||
          !Number.isSafeInteger(confirmed) ||
          confirmed < 0 ||
          notified < confirmed
        )
          throw new Error("Total mensal inválido");
        return { month, notified, confirmed, through: data.through };
      });
    }
    return { status: "snapshot", series, capturedAt: snapshot.capturedAt };
  } catch (error) {
    console.error(
      "Falha ao ler os agregados públicos do Sinan:",
      error.code || error.name,
    );
    return pipeline;
  }
}

function installations(edls) {
  const byMonth = new Map();
  let undatedSites = 0;
  let monthOnlySites = 0;
  for (const row of edls) {
    if (
      !isDate(row.installed_on) ||
      !["mes", "dia"].includes(row.date_precision)
    ) {
      undatedSites++;
      continue;
    }
    const month = row.installed_on.slice(0, 7);
    if (!month.startsWith(year + "-")) continue;
    if (row.date_precision === "mes") monthOnlySites++;
    if (!byMonth.has(month)) byMonth.set(month, { stations: 0, sites: 0 });
    const totals = byMonth.get(month);
    totals.sites++;
    totals.stations += row.quantity;
  }
  const covered = [...byMonth.keys()].sort();
  return {
    byMonth,
    coverage: {
      undatedSites,
      monthOnlySites,
      firstMonth: covered[0] ?? null,
      lastMonth: covered.at(-1) ?? null,
    },
  };
}

export function arbovirusOverview(dbPath, snapshotPath, edls) {
  const { status, series, capturedAt } = notificationSource(
    dbPath,
    snapshotPath,
  );
  const { byMonth, coverage } = installations(edls);
  const months = Array.from({ length: 12 }, (_, index) => {
    const month = year + "-" + String(index + 1).padStart(2, "0");
    return {
      month,
      edl:
        coverage.firstMonth &&
        month >= coverage.firstMonth &&
        month <= coverage.lastMonth
          ? (byMonth.get(month) ?? { stations: 0, sites: 0 })
          : null,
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
    capturedAt,
    edlCoverage: coverage,
    diseases: diseases.map(({ id, name }) => ({
      id,
      name,
      through: series[id]?.at(-1)?.through ?? null,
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
