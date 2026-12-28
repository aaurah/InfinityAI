import express, { type Express } from "express";
import cors from "cors";
import pinoHttp from "pino-http";
import router from "./routes";
import { logger } from "./lib/logger";

const app: Express = express();

app.use(
  pinoHttp({
    logger,
    serializers: {
      req(req) {
        return {
          id: req.id,
          method: req.method,
          url: req.url?.split("?")[0],
        };
      },
      res(res) {
        return {
          statusCode: res.statusCode,
        };
      },
    },
  }),
);
// CORS: same-origin by default (audit H7/Low). Extra origins only via
// CORS_ALLOWED_ORIGINS (comma-separated, exact origins). Requests with
// no Origin header (non-browser clients) are not CORS requests; route
// guards still apply to them.
const corsAllowedOrigins = new Set(
  [process.env.CORS_ALLOWED_ORIGINS ?? "", process.env.CORS_ORIGIN ?? ""].join(",")
    .split(",")
    .map((origin) => origin.trim())
    .filter(Boolean),
);
app.use(
  cors((req, callback) => {
    const origin = req.header("origin");
    if (!origin || corsAllowedOrigins.has(origin)) {
      callback(null, { origin: true });
      return;
    }
    try {
      const forwardedHost = req
        .header("x-forwarded-host")
        ?.split(",")[0]
        ?.trim();
      const requestHost = (
        forwardedHost ||
        req.header("host") ||
        ""
      ).toLowerCase();
      callback(null, {
        origin: Boolean(requestHost) && new URL(origin).host.toLowerCase() === requestHost,
      });
    } catch {
      callback(null, { origin: false });
    }
  }),
);
app.use(express.json({ limit: "2mb" }));
app.use(express.urlencoded({ extended: true }));

app.use("/api", router);

export default app;
