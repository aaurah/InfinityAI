# InfinityAI import — 2026-12-28

Imported into this workspace at Parminder's request. Nothing deployed, pushed, or changed on Termux/GitHub/DNS.

## Sources
- GitHub: `aaurah/InfinityAI` (public, TypeScript, default branch `main`), cloned here.
  HEAD at import: `d16bd49405435404c6f3417974eee97a68701d4f` "Sync live OrahAI frontend" (2026-12-28 20:16 AEDT).
  README states it is a frontend snapshot only — backend, credentials, databases and model weights are not included, and it is not a standalone deployment.
- Live site: https://ai.orahdex.site responded 2026-12-28 ~20:16 AEDT, title "OrahAI — Local intelligence".
- Termux (phone): live frontend+accounts server is `~/orahai-accounts/` (Python stdlib `server.py`, 127.0.0.1:11441, runit service `orahai-accounts`, no git repo).
  Chat/AI engine service is `~/orahai-auto/pwa-v4/server.py` (runit `orahai-auto`) plus Ollama (`ollama serve`), `orahai-growth` (learning/growth), `orahai-accounts`, youtube-studio. Cloudflare tunnels run from the phone (token files not read/copied).

## What was copied from Termux
`termux-live/` (59 files, untracked in this clone):
- `termux-live/orahai-accounts/` — current code files only (server.py, auth/customer/developer/admin/settings/connect frontend+backend files, research-staging/web_intel.py).
- `termux-live/orahai-auto/` — top-level *.py plus `pwa-v4/` current code files (server, hybrid_router, multi_thinking, load_manager, web_intel, reasoning, studio, selfdev, etc.).

Excluded deliberately: databases (`accounts.db`, `trusted-devices.sqlite`, `conversations.db`, `memory.db`), `owner_password.py`, wallet-deps (86M), studio-deps/selfdev workspaces, all `backup-*`/`.bak` copies, logs, pycache, wav/jsonl test files, model weights (`~/local-ai` 724M), keys/tokens/.env (none read).

Transfer: tar.gz (168,879 bytes, sha256 `e8b0cd797644765fa2cb257afb1c8cee052b771474939a2cec6b3b5f798b0254`) via Termux MCP execute_command + base64; checksum verified after transfer; phone temp copy deleted. All 27 imported .py files pass an AST syntax parse (not executed).

## Differences GitHub vs live/Termux
- `index.html`, `account.js`, `account.css`, `growth.*`, `manifest.webmanifest`, `sw.js` in GitHub HEAD are byte-identical to live `~/orahai-accounts/` (synced 2026-12-28 20:16, apparently from Termux `~/infinity-sync.UFv5VE`).
- Icons differ between GitHub and live.
- GitHub snapshot is missing files the live page references: `auth.js`, `connect.js`, `settings.css`, `settings.js`, `admin.html/js`, `developer.html/js/css` — present in `termux-live/orahai-accounts/`.
- Entire Python backend (accounts + pwa-v4 engine) exists only on Termux, now copied to `termux-live/`; it is not in GitHub.
- Repo also contains a Replit/pnpm TypeScript workspace (`artifacts/ai-chat`, `artifacts/api-server`, `artifacts/mockup-sandbox`, `lib/*`) that is not what serves ai.orahdex.site.

## Stack / run (not run here)
- Live: Python 3 stdlib HTTP servers + Ollama local models on Termux; static HTML/CSS/JS frontend; SQLite DBs on phone.
- Repo TS workspace: pnpm, Node 24, TypeScript 5.9, Express 5 api-server, Vite ai-chat, Drizzle/Postgres. `pnpm run typecheck`, `pnpm run build`, `pnpm --filter @workspace/api-server run dev` (per replit.md; dependencies not installed here).
- Env var names referenced in TS code (names only): `DATABASE_URL`, `PORT`, `BASE_PATH`, `LOG_LEVEL`, `NODE_ENV`, `REPL_ID`, `AI_INTEGRATIONS_OPENAI_API_KEY`, `AI_INTEGRATIONS_OPENAI_BASE_URL`, `ORAH_AI_API_KEY`, `ORAH_AI_BASE_URL`. No values were read or copied.

## ChatGPT
No direct ChatGPT access from Muse. If ChatGPT holds newer code not in GitHub/Termux, Parminder needs to paste/export it or have ChatGPT push it to `aaurah/InfinityAI`; everything found in GitHub + Termux is now here.

## Next decision for Parminder
Whether `termux-live/` should be committed to `aaurah/InfinityAI` (making GitHub the full source of truth, still excluding DBs/secrets) or kept local-only in this workspace.

## Public-repo commit redactions (2026-12-28)
Before committing `termux-live/` to the public GitHub repo, secret scan found no credentials. Redacted in the repo copy only (live Termux unchanged): owner email and Cloudflare Access issuer/audience in `pwa-v4/access_guard.py` replaced with env vars `ORAHAI_OWNER_EMAIL`, `CF_ACCESS_ISSUER`, `CF_ACCESS_AUD`. Removed `pwa-v4/ddg-test.html` (saved DuckDuckGo test page with a hidden token field, not backend code).
