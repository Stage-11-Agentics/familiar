// End-to-end test of the familiar-pages Worker under local `wrangler dev` (local Durable Object simulation).
// Never touches Cloudflare. Run via test/run.sh, which sets WRANGLER_BIN and PAGES_DIR.
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { cpSync, mkdirSync, mkdtempSync, rmSync } from "node:fs";
import net from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";

const WRANGLER = process.env.WRANGLER_BIN;
const PAGES_DIR = process.env.PAGES_DIR || path.resolve(import.meta.dirname, "..");
assert.ok(WRANGLER, "WRANGLER_BIN must point at the installed wrangler (use test/run.sh)");

const ADMIN = randomBytes(24).toString("base64url");
const newToken = () => randomBytes(16).toString("base64url"); // 22 chars, like token_urlsafe(16)
const procs = []; // { child, url }
let tmp;

const freePort = () =>
  new Promise((resolve, reject) => {
    const s = net.createServer();
    s.once("error", reject);
    s.listen(0, "127.0.0.1", () => {
      const { port } = s.address();
      s.close(() => resolve(port));
    });
  });

async function startWorker(name, adminToken) {
  // Run from a copy so wrangler's .wrangler/ scratch dir never lands in the repo tree.
  // Starting the same name again reuses its --persist-to dir (a restart).
  const proj = path.join(tmp, name);
  mkdirSync(proj, { recursive: true });
  cpSync(path.join(PAGES_DIR, "src"), path.join(proj, "src"), { recursive: true });
  cpSync(path.join(PAGES_DIR, "wrangler.toml"), path.join(proj, "wrangler.toml"));
  const port = await freePort();
  const inspector = await freePort();
  const args = [
    "dev", "--config", path.join(proj, "wrangler.toml"), "--local",
    "--ip", "127.0.0.1", "--port", String(port), "--inspector-port", String(inspector),
    "--persist-to", path.join(tmp, `${name}-state`),
  ];
  if (adminToken) args.push("--var", `ADMIN_TOKEN:${adminToken}`);
  const child = spawn(WRANGLER, args, {
    cwd: proj,
    stdio: ["ignore", "pipe", "pipe"],
    env: { ...process.env, WRANGLER_LOG_PATH: path.join(tmp, `${name}-logs`), NO_COLOR: "1" },
  });
  let out = "";
  child.stdout.on("data", (d) => (out += d));
  child.stderr.on("data", (d) => (out += d));
  const exited = new Promise((r) => child.once("exit", r));
  const rec = { child, exited, url: `http://127.0.0.1:${port}` };
  procs.push(rec);
  const deadline = Date.now() + 90_000;
  while (Date.now() < deadline) {
    if (child.exitCode !== null) throw new Error(`wrangler exited early:\n${out}`);
    try {
      const r = await fetch(`${rec.url}/robots.txt`);
      if (r.status === 200) return rec;
    } catch {}
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`wrangler did not answer in time:\n${out}`);
}

let BASE, BASE_UNCONFIGURED;

before(async () => {
  tmp = mkdtempSync(path.join(tmpdir(), "pages-worker-test-"));
  const [main, bare] = await Promise.all([startWorker("main", ADMIN), startWorker("bare", null)]);
  BASE = main.url;
  BASE_UNCONFIGURED = bare.url;
});

async function stop({ child, exited }) {
  if (child.exitCode === null) {
    child.kill("SIGTERM");
    const t = setTimeout(() => child.exitCode === null && child.kill("SIGKILL"), 5000);
    await exited;
    clearTimeout(t);
  }
}

after(async () => {
  for (const p of procs) await stop(p);
  if (tmp) rmSync(tmp, { recursive: true, force: true });
});

const auth = { Authorization: `Bearer ${ADMIN}` };
const req = (p, init = {}, base = BASE) => fetch(base + p, { redirect: "manual", ...init });
const put = (p, body, headers = auth) => req(p, { method: "PUT", body, headers });

const SECURITY = {
  "x-robots-tag": "noindex, nofollow, noarchive",
  "referrer-policy": "no-referrer",
  "x-content-type-options": "nosniff",
  "cache-control": "no-store",
  "content-security-policy":
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
  "permissions-policy": "camera=(), microphone=(), geolocation=()",
  "cross-origin-resource-policy": "same-origin",
};
const checkHeaders = (res, label) => {
  for (const [k, v] of Object.entries(SECURITY)) assert.equal(res.headers.get(k), v, `${label}: ${k}`);
};

