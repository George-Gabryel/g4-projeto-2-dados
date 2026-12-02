import { api, displayDate, escapeHtml as esc, number } from "./api.mjs";
import { cards, heading } from "./panels.mjs";
import { drawMunicipalMap } from "./map.mjs";

const monthFormat = new Intl.DateTimeFormat("pt-BR", {
  month: "long",
  timeZone: "UTC",
});
const monthName = (month) =>
  monthFormat.format(new Date(month + "-01T00:00:00Z"));
const selection = { disease: "dengue", metric: "confirmed", month: "" };

function plotCell(value, max) {
  if (value === null) return "<td>—</td>";
  return `<td class="arbovirus-value"><div>
    <span class="bar-track" aria-hidden="true"><i style="width:${(100 * value) / max}%"></i></span>
    <strong>${number(value)}</strong>
  </div></td>`;
}

function monthlyComparison(months, disease, metric, selectedMonth) {
  const countMax = Math.max(
    1,
    ...months.map((row) => row.sinan[disease.id]?.[metric] ?? 0),
  );
  const edlMax = Math.max(1, ...months.map((row) => row.edl?.stations ?? 0));
  const rows = months
    .map(
      ({ month, edl, sinan }) => `
    <tr${selectedMonth === month ? ' class="selected-month"' : ""}>
      <th scope="row">${esc(monthName(month))}</th>
      ${plotCell(edl?.stations ?? null, edlMax)}
      ${plotCell(sinan[disease.id]?.[metric] ?? null, countMax)}
      <td>${number(edl?.sites)}</td>
    </tr>`,
    )
    .join("");
  return `
    <div class="table-wrap" tabindex="0" role="region" aria-label="Comparação mensal de EDLs e arboviroses">
      <table class="arbovirus-table"><thead><tr>
        <th scope="col">Mês</th>
        <th scope="col">EDLs instaladas</th>
        <th scope="col">${esc(disease.name)} · ${metric === "confirmed" ? "Casos confirmados" : "Notificações"}</th>
        <th scope="col">Locais de instalação</th>
      </tr></thead><tbody>${rows}</tbody></table>
    </div>`;
}

function countIn(rows, disease, metric) {
  const available = rows.filter((row) => row.sinan[disease] !== null);
  if (!available.length) return null;
  return available.reduce((sum, row) => sum + row.sinan[disease][metric], 0);
}

