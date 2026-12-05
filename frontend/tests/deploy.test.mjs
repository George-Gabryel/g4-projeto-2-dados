import test from "node:test";
import assert from "node:assert/strict";
import { createApplication } from "../backend/http.mjs";

async function start(options) {
  const app = createApplication({ dbPath: ":memory:", ...options });
  await new Promise((resolve) => app.server.listen(0, "127.0.0.1", resolve));
  const base = "http://127.0.0.1:" + app.server.address().port;
  const send = (path, body, headers = {}) =>
    fetch(base + path, {
      method: body === undefined ? "GET" : "POST",
      headers: { "Content-Type": "application/json", ...headers },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  const stop = () =>
    new Promise((resolve) =>
      app.server.close(() => {
        app.db.close();
        resolve();
      }),
    );
  return { app, send, stop };
}

test("servidor público só oferece demonstração com ARGOS_PUBLIC_DEMO", async () => {
  const closed = await start({ host: "0.0.0.0", publicDemo: false });
  try {
    assert.equal(closed.app.demoEnabled, false);
    assert.equal((await closed.send("/api/demo", { role: "gestao" })).status, 403);
  } finally {
    await closed.stop();
  }

  const open = await start({ host: "0.0.0.0", publicDemo: true });
  try {
    assert.equal(open.app.demoEnabled, true);
    const config = await (await open.send("/api/config")).json();
    assert.equal(config.demoEnabled, true);
    const login = await open.send("/api/demo", { role: "gestao" });
    assert.equal(login.status, 200);
    const cookie = login.headers.get("set-cookie").split(";")[0];
    const { csrf } = await login.json();
    const created = await open.send(
      "/api/users",
      {
        name: "Pessoa Teste",
        email: "pessoa@teste.local",
        role: "gestao",
        password: "Senha-de-Teste-2026",
      },
      { Cookie: cookie, "X-CSRF-Token": csrf },
    );
    assert.equal(created.status, 403);
  } finally {
    await open.stop();
  }
});
