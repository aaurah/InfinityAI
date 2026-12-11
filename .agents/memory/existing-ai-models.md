---
name: Existing AI models
description: The user's existing Token AI and Termux model setup and integration constraint.
---

The user says they have Token AI on iPhone and 28 AI models in Termux. The OrahAI requirements specify using existing local/free models rather than paid hosted AI.

**Why:** the user's existing AI setup is intended to be the model source for OrahAI.

**How to apply:** verify which model API is reachable by the web app before connecting it. Do not claim that the models are available from the Repl merely because the Termux MCP gateway is online.

The user confirmed the Android gateway is `http://127.0.0.1:11438/v1`, with the intended authenticated public API at `https://ai.orahdex.site/v1`. Replit cannot reach the phone's loopback or private Tailscale address directly. Keep gateway credentials server-side in Replit Secrets; for a Termux-hosted frontend, use the existing same-origin `/account` routes and preserve account authentication.

**Why:** the user explicitly requested the existing Termux OrahAI backend, no paid provider or replacement backend, and no exposure of credentials or Ollama.

**How to apply:** use a server-side adapter for Replit preview traffic and a same-origin account-route build for `ai.orahdex.site`. Never point browser code at phone-local addresses or expose the gateway key.

The supplied `InfinityAI` GitHub repository is a frontend snapshot; its README says backend services, credentials, databases and model weights are not included. Live checks found that `https://ai.orahdex.site/account/models` returns five routing modes and 21 installed models, while the same-origin `/account/chat-stream` successfully streamed from Termux. That chat route rejects a Replit `Origin` with 403. A staging-only Cloudflare Tunnel rule sends `staging-ai.orahdex.site/v1/*` to gateway port 11438, while the staging web app remains on 11444 and production routes remain unchanged. Authenticated Replit calls to both `/v1/models` and `/v1/chat/completions` return 403 with the reason `OWNER_SESSION_REQUIRED`; the response says an authorized local or owner Access session is required, so the configured bearer API key alone is insufficient.

**Why:** the local account flow works, but Replit cannot safely reuse it across origins, and the upstream gateway explicitly requires a local/owner session beyond the configured bearer key.

**How to apply:** keep `/account` for the same-origin `ai.orahdex.site` build. Replit development targets the staging `/v1` route; the gateway needs a server-to-server credential or owner/service session accepted by both model discovery and chat. Do not spoof `Origin`, disable authentication, or expose the raw Ollama port.