test("robots.txt is exact, allows crawling, and carries the headers", async () => {
  const r = await req("/robots.txt");
  assert.equal(r.status, 200);
  assert.match(r.headers.get("content-type"), /^text\/plain/);
  assert.equal(await r.text(), "User-agent: *\nAllow: /\n");
  checkHeaders(r, "robots");
});

test("non-token paths are 404 with no listing", async () => {
  const tok = newToken();
  for (const p of ["/", "/t/", "/t", "/t/short", `/t/${tok}x`, `/t/${tok}/`, `/t/${tok}.html`, "/t/" + "!".repeat(22), "/index.html", "/admin", "/gone/" + tok]) {
    const r = await req(p);
    assert.equal(r.status, 404, p);
    assert.match(await r.text(), /No page here\./, p);
    checkHeaders(r, p);
  }
});

test("public routes accept only GET and HEAD", async () => {
  const tok = newToken();
  for (const m of ["POST", "PUT", "DELETE", "PATCH"]) {
    assert.equal((await req(`/t/${tok}`, { method: m })).status, 405, `${m} page`);
    assert.equal((await req(`/t/${tok}.txt`, { method: m })).status, 405, `${m} txt`);
    assert.equal((await req("/robots.txt", { method: m })).status, 405, `${m} robots`);
  }
});

test("unknown token is 404 for html and txt", async () => {
  const tok = newToken();
  const r = await req(`/t/${tok}`);
  assert.equal(r.status, 404);
  assert.match(r.headers.get("content-type"), /^text\/html/);
  assert.match(await r.text(), /No page here\./);
  checkHeaders(r, "404");
  const t = await req(`/t/${tok}.txt`);
  assert.equal(t.status, 404);
  assert.match(await t.text(), /No page here\./);
});

test("admin auth: missing, wrong and malformed credentials are 401; nothing leaks before auth", async () => {
  const tok = newToken();
  for (const headers of [{}, { Authorization: "Bearer nope" }, { Authorization: ADMIN }, { Authorization: `Basic ${ADMIN}` }, { Authorization: "Bearer " }]) {
    for (const [m, p] of [["GET", `/admin/t/${tok}`], ["PUT", `/admin/t/${tok}`], ["DELETE", `/admin/t/${tok}`], ["GET", "/admin/t/bad"], ["POST", `/admin/t/${tok}`]]) {
      const r = await req(p, { method: m, headers, body: m === "PUT" ? "x" : undefined });
      assert.equal(r.status, 401, `${m} ${p} ${JSON.stringify(headers)}`);
      assert.deepEqual(await r.json(), { ok: false, error: "unauthorized" });
      assert.match(r.headers.get("content-type"), /^application\/json/);
      checkHeaders(r, "401");
    }
  }
  // a successful PUT with bad auth must not have stored anything
  assert.equal((await req(`/t/${tok}`)).status, 404);
});

test("admin is closed (503) when ADMIN_TOKEN is not configured, even with a bearer", async () => {
  const tok = newToken();
  for (const headers of [{}, { Authorization: "Bearer " }, { Authorization: "Bearer anything" }]) {
    const r = await req(`/admin/t/${tok}`, { method: "PUT", headers, body: "x" }, BASE_UNCONFIGURED);
    assert.equal(r.status, 503);
    assert.deepEqual(await r.json(), { ok: false, error: "not_configured" });
    checkHeaders(r, "503");
  }
  assert.equal((await req(`/t/${tok}`, {}, BASE_UNCONFIGURED)).status, 404);
});

test("admin bad token is 400 after auth; other methods are 405", async () => {
  for (const p of ["/admin/t/short", `/admin/t/${newToken()}x`, "/admin/t/", `/admin/t/${newToken()}/`, "/admin/t/" + "*".repeat(22)]) {
    for (const m of ["GET", "PUT", "DELETE"]) {
      const r = await req(p, { method: m, headers: auth, body: m === "PUT" ? "x" : undefined });
      assert.equal(r.status, 400, `${m} ${p}`);
      assert.deepEqual(await r.json(), { ok: false, error: "bad_token" });
    }
  }
  for (const m of ["POST", "PATCH"]) {
    const r = await req(`/admin/t/${newToken()}`, { method: m, headers: auth });
    assert.equal(r.status, 405, m);
    assert.equal((await r.json()).ok, false);
  }
});

