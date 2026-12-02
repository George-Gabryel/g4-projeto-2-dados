export const sinanYear = 2026;
export const sinanCity = "Recife";
export const sinanCityCode = "261160";
export const sinanApi = "https://apidadosabertos.saude.gov.br/arboviroses";
export const cnesApi =
  "https://apidadosabertos.saude.gov.br/cnes/estabelecimentos";

export function hasRecifePosition({ latitude, longitude }) {
  return (
    Number.isFinite(latitude) &&
    Number.isFinite(longitude) &&
    latitude >= -8.2 &&
    latitude <= -7.8 &&
    longitude >= -35.1 &&
    longitude <= -34.8
  );
}

// Classificações usadas pelo pipeline em src/arbo_transform.py.
export const diseases = [
  {
    id: "dengue",
    name: "Dengue",
    table: "arbo_dengue",
    endpoint: "dengue",
    confirmed: [10, 11, 12],
  },
  {
    id: "zika",
    name: "Zika",
    table: "arbo_zika",
    endpoint: "zikavirus",
    confirmed: [1],
  },
  {
    id: "chikungunya",
    name: "Chikungunya",
    table: "arbo_chikungunya",
    endpoint: "chikungunya",
    confirmed: [13],
  },
];
