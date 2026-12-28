---
name: Existing AI models
description: The user's existing local model setup and integration constraint.
---

The user has local AI models on their own devices. The OrahAI
requirements specify using existing local/free models rather than
paid hosted AI.

**Why:** the user's existing local setup is intended to be the model
source for OrahAI.

**How to apply:** verify which model API is reachable by the web app
before connecting it. Do not claim the models are available from a
hosted preview merely because a local gateway is online.

Hosted previews cannot reach the operator's device-local services
directly. Keep any gateway credentials server-side in the host's
secret store; for a frontend served by the local backend itself, use
the existing same-origin account routes and preserve account
authentication. Never point browser code at device-local addresses,
spoof `Origin`, disable authentication, or expose a raw model port.
Operational topology (ports, hostnames, credential-registry
mechanics) belongs in operator-private notes, not in this repo
(audit M15).
