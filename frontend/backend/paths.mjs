import { fileURLToPath } from "node:url";
import { resolve } from "node:path";

export const FRONTEND_ROOT = fileURLToPath(new URL("../", import.meta.url));
export const REPOSITORY_ROOT = resolve(FRONTEND_ROOT, "..");
export const ANALYSIS_ROOT = resolve(REPOSITORY_ROOT, "argos-analise");
export const HISTORICAL_DB = resolve(ANALYSIS_ROOT, "dados", "argos.db");
export const SINAN_DB =
  process.env.ARGOS_SINAN_DB ||
  resolve(REPOSITORY_ROOT, "saida", "arboviroses.db");
export const SINAN_SNAPSHOT = resolve(
  FRONTEND_ROOT,
  "data",
  "sinan-recife-2026.json",
);
export const OPERATIONAL_DB =
  process.env.ARGOS_DB || resolve(FRONTEND_ROOT, "runtime", "operacional.db");
