import test from "node:test";
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { createApplication } from "../backend/http.mjs";
import { createAssistant } from "../backend/assistant.mjs";
import { HISTORICAL_DB, REPOSITORY_ROOT, SINAN_DB, SINAN_SNAPSHOT } from "../backend/paths.mjs";

test("o chat exige sessão, perfil analítico e CSRF", async () => {
  const question = { messages: [{ role: "user", content: "Quantas OVTs?" }] };
  const expected = { answer: "2.871 ovitrampas", sources: ["Histórico do ARGOS"] };
  const app = createApplication({
    dbPath: ":memory:",
    assistant: {
      enabled: true,
      async ask(input) {
        assert.deepEqual(input, question);
        return expected;
      },
    },
  });
  await new Promise((resolve) => app.server.listen(0, app.host, resolve));
  const base = `http://${app.host}:${app.server.address().port}`;
  const send = (path, body, headers = {}) => fetch(base + path, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify(body),
  });
  try {
    assert.equal((await send("/api/assistant", question)).status, 401);
    for (const role of ["campo", "gestao", "diretoria"]) {
      const demo = await send("/api/demo", { role });
      const cookie = demo.headers.get("set-cookie").split(";")[0];
      const { csrf } = await demo.json();
      const headers = { Cookie: cookie, "X-CSRF-Token": csrf };
      const settings = await fetch(base + "/api/assistant", { headers });
      if (role === "campo") {
        assert.equal(settings.status, 403);
        assert.equal((await send("/api/assistant", question, headers)).status, 403);
        continue;
      }
      assert.deepEqual(await settings.json(), { enabled: true });
      const noCsrf = await send("/api/assistant", question, { Cookie: cookie });
      assert.equal(noCsrf.status, 403);
      const result = await send("/api/assistant", question, headers);
      assert.equal(result.status, 200);
      assert.deepEqual(await result.json(), expected);
    }
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
    app.db.close();
  }
});

test("o assistente valida o histórico e funciona com a chave ausente", async () => {
  const disabled = createAssistant({}, { apiKey: "" });
  assert.equal(disabled.enabled, false);
  await assert.rejects(() => disabled.ask({}), { status: 503 });
  const enabled = createAssistant({}, { apiKey: "chave-simulada" });
  await assert.rejects(
    () => enabled.ask({ messages: [{ role: "system", content: "Configuração" }] }),
    { status: 400 },
  );
});

const python = resolve(
  REPOSITORY_ROOT,
  ".venv-assistente",
  process.platform === "win32" ? "Scripts/python.exe" : "bin/python",
);
test("o assistente devolve a consulta estruturada do FastMCP à OpenAI", {
  skip: !process.env.ARGOS_MCP_PYTHON && !existsSync(python),
}, async () => {
  let toolResult;
  let saved;
  const assistant = createAssistant({
    historicalPath: HISTORICAL_DB, sinanPath: SINAN_DB, snapshotPath: SINAN_SNAPSHOT,
  }, {
    apiKey: "chave-simulada",
    async fetcher(_url, { body }) {
      const request = JSON.parse(body);
      saved = request.store;
      const result = request.input.find(({ type }) => type === "function_call_output");
      if (!result) {
        return Response.json({ output: [{
          type: "function_call", name: "indicadores_ovt", arguments: "{}", call_id: "ovt_2026",
        }] });
      }
      toolResult = JSON.parse(result.output);
      return Response.json({ output: [{
        type: "message", content: [{ type: "output_text", text: "2.871 ovitrampas" }],
      }] });
    },
  });
  const reply = await assistant.ask({ messages: [{ role: "user", content: "Quantas OVTs?" }] });
  assert.equal(saved, false);
  assert.equal(toolResult?.dados?.[0]?.ovts_distintas, 2871);
  assert.deepEqual(reply, {
    answer: "2.871 ovitrampas",
    sources: ["ARGOS · histórico de ovitrampas (argos.db)"],
  });
});
