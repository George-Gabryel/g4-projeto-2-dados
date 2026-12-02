import { escapeHtml as esc } from "./api.mjs";

const figures = {
  insideOutside: {
    file: "g4_dentro_fora_por_ds.png",
    title: "IDV dentro e fora de 400 m por distrito",
    height: 494,
  },
  districts: {
    file: "g5_idv_por_ds.png",
    title: "Comparação do IDV entre distritos",
    height: 494,
  },
  difference: {
    file: "g7_diferenca_dentro_fora_ds.png",
    title: "Diferença de IDV dentro e fora de 400 m por distrito",
    height: 494,
  },
  missingResults: {
    file: "g9_sem_resultado_por_ciclo.png",
    title: "Leituras sem resultado por ciclo",
    height: 468,
  },
};

export function historicalFigure(id) {
  const { file, title, height } = figures[id];
  const src = "/analysis-files/graficos/" + encodeURIComponent(file);
  return `<section class="chart-panel historical-figure">
    <h3>${esc(title)}</h3>
    <figure>
      <a href="${src}" target="_blank" rel="noopener"
         aria-label="Abrir em nova aba — ${esc(title)}">
        <img src="${src}" width="1040" height="${height}"
             alt="${esc(title)}" loading="lazy">
      </a>
      <figcaption>
        <span>Histórico consolidado · ciclos 1 a 12 de 2026</span>
        <a class="button secondary" href="${src}?download=1"
           aria-label="Baixar PNG — ${esc(title)}">Baixar PNG</a>
      </figcaption>
    </figure>
  </section>`;
}