test("put, serve, HEAD, status: the html page lifecycle", async () => {
  const tok = newToken();
  const page = "<!doctype html><title>Talk</title><h1>Hello ☃</h1>";
  const r = await put(`/admin/t/${tok}`, page);
  assert.equal(r.status, 200);
  assert.match(r.headers.get("content-type"), /^application\/json/);
  checkHeaders(r, "admin put");
  assert.deepEqual(await r.json(), { ok: true, token: tok, key: `t/${tok}.html`, bytes: Buffer.byteLength(page) });

  const g = await req(`/t/${tok}`);
  assert.equal(g.status, 200);
  assert.equal(g.headers.get("content-type"), "text/html; charset=utf-8");
  checkHeaders(g, "200");
  assert.equal(await g.text(), page);

  const h = await req(`/t/${tok}`, { method: "HEAD" });
  assert.equal(h.status, 200);
  assert.equal(h.headers.get("content-type"), "text/html; charset=utf-8");
  checkHeaders(h, "HEAD 200");
  assert.equal((await h.arrayBuffer()).byteLength, 0);

  // overwrite works while not gone
  assert.equal((await put(`/admin/t/${tok}`, page + "<!-- v2 -->")).status, 200);
  assert.ok((await (await req(`/t/${tok}`)).text()).endsWith("<!-- v2 -->"));

  const s = await req(`/admin/t/${tok}`, { headers: auth });
  assert.equal(s.status, 200);
  assert.deepEqual(await s.json(), { ok: true, token: tok, html: true, txt: false, gone: false, gone_at: null, expires_at: null });
  // the txt twin is still absent
  assert.equal((await req(`/t/${tok}.txt`)).status, 404);
});

test("txt route serves text/plain", async () => {
  const tok = newToken();
  const text = "Talk summary\nline two\n";
  const r = await put(`/admin/t/${tok}.txt`, text);
  assert.equal(r.status, 200);
  assert.deepEqual(await r.json(), { ok: true, token: tok, key: `t/${tok}.txt`, bytes: text.length });
  const g = await req(`/t/${tok}.txt`);
  assert.equal(g.status, 200);
  assert.equal(g.headers.get("content-type"), "text/plain; charset=utf-8");
  checkHeaders(g, "txt 200");
  assert.equal(await g.text(), text);
  const h = await req(`/t/${tok}.txt`, { method: "HEAD" });
  assert.equal(h.status, 200);
  assert.equal((await h.arrayBuffer()).byteLength, 0);
  // the html twin is separate
  assert.equal((await req(`/t/${tok}`)).status, 404);
  const s = await (await req(`/admin/t/${tok}`, { headers: auth })).json();
  assert.equal(s.txt, true);
  assert.equal(s.html, false);
});

test("size limit: over 1 MB is 413 and stores nothing; exactly 1 MB is fine", async () => {
  const tok = newToken();
  const over = await put(`/admin/t/${tok}`, "a".repeat(1024 * 1024 + 1));
  assert.equal(over.status, 413);
  assert.equal((await over.json()).ok, false);
  checkHeaders(over, "413");
  assert.equal((await req(`/t/${tok}`)).status, 404);
  const overTxt = await put(`/admin/t/${tok}.txt`, "a".repeat(1024 * 1024 + 1));
  assert.equal(overTxt.status, 413);
  const ok = await put(`/admin/t/${tok}`, "a".repeat(1024 * 1024));
  assert.equal(ok.status, 200);
  assert.equal((await ok.json()).bytes, 1024 * 1024);
});

test("takedown: both pages answer 410, a second DELETE keeps the first gone_at, PUT is 409", async () => {
  const tok = newToken();
  assert.equal((await put(`/admin/t/${tok}`, "<p>secret</p>")).status, 200);
  assert.equal((await put(`/admin/t/${tok}.txt`, "secret")).status, 200);

  const d1 = await req(`/admin/t/${tok}`, { method: "DELETE", headers: auth });
  assert.equal(d1.status, 200);
  checkHeaders(d1, "delete");
  const b1 = await d1.json();
  assert.equal(b1.ok, true);
  assert.equal(b1.token, tok);
  assert.ok(!Number.isNaN(Date.parse(b1.gone_at)), "gone_at is an ISO time");
  assert.equal(new Date(b1.gone_at).toISOString(), b1.gone_at);

  const page = await req(`/t/${tok}`);
  assert.equal(page.status, 410);
  assert.match(page.headers.get("content-type"), /^text\/html/);
  checkHeaders(page, "410");
  const body = await page.text();
  assert.match(body, /This page was taken down\./);
  assert.ok(!body.includes("secret"));
  const txt = await req(`/t/${tok}.txt`);
  assert.equal(txt.status, 410);
  assert.match(await txt.text(), /This page was taken down\./);
  const head = await req(`/t/${tok}`, { method: "HEAD" });
  assert.equal(head.status, 410);
  assert.equal((await head.arrayBuffer()).byteLength, 0);

  await new Promise((r) => setTimeout(r, 1100)); // so a rewritten timestamp would differ
  const d2 = await req(`/admin/t/${tok}`, { method: "DELETE", headers: auth });
  assert.equal(d2.status, 200);
  assert.equal((await d2.json()).gone_at, b1.gone_at);

  for (const suffix of ["", ".txt"]) {
    const p = await put(`/admin/t/${tok}${suffix}`, "again");
    assert.equal(p.status, 409);
    assert.deepEqual(await p.json(), { ok: false, error: "gone" });
  }
  assert.equal((await req(`/t/${tok}`)).status, 410);

  const s = await (await req(`/admin/t/${tok}`, { headers: auth })).json();
  assert.deepEqual(s, { ok: true, token: tok, html: false, txt: false, gone: true, gone_at: b1.gone_at, expires_at: null });
});