export async function renderArboviruses(container, context) {
  const data = await api("/api/arboviroses");
  if (!context.isCurrent() || container.hidden) return;

  container.innerHTML =
    heading(
      "Arboviroses",
      "Compare as instalações de EDLs com os registros de dengue, zika e chikungunya em Recife.",
    ) +
    `
    <div class="area-filters">
      <label>Doença em análise<select name="disease">
        ${data.diseases.map(({ id, name }) => `<option value="${esc(id)}">${esc(name)}</option>`).join("")}
      </select></label>
      <label>Indicador do Sinan<select name="metric">
        <option value="notified">Notificações</option>
        <option value="confirmed">Casos confirmados</option>
      </select></label>
      <label>Período dos totais e do mapa<select name="month">
        <option value="">${data.year} · Todos os meses</option>
        ${data.months.map(({ month }) => `<option value="${esc(month)}">${esc(monthName(month))}</option>`).join("")}
      </select></label>
      <button type="button" class="button secondary" id="arbovirus-refresh">Atualizar dados</button>
    </div>
    <p class="data-note" id="arbovirus-status"></p>
    <div id="arbovirus-totals"></div>
    <section class="chart-panel">
      <h3>Instalações de EDL × arboviroses · ${data.year}</h3>
      <div id="arbovirus-comparison"></div>
      <p>${number(data.edlCoverage.undatedSites)} locais de EDL ficaram fora da série por falta de data.
      A comparação inclui ${number(data.edlCoverage.monthOnlySites)} locais com apenas o mês conhecido.
      Cada coluna usa sua própria escala e os traços indicam falta de dados.
      A série descreve o que foi registrado em cada mês. A avaliação de eficácia exige controlar outros fatores, como sazonalidade.</p>
    </section>
    <section class="chart-panel">
      <h3>Recife no mapa</h3>
      <div class="arbovirus-map-layout">
        <div class="arbovirus-map" role="region" aria-label="Limite municipal do Recife"></div>
        <aside class="map-explainer">
          <h4>Município de notificação</h4>
          <p id="arbovirus-map-summary" role="status"></p>
          <p id="arbovirus-edl-summary"></p>
          <p>O recorte disponível para análise é municipal. As notificações podem incluir pessoas que moram fora de Recife.</p>
          <button class="button secondary" type="button" data-view="map">Ver mapa de OVTs e EDLs</button>
        </aside>
      </div>
    </section>`;

  const find = (selector) => container.querySelector(selector);
  for (const [key, value] of Object.entries(selection)) {
    find(`[name="${key}"]`).value = value;
  }
  const messages = {
    missing:
      "A fonte do Sinan está indisponível. A série de instalações de EDL segue disponível.",
    unreadable:
      "O arquivo do Sinan está indisponível para leitura. Tente atualizar os dados após a próxima carga.",
    loaded:
      "Fonte: backup do Sinan gerado pelo pipeline. A cobertura pode variar por doença e mês.",
    snapshot:
      "Fonte: API de Dados Abertos do Ministério da Saúde. Totais mensais baixados em " +
      displayDate(data.capturedAt) +
      ".",
  };
  find("#arbovirus-status").textContent = messages[data.status];

  let updateMap;
  function renderSelection() {
    const { disease: diseaseId, metric, month: selectedMonth } = selection;
    const disease = data.diseases.find(({ id }) => id === diseaseId);
    const relevantMonths = selectedMonth
      ? data.months.filter(({ month }) => month === selectedMonth)
      : data.months;
    const period = selectedMonth
      ? monthName(selectedMonth) + " de " + data.year
      : String(data.year);
    const indicator =
      metric === "confirmed" ? "casos confirmados" : "notificações";
    const edlMonths = relevantMonths.filter((row) => row.edl !== null);
    const edlCount = edlMonths.length
      ? edlMonths.reduce((sum, row) => sum + row.edl.stations, 0)
      : null;
    const siteCount = edlMonths.reduce((sum, row) => sum + row.edl.sites, 0);
    find("#arbovirus-totals").innerHTML = cards([
      ...data.diseases.map(({ id, name, coverage, through }) => {
        const count = countIn(relevantMonths, id, metric);
        return {
          label: name,
          value: number(count),
          note:
            count !== null
              ? indicator +
                (selectedMonth
                  ? " · " + period
                  : " · até " + displayDate(through))
              : coverage === "missing"
                ? "Tabela ainda indisponível"
                : "Sem registros no recorte",
        };
      }),
      {
        label: "EDLs instaladas",
        value: number(edlCount),
        note:
          edlCount === null
            ? "Período fora da série de instalações"
            : number(siteCount) + " locais com data · " + period,
      },
    ]);
    const total = countIn(relevantMonths, disease.id, metric);
    const mapLabel =
      disease.name +
      " · " +
      period +
      " · " +
      (total === null
        ? "sem dados disponíveis"
        : number(total) + " " + indicator);
    find("#arbovirus-map-summary").textContent = mapLabel;
    find("#arbovirus-edl-summary").textContent =
      edlCount === null
        ? "Instalações de EDL indisponíveis neste período."
        : number(edlCount) +
          " EDLs instaladas em " +
          number(siteCount) +
          " locais no recorte.";
    updateMap?.(mapLabel, total !== null);
    find("#arbovirus-comparison").innerHTML = monthlyComparison(
      data.months,
      disease,
      metric,
      selectedMonth,
    );
  }

  find(".area-filters").addEventListener("change", (event) => {
    selection[event.target.name] = event.target.value;
    renderSelection();
  });
  find("#arbovirus-refresh").onclick = () => context.navigate("arboviruses");
  renderSelection();
  const mapElement = find(".arbovirus-map");
  try {
    updateMap = await drawMunicipalMap(mapElement, context.isCurrent);
    if (updateMap) renderSelection();
  } catch {
    if (!context.isCurrent() || !mapElement.isConnected) return;
    mapElement.textContent = "Não foi possível carregar o contorno do Recife.";
  }
}
