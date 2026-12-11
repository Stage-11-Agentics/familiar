// familiar-pages: serves single-file HTML talk summaries by unguessable token, plus a
// bearer-authenticated admin API (put, take down, inspect). Storage is one SQLite-backed
// Durable Object (PageStore, bound as STORE); ADMIN_TOKEN is a secret. Rows: objects
// (t/<token>.html and t/<token>.txt), gone (tombstones) and expires (a token's last moment,
// set by each PUT's X-Expires-At; once past, the first read takes the page down for good).
// Auth, token checks and headers live in the Worker, never in the Durable Object.

import { DurableObject } from "cloudflare:workers";

export class PageStore extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.sql = ctx.storage.sql;
    ctx.blockConcurrencyWhile(async () => {
      this.sql.exec("CREATE TABLE IF NOT EXISTS objects(key TEXT PRIMARY KEY, body BLOB NOT NULL, type TEXT NOT NULL, at TEXT NOT NULL)");
      this.sql.exec("CREATE TABLE IF NOT EXISTS gone(token TEXT PRIMARY KEY, at TEXT NOT NULL)");
      this.sql.exec("CREATE TABLE IF NOT EXISTS expires(token TEXT PRIMARY KEY, at INTEGER NOT NULL)");
    });
  }

  // { body: ArrayBuffer, type } or null.
  get(key) {
    const [row] = this.sql.exec("SELECT body, type FROM objects WHERE key = ?", key);
    return row ? { body: row.body, type: row.type } : null;
  }

  // Bytes stored, or null when the token is tombstoned (a taken-down page stays down). Each put
  // sets the token's expiry to `expiresMs`, or clears it when null (a page the speaker has seen).
  put(key, bytes, type, expiresMs = null) {
    const token = key.slice(2, 24);
    return this.ctx.storage.transactionSync(() => {
      if (this.sql.exec("SELECT 1 FROM gone WHERE token = ?", token).toArray().length) return null;
      this.sql.exec("INSERT OR REPLACE INTO objects(key, body, type, at) VALUES (?, ?, ?, ?)", key, bytes, type, new Date().toISOString());
      if (expiresMs === null) this.sql.exec("DELETE FROM expires WHERE token = ?", token);
      else this.sql.exec("INSERT OR REPLACE INTO expires(token, at) VALUES (?, ?)", token, expiresMs);
      return bytes.byteLength;
    });
  }

  // Deletes both pages and tombstones the token; the first takedown time is kept.
  takeDown(token) {
    return this.ctx.storage.transactionSync(() => {
      this.sql.exec("INSERT OR IGNORE INTO gone(token, at) VALUES (?, ?)", token, new Date().toISOString());
      this.sql.exec("DELETE FROM objects WHERE key IN (?, ?)", `t/${token}.html`, `t/${token}.txt`);
      this.sql.exec("DELETE FROM expires WHERE token = ?", token);
      return this.sql.exec("SELECT at FROM gone WHERE token = ?", token).one().at;
    });
  }

  // Gone for good: taken down, or past its expiry (taken down here, on the first read after it).
  isGone(token) {
    if (this.sql.exec("SELECT 1 FROM gone WHERE token = ?", token).toArray().length > 0) return true;
    const [e] = this.sql.exec("SELECT at FROM expires WHERE token = ?", token);
    if (e && Date.now() >= e.at) {
      this.takeDown(token);
      return true;
    }
    return false;
  }

  status(token) {
    const has = (key) => this.sql.exec("SELECT 1 FROM objects WHERE key = ?", key).toArray().length > 0;
    this.isGone(token); // an expiry that has passed takes the page down before it is reported
    const [g] = this.sql.exec("SELECT at FROM gone WHERE token = ?", token);
    const [e] = this.sql.exec("SELECT at FROM expires WHERE token = ?", token);
    return {
      html: has(`t/${token}.html`), txt: has(`t/${token}.txt`), gone: !!g, gone_at: g ? g.at : null,
      expires_at: e ? new Date(e.at).toISOString() : null,
    };
  }
}

const TOKEN = /^[A-Za-z0-9_-]{22}$/;
const MAX_BYTES = 1024 * 1024; // a SQLite row in a Durable Object holds at most 2 MB
const enc = new TextEncoder();

