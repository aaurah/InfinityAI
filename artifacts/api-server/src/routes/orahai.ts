import { Router, type IRouter, type Request, type Response } from "express";
import {
  GetOrahAiModelsResponse,
  StreamOrahAiChatBody,
} from "@workspace/api-zod";

const router: IRouter = Router();
const DEFAULT_BASE_URL = "https://ai.orahdex.site/v1";
const SYSTEM_MESSAGE =
  "You are OrahAI, a helpful assistant. Be clear, accurate, and direct.";

function isSameOrigin(req: Request): boolean {
  const origin = req.get("origin");
  if (!origin) return req.method === "GET";

  try {
    const originHost = new URL(origin).host.toLowerCase();
    const forwardedHost = req.get("x-forwarded-host")?.split(",")[0]?.trim();
    const requestHost = (forwardedHost || req.get("host") || "").toLowerCase();
    return Boolean(requestHost) && originHost === requestHost;
  } catch {
    return false;
  }
}

function rejectUnavailableProxy(res: Response): boolean {
  if (process.env.NODE_ENV !== "production") return false;
  res.status(503).json({
    error:
      "The Replit gateway proxy is disabled in production. Use the same-origin OrahAI account routes when hosting on ai.orahdex.site.",
  });
  return true;
}

function gatewayConfig():
  | { ok: true; apiKey: string; baseUrl: string }
  | { ok: false; error: string } {
  const apiKey = process.env.ORAH_AI_API_KEY?.trim();
  if (!apiKey) {
    return {
      ok: false,
      error:
        "OrahAI credentials are not configured. Add ORAH_AI_API_KEY in Replit Secrets to enable gateway access.",
    };
  }

  const baseUrl = (process.env.ORAH_AI_BASE_URL || DEFAULT_BASE_URL).trim().replace(/\/+$/, "");
  try {
    const parsed = new URL(baseUrl);
    if (parsed.protocol !== "https:" || parsed.search || parsed.hash) {
      return {
        ok: false,
        error:
          "ORAH_AI_BASE_URL must be an HTTPS API base without query parameters. Use https://ai.orahdex.site/v1.",
      };
    }
  } catch {
    return {
      ok: false,
      error:
        "ORAH_AI_BASE_URL is invalid. Use an HTTPS API base such as https://ai.orahdex.site/v1.",
    };
  }

  return { ok: true, apiKey, baseUrl };
}