test("deleting a token that never existed tombstones it (idempotent)", async () => {
  const tok = newToken();
  const d = await req(`/admin/t/${tok}`, { method: "DELETE", headers: auth });
  assert.equal(d.status, 200);
  assert.equal((await req(`/t/${tok}`)).status, 410);
});

test("pages and takedowns survive a restart of wrangler dev with the same --persist-to dir", async () => {
  const alive = newToken();
  const taken = newToken();
  const page = "<!doctype html><p>persisted \u2603</p>";
  const first = await startWorker("persist", ADMIN);
  assert.equal((await fetch(`${first.url}/admin/t/${alive}`, { method: "PUT", body: page, headers: auth })).status, 200);
  assert.equal((await fetch(`${first.url}/admin/t/${alive}.txt`, { method: "PUT", body: "persisted", headers: auth })).status, 200);
  assert.equal((await fetch(`${first.url}/admin/t/${taken}`, { method: "PUT", body: "x", headers: auth })).status, 200);
  const d = await (await fetch(`${first.url}/admin/t/${taken}`, { method: "DELETE", headers: auth })).json();
  assert.equal((await fetch(`${first.url}/t/${alive}`)).status, 200);

  await stop(first);
  const second = await startWorker("persist", ADMIN);
  assert.notEqual(second.url, first.url);

  const g = await fetch(`${second.url}/t/${alive}`);
  assert.equal(g.status, 200);
  assert.equal(await g.text(), page);
  assert.equal(await (await fetch(`${second.url}/t/${alive}.txt`)).text(), "persisted");
  assert.equal((await fetch(`${second.url}/t/${taken}`)).status, 410);
  assert.equal((await fetch(`${second.url}/admin/t/${taken}`, { method: "PUT", body: "again", headers: auth })).status, 409);
  const again = await (await fetch(`${second.url}/admin/t/${taken}`, { method: "DELETE", headers: auth })).json();
  assert.equal(again.gone_at, d.gone_at);
});

test("expiry: a page past its X-Expires-At answers 410 for good; a later put without one clears it", async () => {
  const now = Math.floor(Date.now() / 1000);
  const past = newToken();
  assert.equal((await put(`/admin/t/${past}`, "<p>old</p>", { ...auth, "X-Expires-At": String(now - 60) })).status, 200);
  assert.equal((await put(`/admin/t/${past}.txt`, "old", { ...auth, "X-Expires-At": String(now - 60) })).status, 200);
  const g = await req(`/t/${past}`);
  assert.equal(g.status, 410);
  checkHeaders(g, "expired");
  assert.equal((await req(`/t/${past}.txt`)).status, 410);
  const s = await (await req(`/admin/t/${past}`, { headers: auth })).json();
  assert.equal(s.gone, true);
  assert.equal(s.html, false);
  assert.equal(s.expires_at, null);
  assert.equal((await put(`/admin/t/${past}`, "<p>again</p>")).status, 409); // down for good, like a takedown

  const future = newToken();
  const until = now + 14 * 86400;
  assert.equal((await put(`/admin/t/${future}`, "<p>new</p>", { ...auth, "X-Expires-At": String(until) })).status, 200);
  assert.equal((await req(`/t/${future}`)).status, 200);
  assert.equal((await (await req(`/admin/t/${future}`, { headers: auth })).json()).expires_at,
    new Date(until * 1000).toISOString());
  assert.equal((await put(`/admin/t/${future}`, "<p>seen</p>")).status, 200); // the speaker saw it: no expiry
  assert.equal((await (await req(`/admin/t/${future}`, { headers: auth })).json()).expires_at, null);

  for (const bad of ["soon", "-5", "1.5", "17650000000000"]) {
    const r = await put(`/admin/t/${newToken()}`, "x", { ...auth, "X-Expires-At": bad });
    assert.equal(r.status, 400, bad);
    assert.equal((await r.json()).error, "bad_expiry");
  }
});
