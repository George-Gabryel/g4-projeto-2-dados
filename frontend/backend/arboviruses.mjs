import { existsSync, readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { isDate } from "../model.mjs";
import { hasNotifierPosition } from "./notification-geography.mjs";
import {
  diseases,
  sinanYear as year,
  sinanCity as city,
  sinanApi,
  hasRecifePosition,
} from "./sinan-source.mjs";

function normalizeUnit(value) {
  return typeof value === "string"
    ? value.trim().replace(/\s+/g, " ").toLocaleUpperCase("pt-BR")
    : "";
}

function facilityCodes(facilities) {
  const names = new Map();
  for (const [code, facility] of Object.entries(facilities)) {
    const name = normalizeUnit(facility.name);
    names.set(name, names.has(name) ? null : code);
  }
  return (value) => {
    const key = normalizeUnit(value);
    if (/^\d{1,7}$/.test(key)) {
      const code = key.padStart(7, "0");
      return Object.hasOwn(facilities, code) ? code : null;
    }
    return names.get(key) ?? null;
  };
}

function readNotifications(path, facilities) {
  if (!existsSync(path)) return { status: "missing", series: {}, unitRows: {} };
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
    const unitRows = {};
    const resolveFacility = facilityCodes(facilities);
    for (const { id, table } of diseases) {
      if (!tables.has(table)) continue;
      const columns = db.prepare("PRAGMA table_info(" + table + ")").all();
      const unit = columns.some((row) => row.name === "unidade_notificadora")
        ? "unidade_notificadora"
        : "NULL";
      const rows = db
        .prepare(
          `
        SELECT substr(dt_notific, 1, 7) AS month, count(*) AS notified,
               max(dt_notific) AS through, ${unit} AS facility,
               sum(CASE WHEN caso_confirmado = 1 THEN 1 ELSE 0 END) AS confirmed
        FROM ${table}
        WHERE nu_ano = ? AND municipio_notificacao = ?
          AND dt_notific >= ? AND dt_notific < ?
          AND date(dt_notific, '+0 days') = dt_notific
        GROUP BY month, facility
        ORDER BY month
      `,
        )
        .all(year, city, year + "-01-01", year + 1 + "-01-01");
      const monthly = new Map();
      unitRows[id] = [];
      for (const { month, through, facility, notified, confirmed } of rows) {
        if (!monthly.has(month))
          monthly.set(month, { month, through, notified: 0, confirmed: 0 });
        const aggregate = monthly.get(month);
        aggregate.notified += notified;
        aggregate.confirmed += confirmed;
        if (through > aggregate.through) aggregate.through = through;
        const code = resolveFacility(facility);
        if (code) unitRows[id].push({ code, month, notified, confirmed });
      }
      series[id] = [...monthly.values()];
    }
    return { status: "loaded", series, unitRows };
  } catch (error) {
    console.error("Falha ao ler o SQLite do Sinan:", error.code || error.name);
    return { status: "unreadable", series: {}, unitRows: {} };
  } finally {
    db?.close();
  }
}

function validTotal({ month, notified, confirmed }) {
  return (
    isDate(month + "-01") &&
    month.startsWith(year + "-") &&
    Number.isSafeInteger(notified) &&
    Number.isSafeInteger(confirmed) &&
    confirmed >= 0 &&
    notified >= confirmed
  );
}

function readSnapshot(snapshotPath) {
  if (!existsSync(snapshotPath)) return null;
  try {
    const snapshot = JSON.parse(readFileSync(snapshotPath, "utf8"));
    if (
      snapshot.city !== city ||
      snapshot.year !== year ||
      snapshot.source !== sinanApi
    )
      throw new Error("Recorte incompatível");
    const series = {};
    const unitRows = {};
    const facilities = Object.fromEntries(
      Object.entries(snapshot.facilities ?? {})
        .filter(
          ([key, row]) =>
            /^\d{7}$/.test(key) &&
            row &&
            typeof row.name === "string" &&
            hasNotifierPosition(row),
        )
        .map(([key, { name, latitude, longitude }]) => [
          key,
          { name, latitude, longitude },
        ]),
    );
    for (const { id } of diseases) {
      const data = snapshot.diseases[id];
      if (!Array.isArray(data?.months)) throw new Error("Série ausente");
      series[id] = data.months.map(({ month, notified, confirmed }) => {
        if (!validTotal({ month, notified, confirmed }))
          throw new Error("Total mensal inválido");
        return { month, notified, confirmed, through: data.through };
      });
      unitRows[id] = (data.byFacility ?? [])
        .filter((row) => Object.hasOwn(facilities, row.code) && validTotal(row))
        .map(({ code, month, notified, confirmed }) => ({
          code,
          month,
          notified,
          confirmed,
        }));
    }
    return {
      status: "snapshot",
      series,
      unitRows,
      facilities,
      capturedAt: snapshot.capturedAt,
    };
  } catch (error) {
    console.error(
      "Falha ao ler os agregados públicos do Sinan:",
      error.code || error.name,
    );
    return null;
  }
}

function notificationSource(dbPath, snapshotPath) {
  const snapshot = readSnapshot(snapshotPath);
  const facilities = snapshot?.facilities ?? {};
  const pipeline = readNotifications(dbPath, facilities);
  if (
    Object.values(pipeline.series).some((rows) => rows.length > 0) ||
    !snapshot
  )
    return { ...pipeline, facilities };
  return snapshot;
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
  const { status, series, capturedAt, facilities, unitRows } =
    notificationSource(dbPath, snapshotPath);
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
    reportMap: {
      facilities,
      unitRows,
      edlSites: edls.filter(hasRecifePosition).map((row) => ({
        code: row.code,
        name: row.name || row.code,
        latitude: row.latitude,
        longitude: row.longitude,
        neighborhood: row.neighborhood,
        quantity: row.quantity,
        installedOn: row.installed_on,
        datePrecision: row.date_precision,
        estimated: row.coordinate_source === "endereco",
      })),
    },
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