async function gatewayError(response: globalThis.Response): Promise<{ reason: string; message: string }> {
  const body = await response.text().catch(() => "");
  let upstreamMessage = "";

  try {
    const payload: unknown = JSON.parse(body);
    if (typeof payload === "string") {
      upstreamMessage = payload;
    } else if (payload && typeof payload === "object") {
      const record = payload as { error?: unknown; message?: unknown };
      if (typeof record.error === "string") {
        upstreamMessage = record.error;
      } else if (record.error && typeof record.error === "object") {
        const nested = record.error as { message?: unknown };
        if (typeof nested.message === "string") upstreamMessage = nested.message;
      }
      if (!upstreamMessage && typeof record.message === "string") {
        upstreamMessage = record.message;
      }
    }
  } catch {
    upstreamMessage = body;
  }

  const normalized = upstreamMessage
    .replace(/[\u0000-\u001f\u007f]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();

  if (
    /authorized local or owner access session required|owner access required|local or owner access session/.test(
      normalized,
    )
  ) {
    return {
      reason: "OWNER_SESSION_REQUIRED",
      message:
        "OrahAI requires an authorized local or owner Access session. The configured Replit API key alone is not sufficient.",
    };
  }
  if (/invalid api key|api key invalid|missing api key|invalid bearer|token rejected/.test(normalized)) {
    return {
      reason: "API_CREDENTIAL_REJECTED",
      message:
        "The OrahAI gateway returned “Invalid API key.” Set ORAH_AI_API_KEY to a raw key registered with the gateway (no quotes or Bearer prefix). Changing Termux api.key alone does not update an existing keys.json registry.",
    };
  }
  if (/permission|scope|not allowed|forbidden/.test(normalized)) {
    return {
      reason: "API_PERMISSION_DENIED",
      message: `OrahAI denied this API permission (HTTP ${response.status}). Grant access to the requested /v1 endpoint.`,
    };
  }
  return {
    reason: `UPSTREAM_HTTP_${response.status}`,
    message: gatewayErrorMessage(response.status),
  };
}

function gatewayErrorMessage(status: number): string {
  if (status === 401) {
    return "OrahAI rejected authentication. Confirm ORAH_AI_API_KEY is the credential for this gateway.";
  }
  if (status === 403) {
    return "OrahAI denied this authenticated request. Grant the key access to /v1/models and /v1/chat/completions, and confirm the public API allows requests from Replit.";
  }
  if (status === 404) {
    return "The OrahAI API route was not found. Check ORAH_AI_BASE_URL; it should end in /v1.";
  }
  if (status === 429) {
    return "OrahAI rate-limited this request. Wait briefly and try again.";
  }
  return `OrahAI returned HTTP ${status}. Check the gateway status and API permissions.`;
}

function gatewayUrl(baseUrl: string, path: "models" | "chat/completions"): string {
  return `${baseUrl}/${path}`;
}

router.get("/orahai/models", async (req, res): Promise<void> => {
  if (rejectUnavailableProxy(res)) return;
  if (!isSameOrigin(req)) {
    res.status(403).json({ error: "OrahAI gateway requests must use the same origin as the app." });
    return;
  }

  const config = gatewayConfig();
  if (!config.ok) {
    res.status(503).json({ error: config.error });
    return;
  }

  try {
    const response = await fetch(gatewayUrl(config.baseUrl, "models"), {
      headers: {
        Accept: "application/json",
        Authorization: `Bearer ${config.apiKey}`,
      },
      signal: AbortSignal.timeout(15000),
    });

    if (!response.ok) {
      const upstreamError = await gatewayError(response);
      req.log.warn(
        { status: response.status, reason: upstreamError.reason },
        "OrahAI model discovery was rejected",
      );
      const status = [401, 403, 429].includes(response.status) ? response.status : 502;
      res.status(status).json({ error: upstreamError.message });
      return;
    }

    const payload = await response.json() as {
      data?: unknown;
      models?: unknown;
    };
    const candidates = Array.isArray(payload.data)
      ? payload.data
      : Array.isArray(payload.models)
        ? payload.models
        : [];
    const models = [...new Set(candidates.flatMap((candidate) => {
      if (typeof candidate === "string") return [candidate];
      if (candidate && typeof candidate === "object") {
        const item = candidate as { id?: unknown; name?: unknown };
        const id = typeof item.id === "string" ? item.id : item.name;
        return typeof id === "string" ? [id] : [];
      }
      return [];
    }).filter((id) => id.trim().length > 0))];

    if (models.length === 0) {
      req.log.warn("OrahAI returned an empty or unsupported model list");
      res.status(502).json({
        error:
          "OrahAI returned no model IDs. Confirm the key can access GET /v1/models and that the gateway uses an OpenAI-compatible model-list response.",
      });
      return;
    }

    const defaultModel = models.includes("orahai-auto:latest")
      ? "orahai-auto:latest"
      : models[0];
    const result = GetOrahAiModelsResponse.parse({
      connected: true,
      models,
      defaultModel,
    });
    res.json(result);
  } catch (error) {
    req.log.warn(
      { errorName: error instanceof Error ? error.name : "UnknownError" },
      "OrahAI model discovery could not reach the gateway",
    );
    res.status(502).json({
      error:
        "Could not reach the OrahAI public API. Confirm the gateway is online and ORAH_AI_BASE_URL is correct.",
    });
  }
});

router.post("/orahai/chat-stream", async (req, res): Promise<void> => {
  if (rejectUnavailableProxy(res)) return;
  if (!isSameOrigin(req)) {
    res.status(403).json({ error: "OrahAI gateway requests must use the same origin as the app." });
    return;
  }

  const parsed = StreamOrahAiChatBody.safeParse(req.body);
  if (!parsed.success) {
    res.status(400).json({ error: "The OrahAI chat request is invalid." });
    return;
  }

  const config = gatewayConfig();
  if (!config.ok) {
    res.status(503).json({ error: config.error });
    return;
  }

  const controller = new AbortController();
  res.on("close", () => {
    if (!res.writableEnded) controller.abort();
  });

  try {
    const response = await fetch(gatewayUrl(config.baseUrl, "chat/completions"), {
      method: "POST",
      headers: {
        Accept: "text/event-stream",
        Authorization: `Bearer ${config.apiKey}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        model: parsed.data.model,
        messages: [{ role: "system", content: SYSTEM_MESSAGE }, ...parsed.data.messages],
        stream: true,
      }),
      signal: controller.signal,
    });

    if (!response.ok) {
      const upstreamError = await gatewayError(response);
      req.log.warn(
        { status: response.status, reason: upstreamError.reason },
        "OrahAI chat request was rejected",
      );
      const status = [401, 403, 429].includes(response.status) ? response.status : 502;
      res.status(status).json({ error: upstreamError.message });
      return;
    }
    if (!response.body) {
      res.status(502).json({ error: "OrahAI did not return a response stream." });
      return;
    }

    res.status(200);
    res.setHeader("Content-Type", "application/x-ndjson; charset=utf-8");
    res.setHeader("Cache-Control", "no-cache, no-transform");
    res.setHeader("Connection", "keep-alive");
    res.setHeader("X-Accel-Buffering", "no");
    res.flushHeaders();

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let eventData: string[] = [];
    let completed = false;

    const processEvent = (data: string[]): void => {
      if (!data.length || res.destroyed) return;
      const payloadText = data.join("\n");
      if (payloadText === "[DONE]") {
        completed = true;
        res.write(`${JSON.stringify({ done: true })}\n`);
        return;
      }

      let payload: {
        error?: unknown;
        choices?: Array<{
          delta?: { content?: unknown };
        }>;
      };
      try {
        payload = JSON.parse(payloadText);
      } catch {
        throw new Error("OrahAI returned an invalid stream event.");
      }
      if (payload.error) throw new Error("OrahAI returned a stream error.");

      const content = payload.choices?.[0]?.delta?.content;
      if (typeof content === "string" && content.length > 0) {
        res.write(`${JSON.stringify({ delta: content })}\n`);
      } else if (Array.isArray(content)) {
        const text = content.flatMap((part) => {
          if (!part || typeof part !== "object") return [];
          const item = part as { type?: unknown; text?: unknown };
          return item.type === "text" && typeof item.text === "string" ? [item.text] : [];
        }).join("");
        if (text) res.write(`${JSON.stringify({ delta: text })}\n`);
      }
    };

    try {
      while (!completed) {
        const { value, done } = await reader.read();
        buffer += decoder.decode(value, { stream: !done });
        const lines = buffer.split(/\r?\n/);
        buffer = lines.pop() ?? "";

        for (const line of lines) {
          if (line.startsWith("data:")) eventData.push(line.slice(5).trimStart());
          else if (line === "") {
            processEvent(eventData);
            eventData = [];
          }
        }

        if (done) {
          if (buffer.startsWith("data:")) eventData.push(buffer.slice(5).trimStart());
          processEvent(eventData);
          break;
        }
      }

      if (!completed && !res.destroyed) {
        res.write(`${JSON.stringify({ error: "OrahAI ended the stream before completion." })}\n`);
      }
      if (!res.destroyed) res.end();
    } catch (error) {
      if (!controller.signal.aborted && !res.destroyed) {
        req.log.warn(
          { errorName: error instanceof Error ? error.name : "UnknownError" },
          "OrahAI response stream was interrupted",
        );
        res.write(`${JSON.stringify({ error: "The OrahAI response stream was interrupted." })}\n`);
        res.end();
      }
    } finally {
      reader.releaseLock();
    }
  } catch (error) {
    if (controller.signal.aborted) return;
    req.log.warn(
      { errorName: error instanceof Error ? error.name : "UnknownError" },
      "OrahAI chat request could not reach the gateway",
    );
    res.status(502).json({
      error:
        "Could not reach the OrahAI chat API. Confirm the gateway is online and the selected model is available.",
    });
  }
});

export default router;