const SECURITY = {
  "X-Robots-Tag": "noindex, nofollow, noarchive",
  "Referrer-Policy": "no-referrer",
  "X-Content-Type-Options": "nosniff",
  "Cache-Control": "no-store",
  "Content-Security-Policy":
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
  "Cross-Origin-Resource-Policy": "same-origin",
};

function respond(body, status, type, head = false) {
  const headers = new Headers(SECURITY);
  headers.set("Content-Type", type);
  return new Response(head ? null : body, { status, headers });
}

const json = (obj, status = 200) => respond(JSON.stringify(obj), status, "application/json");
const fail = (status, error) => json({ ok: false, error }, status);
const html = (text, status, head) =>
  respond(`<!doctype html><meta charset="utf-8"><title>${text}</title><p>${text}</p>`, status, "text/html; charset=utf-8", head);
const NOT_FOUND = "No page here.";
const GONE = "This page was taken down.";

const storeOf = (env) => env.STORE.get(env.STORE.idFromName("pages"));

async function digest(s) {
  return new Uint8Array(await crypto.subtle.digest("SHA-256", enc.encode(s)));
}

async function authorized(request, secret) {
  const m = /^Bearer (.+)$/.exec(request.headers.get("Authorization") || "");
  const [a, b] = await Promise.all([digest(m ? m[1] : ""), digest(secret)]);
  let diff = m ? 0 : 1;
  for (let i = 0; i < a.length; i++) diff |= a[i] ^ b[i];
  return diff === 0;
}

async function servePublic(request, env, token, ext) {
  const head = request.method === "HEAD";
  const plain = ext === "txt";
  const say = (text, status) =>
    plain ? respond(text, status, "text/plain; charset=utf-8", head) : html(text, status, head);
  const store = storeOf(env);
  if (await store.isGone(token)) return say(GONE, 410);
  const obj = await store.get(`t/${token}.${ext}`);
  if (!obj) return say(NOT_FOUND, 404);
  return respond(obj.body, 200, obj.type, head);
}

async function admin(request, env, token, ext) {
  const store = storeOf(env);
  const { method } = request;
  if (method === "PUT") {
    if (Number(request.headers.get("Content-Length")) > MAX_BYTES) return fail(413, "too_large");
    const body = await request.arrayBuffer();
    if (body.byteLength > MAX_BYTES) return fail(413, "too_large");
    // X-Expires-At: the page's last moment, in whole seconds since 1970 (absent: no expiry).
    const raw = request.headers.get("X-Expires-At");
    if (raw !== null && !/^\d{9,11}$/.test(raw.trim())) return fail(400, "bad_expiry");
    const expiresMs = raw === null ? null : Number(raw.trim()) * 1000;
    const key = `t/${token}.${ext}`;
    const type = ext === "txt" ? "text/plain; charset=utf-8" : "text/html; charset=utf-8";
    const bytes = await store.put(key, body, type, expiresMs);
    if (bytes === null) return fail(409, "gone");
    return json({ ok: true, token, key, bytes });
  }
  if (method === "DELETE") return json({ ok: true, token, gone_at: await store.takeDown(token) });
  if (method === "GET") return json({ ok: true, token, ...(await store.status(token)) });
  return fail(405, "method_not_allowed");
}

export default {
  async fetch(request, env) {
    const { pathname } = new URL(request.url);
    const { method } = request;

    let m = /^\/admin\/t\/([^/]+?)(\.txt)?$/.exec(pathname);
    if (m || pathname.startsWith("/admin/")) {
      if (!env.ADMIN_TOKEN) return fail(503, "not_configured");
      if (!(await authorized(request, env.ADMIN_TOKEN))) return fail(401, "unauthorized");
      if (!m || !TOKEN.test(m[1])) return pathname.startsWith("/admin/t/") ? fail(400, "bad_token") : fail(404, "not_found");
      return admin(request, env, m[1], m[2] ? "txt" : "html");
    }

    if (pathname === "/robots.txt" || (m = /^\/t\/([A-Za-z0-9_-]{22})(\.txt)?$/.exec(pathname))) {
      if (method !== "GET" && method !== "HEAD") return respond("Method not allowed", 405, "text/plain; charset=utf-8");
      const head = method === "HEAD";
      if (!m) return respond("User-agent: *\nAllow: /\n", 200, "text/plain; charset=utf-8", head);
      return servePublic(request, env, m[1], m[2] ? "txt" : "html");
    }

    return html(NOT_FOUND, 404, method === "HEAD");
  },
};
