import { escapeHtml as esc } from "./api.mjs";

const titles = {
  c1: "Indicadores por distância da EDL e distrito",
  c2: "Indicadores por distância da EDL e ciclo",
  c3: "Evolução dos indicadores por distrito",
  c4: "Evolução dos indicadores por bairro",
  c5: "Ranking histórico de bairros",
  c6: "Série histórica e instalações das EDLs",
};

export function historicalChart(id, filter = "") {
  const query = new URLSearchParams({ grafico: id });
  if (filter) query.set("filtro", filter);
  return (
    '<iframe class="historical-chart" title="' +
    esc(titles[id]) +
    '" src="/analysis-files/graficos/barras_com_filtros.html?' +
    esc(query) +
    '" loading="lazy"></iframe>'
  );
}

window.addEventListener("message", (event) => {
  if (event.origin !== window.location.origin) return;
  const { type, height } = event.data ?? {};
  if (type !== "argos-chart-height" || !Number.isFinite(height) || height <= 0)
    return;
  for (const frame of document.querySelectorAll(".historical-chart")) {
    if (frame.contentWindow === event.source) {
      frame.style.height = Math.ceil(height) + "px";
      break;
    }
  }
});
