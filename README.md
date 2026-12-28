# InfinityAI / OrahAI

Local-first AI chat: a Python (stdlib) accounts + chat frontend and AI
engine that run on the operator's own hardware, plus a TypeScript
workspace (Vite/Express) used for development and preview. The live site
is served by the Python stack, not by the TypeScript workspace.

## Canonical tree (audit M16)

`termux-live/` is the canonical, deployable source of truth:

- `termux-live/orahai-accounts/` — accounts/chat frontend + backend.
  This is the complete frontend (auth, connect, settings, admin,
  developer, growth pages included).
- `termux-live/orahai-auto/pwa-v4/` — AI engine + its own PWA shell.

The frontend files at the repo root (`index.html`, `account.js`,
`account.css`, `growth.html`, `growth.js`, `manifest.webmanifest`,
`sw.js`) are a duplicate snapshot of `termux-live/orahai-accounts/`.
They are **incomplete on their own** (they reference auth/settings/
admin/developer files that exist only in the canonical tree) and must
never be deployed by themselves or edited independently: change the
canonical copy, then re-copy. The PWA icons (`icon-192.png`,
`icon-512.png`) currently exist only at the repo root, so a deploy
step must copy them into the canonical tree.

Run the deploy check before any deploy — it verifies that every
referenced file resolves in the canonical tree and that the root
duplicates have not diverged:

```sh
node scripts/check-deploy-tree          # warnings allowed (icons)
node scripts/check-deploy-tree --strict # warnings fail too
```

Other trees:

- `artifacts/ai-chat`, `artifacts/api-server`, `artifacts/mockup-sandbox`
  — TypeScript workspace apps (development/preview; not the live stack).
- `lib/` — shared TypeScript packages (API client/zod schemas, DB,
  OpenAI integration).
- `scripts/` — workspace scripts, incl. `check-deploy-tree` above.

## Environment variables

Names only — see `.env.example`. Never commit values; set them in the
host secret store / local `.env` (gitignored).

- TypeScript workspace: `PORT`, `BASE_PATH`, `NODE_ENV`, `LOG_LEVEL`,
  `DATABASE_URL`, `AI_INTEGRATIONS_OPENAI_API_KEY`,
  `AI_INTEGRATIONS_OPENAI_BASE_URL`, `ORAH_AI_API_KEY`,
  `ORAH_AI_BASE_URL`, `CORS_ALLOWED_ORIGINS` (comma-separated extra
  origins for the api-server; same-origin is always allowed),
  `VITE_ORAHAI_TRANSPORT`, `VITE_ORAHAI_API_BASE`, `VITE_DEV_HOST`,
  `VITE_ALLOWED_HOSTS` (dev-server bind/allowlist overrides).
- Termux-live backend (operator-set on the host): see the
  Termux-live section of `.env.example` (internal token, CF Access,
  device key, model/inference limits, mail/verification flags).
- `ALLOW_POST_MERGE_DB_PUSH=1` opts in to the post-merge DB schema
  push; without it `scripts/post-merge.sh` installs dependencies only.

## Operator security checklist

Repo/code changes cannot close these; the operator owns them:

- [ ] **Private-vs-public decision:** this repo contains the full
      backend source. Either make it private, or consciously accept
      full-source disclosure and harden every endpoint as if its
      design is known (it is). Do not rely on any endpoint, hostname
      or port being obscure.
- [ ] **Internal service token:** the accounts↔engine hop must carry
      an authenticated principal (shared internal token), not trust
      loopback/Host/Origin. Verify guest chat cannot reach owner
      tool intents after any change here.
- [ ] **Cloudflare Access:** every tunnel hostname that reaches an
      owner/admin surface has an Access policy; Access JWT validation
      is wired in and fails closed once `CF_ACCESS_ISSUER` /
      `CF_ACCESS_AUD` / `ORAHAI_OWNER_EMAIL` are set (partial config
      also fails closed). Until they are set the public host is
      owner-password-only with a loud startup warning — set them.
      Note auto-deploy currently excludes `access_guard.py`; remove
      that exclusion only after the env vars are set on the host. Staging
      hostnames are behind Access or off public DNS — never commit
      staging URLs or tunnel/service topology to this repo.
- [ ] **GitHub secret scanning:** enable secret scanning + push
      protection (Settings → Code security). CI also runs gitleaks
      (`.github/workflows/secret-scan.yml`, `.gitleaks.toml`); run
      gitleaks over a fresh clone to cover full history.
- [ ] **Commit identity:** use a GitHub noreply address for future
      commits; treat any email already in public commit metadata as
      public (phishing target), not as a credential to purge history
      over — unless a real credential is ever found in history, in
      which case rotate it first, then purge.
- [ ] **MFA everywhere:** GitHub, the mailbox tied to the owner
      identity, and Cloudflare all have strong MFA; the owner email
      is the Access allowlist identity, so its mailbox is part of
      the security boundary.
- [ ] **Secrets hygiene:** credentials, key registries, tunnel
      tokens, databases and backups live outside the repo (see
      `.gitignore`); review `git status` before any `git add -A`
      from a device that also holds runtime state.

## Dependency hygiene

- No blind upgrades or installs as a "fix": dependency changes go in
  their own reviewed change with the lockfile regenerated and
  typecheck/build run. `pnpm-workspace.yaml` enforces a minimum
  release age and a built-dependencies allowlist — keep both.
- Run a CVE scan before publishing anything from the TypeScript
  workspace (`pnpm audit`, or an OSV scanner over `pnpm-lock.yaml`)
  and record the result; a scan was not run as part of the
  2026-12-28 audit fixes (no install in that environment).
- Known unused surface to prune in a dedicated dependency change
  (with lockfile update): most of the duplicated shadcn/ui component
  sets in `artifacts/ai-chat` and `artifacts/mockup-sandbox`, the
  now-unused `recharts` dependency (its only consumer, the unused
  chart component, was removed), and api-server's unused
  `@workspace/db` / `cookie-parser` dependencies. `DATABASE_URL` is
  only required if the DB package is actually used.
