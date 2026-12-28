# InfinityAI import — 2026-12-28 (trimmed)

Historical note, trimmed 2026-12-28 per audit M15: operational detail
(host topology, ports, service/DB names, staging hostnames, transfer
mechanics) was removed from this public copy. Keep such detail in
operator-private notes, not in the repo.

- The repo began as a frontend snapshot of the OrahAI web app; the
  Python backend that serves the live site was then imported under
  `termux-live/`, which is now the canonical deployable tree
  (see README.md "Canonical tree").
- Excluded from the import, deliberately and permanently: databases,
  credential/owner-secret modules, local dependency trees, backups,
  logs, model weights, keys/tokens and `.env` files. None were read
  or copied; `.gitignore` now covers these artefact classes.
- Before the backend was committed publicly, a secret scan found no
  credentials in the tree. Owner identity and Cloudflare Access
  configuration in the repo copy are read from environment variables
  (`ORAHAI_OWNER_EMAIL`, `CF_ACCESS_ISSUER`, `CF_ACCESS_AUD` — names
  only, see `.env.example`), and one saved third-party test page was
  removed rather than committed.
- The repo also contains a TypeScript workspace (`artifacts/*`,
  `lib/*`) that is not what serves the live site.
- Root frontend files duplicate `termux-live/orahai-accounts/` and
  are incomplete alone; `node scripts/check-deploy-tree` guards
  against divergence and missing referenced files.
