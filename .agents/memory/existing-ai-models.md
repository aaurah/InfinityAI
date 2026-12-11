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

The supplied `InfinityAI` GitHub repository is a frontend snapshot; its README says backend services, credentials, databases and model weights are not included. Live checks found that `https://ai.orahdex.site/account/models` returns five routing modes and 21 installed models, while the same-origin `/account/chat-stream` successfully streamed from Termux. The user clarified the Termux map: port 11438 is the OrahAI Auto engine, 8098 is the authenticated API gateway, 11441 is the account/chat backend and 11452 is an InfinityAI preview server. A staging-only Cloudflare Tunnel rule now sends `staging-ai.orahdex.site/v1/*` to port 8098; the staging web app remains on 11444 and production `ai.orahdex.site` still routes to 11441. The user restarted gateway 8098; staging now reaches it. Unauthenticated requests receive HTTP 401 `Invalid API key`, and the Replit API server's authenticated model and chat requests also receive HTTP 401 `Invalid API key`. The Replit secret exists, but its value is never read; either it does not match the gateway's active key or the gateway expects a different auth header/scheme.

**Why:** the local account flow works, but Replit cannot safely reuse it across origins, and the gateway rejects the configured Replit credential.

**How to apply:** keep `/account` for the same-origin `ai.orahdex.site` build. Replit development targets the staging `/v1` route. Verify the Replit secret matches the active key and inspect the gateway's accepted header scheme if it still returns 401. Do not spoof `Origin`, disable authentication, or expose the raw Ollama port.
