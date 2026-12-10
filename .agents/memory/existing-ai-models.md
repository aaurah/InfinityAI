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
