import { api, escapeHtml as esc, number } from "./api.mjs";
import { cards, heading } from "./panels.mjs";
import { drawMunicipalMap } from "./map.mjs";

const monthFormat = new Intl.DateTimeFormat("pt-BR", {
  month: "long",
  timeZone: "UTC",
});
const monthName = (month) =>
  monthFormat.format(new Date(month + "-01T00:00:00Z"));
const selection = { disease: "dengue", metric: "notified", month: "" };

function plotCell(value, max, digits) {
  if (value === null) return "<td>—</td>";
  return `<td class="arbovirus-value"><div>
    <span class="bar-track" aria-hidden="true"><i style="width:${(100 * value) / max}%"></i></span>
    <strong>${number(value, digits)}</strong>
  </div></td>`;
}

function monthlyComparison(months, disease, metric, selectedMonth) {
  const countMax = Math.max(
    1,
    ...months.map((row) => row.sinan[disease.id]?.[metric] ?? 0),
  );
  const idvMax = Math.max(1, ...months.map((row) => row.ovt.idv ?? 0));
  const rows = months
    .map(
      ({ month, ovt, sinan }) => `
    <tr${selectedMonth === month ? ' class="selected-month"' : ""}>
      <th scope="row">${esc(monthName(month))}</th>
      ${plotCell(sinan[disease.id]?.[metric] ?? null, countMax, 0)}
      ${plotCell(ovt.idv, idvMax, 2)}
      <td>${ovt.examined ? number(ovt.examined) : "—"}</td>
    </tr>`,
    )
    .join("");
  return `
    <div class="table-wrap" tabindex="0" role="region" aria-label="Comparação mensal do Sinan com ovitrampas">
      <table class="arbovirus-table"><thead><tr>
        <th scope="col">Mês</th>
        <th scope="col">${esc(disease.name)} · ${metric === "confirmed" ? "Confirmados" : "Notificações"}</th>
        <th scope="col">IDV · ovos por leitura</th>
        <th scope="col">Leituras examinadas</th>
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
      "Compare as notificações do Sinan e as leituras de ovitrampas por mês em Recife.",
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
      <h3>Recife no mapa</h3>
      <div class="arbovirus-map-layout">
        <div class="arbovirus-map" role="region" aria-label="Limite municipal do Recife"></div>
        <aside class="map-explainer">
          <h4>Município de notificação</h4>
          <p id="arbovirus-map-summary" role="status"></p>
          <p>O recorte disponível para análise é municipal. As notificações podem incluir pessoas que moram fora de Recife.</p>
          <button class="button secondary" type="button" data-view="map">Ver mapa de OVTs e EDLs</button>
        </aside>
      </div>
    </section>
    <section class="chart-panel">
      <h3>Comparação mensal · ${data.year}</h3>
      <div id="arbovirus-comparison"></div>
      <p>Sinan por data de notificação e OVT por data de coleta, com contagens observadas de ovos. Cada coluna tem sua própria escala. Os traços indicam meses sem dados no arquivo disponível. A comparação descreve tendências no tempo.</p>
    </section>`;

  const find = (selector) => container.querySelector(selector);
  for (const [key, value] of Object.entries(selection)) {
    find(`[name="${key}"]`).value = value;
  }
  const messages = {
    missing:
      "O arquivo do pipeline do Sinan ainda não está disponível. As leituras históricas de ovitrampas já aparecem na comparação.",
    unreadable:
      "O arquivo do Sinan está indisponível para leitura. Tente atualizar os dados após a próxima carga.",
    loaded:
      "Totais do arquivo local do Sinan. A carga é incremental e a cobertura pode variar por doença e mês.",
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
    find("#arbovirus-totals").innerHTML = cards(
      data.diseases.map(({ id, name, coverage }) => {
        const count = countIn(relevantMonths, id, metric);
        return {
          label: name,
          value: number(count),
          note:
            count !== null
              ? indicator + " · " + period
              : coverage === "missing"
                ? "Tabela ainda indisponível"
                : "Sem registros no recorte",
        };
      }),
    );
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
