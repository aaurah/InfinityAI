import { Router, type IRouter } from "express";
import { SendChatMessageBody } from "@workspace/api-zod";
import { openai } from "@workspace/integrations-openai-ai-server";

const router: IRouter = Router();

router.post("/openai/chat", async (req, res): Promise<void> => {
  const parsed = SendChatMessageBody.safeParse(req.body);

  if (!parsed.success) {
    res.status(400).json({ error: "The chat request is invalid." });
    return;
  }

  const controller = new AbortController();
  res.on("close", () => {
    if (!res.writableEnded) controller.abort();
  });

  res.setHeader("Content-Type", "text/event-stream; charset=utf-8");
  res.setHeader("Cache-Control", "no-cache, no-transform");
  res.setHeader("Connection", "keep-alive");
  res.flushHeaders();

  try {
    const stream = await openai.chat.completions.create(
      {
        model: parsed.data.model,
        max_completion_tokens: 8192,
        messages: [
          {
            role: "system",
            content:
              "You are a helpful, thoughtful AI assistant. Be clear, accurate, and direct. Use markdown when it improves readability.",
          },
          ...parsed.data.messages,
        ],
        stream: true,
      },
      { signal: controller.signal },
    );

    for await (const chunk of stream) {
      const content = chunk.choices[0]?.delta?.content;
      if (typeof content === "string" && content.length > 0) {
        res.write(`data: ${JSON.stringify({ content })}\n\n`);
      }
    }

    if (!res.destroyed) {
      res.write(`data: ${JSON.stringify({ done: true })}\n\n`);
      res.end();
    }
  } catch (error) {
    if (!controller.signal.aborted) {
      req.log.error({ err: error }, "OpenAI chat stream failed");
      if (!res.destroyed) {
        res.write(`data: ${JSON.stringify({ error: "The AI response failed. Please try again." })}\n\n`);
        res.end();
      }
    }
  }
});

export default router;
