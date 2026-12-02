import { api, escapeHtml as esc, number, displayDate } from "./api.mjs";

let currentMap;
const ibgeAttribution =
  'Contorno municipal <a href="https://servicodados.ibge.gov.br/api/v3/malhas/municipios/2611606?formato=application/vnd.geo+json&qualidade=minima" target="_blank" rel="noopener">IBGE</a>';
const recifeAttribution =
  'Limites das RPAs <a href="https://dados.recife.pe.gov.br/dataset/mapas-de-limites-e-divisoes-territoriais/resource/44682388-5a26-4190-9138-fd72a1048de1" target="_blank" rel="noopener">Prefeitura do Recife</a>';

export function destroyMap() {
  currentMap?.remove();
  currentMap = null;
}

function streetTiles() {
  return window.L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap contributors",
  });
}

export async function drawArbovirusMap(element, sites, isCurrent) {
  if (!window.L) throw new Error("O componente de mapa não carregou.");
  const geometry = await api("/assets/recife-rpa-wgs84.geojson");
  if (!isCurrent() || !element.isConnected || element.closest("[hidden]"))
    return;

  const map = window.L.map(element, { scrollWheelZoom: false });
  currentMap = map;
  const boundary = window.L.geoJSON(geometry, {
    style: {
      color: "#568399",
      weight: 2,
      fillColor: "#cadee5",
      fillOpacity: 0.14,
    },
    interactive: false,
  }).addTo(map);
  map.attributionControl.addAttribution(recifeAttribution);
  map.fitBounds(boundary.getBounds(), { padding: [18, 18], maxZoom: 14 });

  const streets = streetTiles().addTo(map);
  let tileErrors = 0;
  streets.on("tileerror", () => {
    if (++tileErrors === 3 && map.hasLayer(streets)) map.removeLayer(streets);
  });
  const edls = window.L.layerGroup().addTo(map);
  const radiusLayer = window.L.layerGroup().addTo(map);
  const units = window.L.layerGroup().addTo(map);
  for (const row of sites) {
    const point = [row.latitude, row.longitude];
    const marker = window.L.circleMarker(point, {
      className: "arbovirus-edl-point",
      radius: 4.5,
      color: "#805218",
      fillColor: "#f6b85c",
      weight: 1.1,
      fillOpacity: 0.88,
    }).addTo(edls);
    const date =
      row.datePrecision === "mes"
        ? String(row.installedOn).slice(0, 7).split("-").reverse().join("/")
        : displayDate(row.installedOn);
    marker.bindPopup(
      '<div class="map-popup"><strong>' +
        esc(row.name) +
        "</strong><p>" +
        esc(row.neighborhood) +
        " · " +
        number(row.quantity) +
        " EDLs</p><p>Instalação: " +
        esc(date) +
        "</p>" +
        (row.estimated ? "<p>Posição estimada por endereço</p>" : "") +
        "</div>",
    );
    marker.on("popupopen", () => {
      radiusLayer.clearLayers();
      window.L.circle(point, {
        radius: 400,
        interactive: false,
        color: "#bd7824",
        weight: 2,
        dashArray: "5 5",
        fillOpacity: 0.06,
      }).addTo(radiusLayer);
    });
    marker.on("popupclose", () => radiusLayer.clearLayers());
  }
  map.on("overlayremove", (event) => {
    if (event.layer === edls) radiusLayer.clearLayers();
  });
  window.L.control
    .layers(
      {},
      {
        "Ruas · OpenStreetMap": streets,
        "Locais de EDL": edls,
        "Unidades notificadoras": units,
      },
    )
    .addTo(map);

  return (locations, indicator) => {
    units.clearLayers();
    for (const site of locations) {
      window.L.circleMarker([site.latitude, site.longitude], {
        className: "arbovirus-unit-point",
        radius: Math.min(30, 6 + Math.sqrt(site.count)),
        color: "#164b8c",
        fillColor: "#4b96ef",
        weight: 2,
        fillOpacity: 0.74,
      })
        .bindPopup(
          '<div class="map-popup"><strong>' +
            esc(site.name) +
            "</strong><p>Unidade notificadora · CNES " +
            esc(site.code) +
            "</p><p>" +
            number(site.count) +
            " " +
            esc(site.count === 1 ? indicator.singular : indicator.plural) +
            "</p></div>",
        )
        .addTo(units);
    }
  };
}

