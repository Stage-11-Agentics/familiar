# Familiar Lens (G2)

A plugin for Even Realities G2 glasses, run inside the Even Hub app, that shows a live Familiar session's cards in the
lens. It records nothing; all it sends back is the wearer's verdicts (`react`: keep a card, accept or dismiss a
proposal).

- `src/lens.ts` is the core. It follows one session over the server's WebSocket and decides what the lens shows: a
  pager over the session's cards (newest on top), proposals over it, and "off the record" over everything. It uses
  neither the Even Hub SDK nor the DOM, so it runs under Node too.
- `src/main.ts` wires the core to the glasses through the Even Hub SDK bridge and reports the wearer's gestures
  (swipe up for a newer card, swipe down for an older one; click keeps a card or accepts a proposal, a swipe on a
  proposal dismisses it).
- `probe/` drives the built core from Node with a recording bridge.
- The seam is `PROTOCOL.md`, "The lens (G2)".

## Connecting to a server

The lens connects to a Familiar server's WebSocket, `wss://<host>:<port>/ws`, and follows one session (`latest` by
default). It reads the server URL and session from, in order:

1. `?server=` and `?session=` on the plugin's URL;
2. the values stored on the bridge under `familiar.server` and `familiar.session`;
3. the defaults in `src/main.ts` (`DEFAULT_SERVER`, a placeholder host).

The glasses only reach hosts the plugin declares: put your server's origin in `permissions` → `whitelist` in
`app.json` before packing.

## Build

```bash
npm ci
npm run build   # type check, the page, and dist/lens.mjs for the probe
npm run pack    # an Even Hub package (needs the evenhub CLI)
```
