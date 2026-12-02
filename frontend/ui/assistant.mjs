import { api } from "./api.mjs";
import { icon } from "./icons.mjs";
import { heading } from "./panels.mjs";

let conversation;

export function renderAssistant(container, { user }) {
  if (conversation?.userId !== user.id)
    conversation = { userId: user.id, messages: [], pending: "", error: "" };
  const session = conversation;
  container.innerHTML =
    heading(
      "Assistente de dados",
      "Faça perguntas sobre as ovitrampas, as EDLs e as notificações de arboviroses do Recife.",
      '<button class="button secondary" type="button" id="assistant-reset">Nova conversa</button>',
    ) +
    `<div class="assistant-grid">
      <section class="assistant-thread" aria-label="Conversa com o Assistente de dados">
        <div class="assistant-log" role="log" aria-label="Mensagens" aria-live="polite"></div>
        <form class="assistant-form">
          <label for="assistant-question">Sua pergunta</label>
          <div class="assistant-composer">
            <textarea id="assistant-question" rows="2" maxlength="1800" placeholder="Ex.: Quantas ovitrampas estão no histórico?" required></textarea>
            <button type="submit" class="button primary" disabled>Enviar ${icon("arrow")}</button>
          </div>
          <p class="assistant-status" role="status"></p>
        </form>
      </section>
      <aside class="assistant-examples" aria-labelledby="assistant-examples-title">
        <h3 id="assistant-examples-title">Perguntas para começar</h3>
        <button type="button" data-question="Quantas ovitrampas distintas e quantas leituras estão no histórico de 2026?">Quantas ovitrampas temos no histórico?</button>
        <button type="button" data-question="Compare o IDV dentro e fora de 400 m da EDL mais próxima.">Como o IDV varia dentro e fora de 400 m?</button>
        <button type="button" data-question="Quantas notificações e quantos casos confirmados de dengue o Recife registrou em 2026?">Quantas notificações de dengue há em 2026?</button>
      </aside>
    </div>`;

  const form = container.querySelector(".assistant-form");
  const log = container.querySelector(".assistant-log");
  const field = form.querySelector("textarea");
  const send = form.querySelector("button");
  const status = form.querySelector(".assistant-status");
  const reset = container.querySelector("#assistant-reset");
  let availability = "Verificando a disponibilidade do assistente…";
  let enabled = false;

  function updateControls() {
    send.disabled = !enabled || Boolean(session.pending) || !field.value.trim();
    reset.disabled = Boolean(session.pending) || (!session.messages.length && !field.value);
    status.textContent = session.pending ? "Consultando os dados…" : session.error || availability;
    status.hidden = !status.textContent;
  }

  function paint() {
    if (!form.isConnected) return;
    log.replaceChildren();
    const display = session.pending
      ? [...session.messages, { role: "user", content: session.pending }]
      : session.messages;
    if (!display.length) {
      const empty = document.createElement("p");
      empty.className = "assistant-empty";
      empty.textContent = "Escolha uma pergunta para começar ou escreva a sua.";
      log.append(empty);
    }
    for (const { role, content, sources } of display) {
      const article = document.createElement("article");
      article.className = "assistant-message";
      article.dataset.role = role;
      const speaker = document.createElement("strong");
      speaker.textContent = role === "user" ? "Você" : "ARGOS";
      const text = document.createElement("p");
      text.textContent = content;
      article.append(speaker, text);
      if (sources?.length) {
        const provenance = document.createElement("small");
        provenance.textContent = "Fonte · " + sources.join(" | ");
        article.append(provenance);
      }
      log.append(article);
    }
    log.scrollTop = log.scrollHeight;
    updateControls();
  }

  session.paint = paint;
  paint();
  api("/api/assistant").then(({ enabled: available }) => {
    enabled = available;
    availability = enabled ? "" : "Assistente ainda não configurado no servidor.";
    updateControls();
  }).catch((error) => {
    availability = error.message;
    updateControls();
  });

  field.addEventListener("input", updateControls);
  for (const button of container.querySelectorAll("[data-question]")) {
    button.onclick = () => {
      field.value = button.dataset.question;
      field.focus();
      updateControls();
    };
  }
  reset.onclick = () => {
    session.messages = [];
    session.error = "";
    field.value = "";
    paint();
    field.focus();
  };
  form.onsubmit = async (event) => {
    event.preventDefault();
    const question = field.value.trim();
    if (!enabled || session.pending || !question) return;
    session.pending = question;
    session.error = "";
    field.value = "";
    paint();
    const userMessage = { role: "user", content: question };
    try {
      const messages = session.messages.slice(-10).map(({ role, content }) => ({
        role,
        content,
      }));
      const { answer, sources } = await api("/api/assistant", {
        method: "POST",
        body: { messages: [...messages, userMessage] },
      });
      session.messages.push(userMessage, { role: "assistant", content: answer, sources });
    } catch (error) {
      session.error = error.message;
      if (form.isConnected && !field.value) field.value = question;
    } finally {
      session.pending = "";
      session.paint();
    }
  };
}