export async function drawMap(container, filters, onSelectStation) {
  destroyMap();
  if (!window.L)
    throw new Error("O componente de mapa não carregou. Atualize a página.");
  const mapElement = document.getElementById(container);
  const boundaryData = await api("/assets/recife.geojson");
  const { features } = await api("/api/map?" + new URLSearchParams(filters));
  if (!mapElement?.isConnected) return;
  const map = window.L.map(mapElement, { preferCanvas: true }).setView(
    [-8.055, -34.92],
    12,
  );
  currentMap = map;
  const boundary = window.L.geoJSON(boundaryData, {
    style: {
      color: "#568a9b",
      weight: 2,
      fillColor: "#e2f0ea",
      fillOpacity: 0.9,
    },
    interactive: false,
  }).addTo(map);
  map.attributionControl.addAttribution(ibgeAttribution);
  const tiles = streetTiles();
  let tileErrors = 0;
  tiles.on("tileerror", () => {
    if (tileErrors > 2) {
      map.removeLayer(tiles);
      boundary.addTo(map);
    }
    if (++tileErrors > 2)
      document.getElementById("map-status").textContent =
        "Os pontos estão disponíveis. O mapa de fundo precisa de acesso à internet.";
  });

  const stations = window.L.layerGroup();
  const ovts = window.L.layerGroup();
  const influence = window.L.layerGroup().addTo(map);
  for (const item of features) {
    const station = item.kind === "edl";
    const marker = window.L.circleMarker([item.latitude, item.longitude], {
      radius: station ? 6 : 3.5,
      weight: station ? 2 : 1,
      color: station ? "#f6b85c" : "#0c756f",
      fillColor: station ? "#f6b85c" : "#22c7b5",
      fillOpacity: station ? 0.9 : 0.7,
    });
    const popup = document.createElement("div");
    popup.className = "map-popup";
    popup.innerHTML =
      "<strong>" +
      esc(item.code) +
      "</strong><p>" +
      esc(item.name) +
      "</p><p>DS " +
      esc(item.district) +
      " · " +
      esc(item.neighborhood) +
      "</p><p>" +
      (station
        ? number(item.quantity) + " estações neste local"
        : "IDV histórico " +
          number(item.summary.idv, 2) +
          " · IDV da operação " +
          number(item.operationalSummary.idv, 2)) +
      "</p><p>Coordenada " +
      (item.coordinate_source === "endereco"
        ? "estimada por endereço"
        : esc(item.coordinate_source)) +
      "</p><p>Instalação " +
      displayDate(item.installed_on) +
      "</p>";
    if (station) {
      const button = document.createElement("button");
      button.textContent = "Analisar esta EDL";
      button.type = "button";
      button.onclick = () => onSelectStation(item.id);
      popup.append(button);
    }
    marker.bindPopup(popup);
    marker.on("click", () => {
      if (!station) return;
      influence.clearLayers();
      for (const [radius, color] of [
        [400, "#e8aa48"],
        [300, "#208d83"],
      ]) {
        window.L.circle([item.latitude, item.longitude], {
          radius,
          color,
          weight: 2,
          fillOpacity: 0.06,
        }).addTo(influence);
      }
    });
    marker.addTo(station ? stations : ovts);
  }
  stations.addTo(map);
  ovts.addTo(map);
  window.L.control
    .layers(
      { "Recife · contorno IBGE": boundary, "Ruas · OpenStreetMap": tiles },
      {
        "Locais de EDL": stations,
        Ovitrampas: ovts,
        "Raios de 300 e 400 m": influence,
      },
    )
    .addTo(map);
  document.getElementById("map-status").textContent =
    number(features.filter((row) => row.kind === "ovt").length) +
    " OVTs e " +
    number(features.filter((row) => row.kind === "edl").length) +
    " locais de EDL com posição neste recorte.";
  const points = features.map((row) => [row.latitude, row.longitude]);
  if (points.length)
    map.fitBounds(window.L.latLngBounds(points), {
      padding: [20, 20],
      maxZoom: 15,
    });
  setTimeout(() => map.invalidateSize(), 0);
}
