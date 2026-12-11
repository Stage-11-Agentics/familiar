# familiar-pages

A Cloudflare Worker that serves single-file HTML talk summaries from a SQLite-backed Durable Object (class `PageStore`, binding `STORE`, migration tag `v1`), found only by an unguessable 22-character token (`secrets.token_urlsafe(16)`). It never lists anything and tells crawlers to stay away (noindex headers, `Cache-Control: no-store`, strict CSP). A page taken down gets a permanent tombstone and answers 410 forever.

Storage: one Durable Object instance (`idFromName("pages")`) with two SQLite tables: `objects(key, body, type, at)` for `t/<token>.html` and `t/<token>.txt` (separate rows), and `gone(token, at)` for takedown tombstones. Auth, token checks and headers live in the Worker, not the Durable Object. A SQLite row holds at most 2 MB, so pages are limited to 1 MB.

## Routes

Public (GET and HEAD only, otherwise 405):

| Route | Result |
|---|---|
| `/t/<token>` | 200 HTML, 410 "This page was taken down." if tombstoned, else 404 "No page here." |
| `/t/<token>.txt` | the same, as `text/plain` |
| `/robots.txt` | `User-agent: *\nAllow: /\n` (no Disallow, so crawlers see the noindex) |
| anything else | 404 "No page here." |

Admin (`Authorization: Bearer <ADMIN_TOKEN>`; 503 `not_configured` if the secret is unset, 401 `unauthorized` if wrong, 400 `bad_token` for a malformed token):

| Route | Result |
|---|---|
| `PUT /admin/t/<token>` | store the HTML body (max 1 MB = 1,048,576 bytes, else 413); 409 `gone` if taken down; 200 `{ok,token,key,bytes}`. `X-Expires-At: <seconds since 1970>` sets the token's last moment (past it, the first read takes the page down for good: 410); no header clears it; anything else is 400 `bad_expiry` |
| `PUT /admin/t/<token>.txt` | the same for the text twin |
| `DELETE /admin/t/<token>` | delete both objects, write the tombstone (first time is kept); 200 `{ok,token,gone_at}`; idempotent |
| `GET /admin/t/<token>` | 200 `{ok,token,html,txt,gone,gone_at,expires_at}` |

## Test

```
bash cloudflare/pages/test/run.sh
```

Installs the pinned wrangler into `~/.cache/familiar/pages-worker/` (not the repo), starts `wrangler dev --local` on free ports with a temp `--persist-to` state dir and a random `ADMIN_TOKEN`, runs `node --test`, then stops wrangler and deletes the temp dir. Needs node >= 20 and npm network on first run. It never contacts Cloudflare.

## Deploy

Run from `cloudflare/pages/` with the pinned wrangler (`~/.cache/familiar/pages-worker/node_modules/.bin/wrangler`) logged in to the right Cloudflare account.

1. Set the admin secret (paste a long random value, keep it for the uploader): `wrangler secret put ADMIN_TOKEN`
2. `wrangler.toml` already routes the custom domain `pages.example.org`, with workers.dev off.
3. Deploy: `wrangler deploy`. The first deploy applies migration `v1`, which creates the SQLite-backed Durable Object class `PageStore`. No bucket or other resource is needed; the API token only needs Workers Scripts Edit.
4. Check: `curl -i https://pages.example.org/robots.txt` returns 200, and `curl -i https://pages.example.org/` returns 404.
