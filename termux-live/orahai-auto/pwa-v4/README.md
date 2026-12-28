# OrahAI Auto v4
Local-only gateway: http://127.0.0.1:11438/
OpenAI-compatible API: http://127.0.0.1:11438/v1
Auto model: orahai-auto:latest
Runit service: orahai-auto
Original gateway script backup: $PREFIX/var/service/orahai-auto/run.pre-pwa-v4
Local conversations: pwa-v4/conversations.db (private filesystem permissions, not encrypted)
Search: local SearXNG if available, otherwise Wikipedia API (explicit user consent)
Voice: local Whisper transcription; browser local speech synthesis if supported
MCP: user-entered token, read-only ping/server_status/list_tools only
Resource safety: one v4 inference at a time; model selection based on available memory and active runners. Larger requests may be rejected to protect other processes.
