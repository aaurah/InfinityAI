# OrahAI Auto v4
Local-only gateway: http://127.0.0.1:11438/
OpenAI-compatible API: http://127.0.0.1:11438/v1
Auto model: orahai-auto:latest
Runit service: orahai-auto
Original gateway script backup: $PREFIX/var/service/orahai-auto/run.pre-pwa-v4
Local conversations: pwa-v4/conversations.db (0600, not encrypted — see below)
Search: local SearXNG if available, otherwise Wikipedia API (explicit user consent)
Voice: local Whisper transcription; browser local speech synthesis if supported
MCP: user-entered token, read-only ping/server_status/list_tools only
Resource safety: bounded inference concurrency with an owner reserve; larger requests may be rejected to protect other processes.

## Operator security env (audit Tranches 2–4)

All optional. Unset values keep the previous behaviour with a loud startup
warning, so auto-deploy cannot lock the owner out — but set them:

- `ORAHAI_INTERNAL_TOKEN` — internal bearer secret, ≥32 random chars
  (minimum enforced: 16). Internal callers (accounts server, scripts) send
  it as header `X-Orah-Internal-Token`. Owner endpoints (conversations
  list/history/delete, selfdev, workers, GitHub auth incl. issue write,
  connector connect/disconnect/session, `/api/mcp`, system-status,
  dev-preview, private-voice-chat) then require this token or the
  authenticated public-owner session; loopback alone is no longer enough
  (any Android app can reach loopback). The owner web UI prompts for the
  token once per tab and keeps it in `sessionStorage` only.
- `ORAHAI_INTERNAL_TOKEN_FILE` — alternative: path to a `0600` file owned
  by the service user containing the token. A configured-but-invalid token
  (too short, file missing or group/world-readable) fails owner endpoints
  closed while plain inference keeps working.
- `CF_ACCESS_ISSUER` (`https://<team>.cloudflareaccess.com`, no trailing
  slash), `CF_ACCESS_AUD`, `ORAHAI_OWNER_EMAIL` — when all three are set,
  the public host additionally requires a valid Cloudflare Access JWT for
  the owner (fail-closed). Partial/malformed config fails the public host
  closed. When none are set, only the owner password is checked (warning
  logged). Verify in Cloudflare that every hostname routed to this port
  has an Access policy.
- `ORAHAI_ALLOWED_MODELS` — comma-separated model allowlist. Unset: only
  provider-reported models plus the auto router can be selected.
- `ORAHAI_MAX_INFERENCE` — concurrent inference slots 1–8 (default 2; one
  slot is reserved for the owner when ≥2, so guest traffic cannot occupy
  every slot). `ORAHAI_STREAM_DEADLINE_S` — max seconds per streamed
  answer (default 300).

Auth failures on the public host are rate-limited with a per-IP lockout
(10 failures / 5 min → 5 min lockout) and logged to stderr without
credential material. Research/search/read-page, MCP, chat (non-owner) and
health are per-IP rate-limited; research and GitHub repo lookups are
cached for ~60–120 s.

Conversations are capped (500 rows, 512 KB each, 90-day TTL; delete
tombstones pruned after 90 days, after which a resubmitted session id
could resurrect — accepted tradeoff vs unbounded growth). Stored history
drops client `system` messages. The DB is plaintext with 0600 permissions:
encryption at rest needs SQLCipher/a key-management decision that is not
in the current Termux deps, so it is documented rather than half-done.

Legacy gateways (`../server.py`, `server_v2.py`, `stable.py`,
`compat_v3.py`) are disabled by default: they refuse to start unless
`ORAHAI_LEGACY_GATEWAY=1` and an internal token is configured, and then
require `X-Orah-Internal-Token` on every request. pwa-v4 is the supported
engine; confirm on the phone that nothing else binds 11436/11438.
