/**
 * Zero-dependency local preview server for the DailyTrack Standalone PWA.
 * Automatically hot-reloads widget/ui.js whenever saved (no server restart needed).
 *
 * Usage:
 *   node widget/dev.js --demo           # offline synthetic preview (default port 8787)
 *   node widget/dev.js                  # live Notion preview using env vars
 */
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { handleRequest } from "./core.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const publicDir = path.resolve(__dirname, "public");
const fontsDir = path.resolve(publicDir, "fonts");
const uiPath = path.join(__dirname, "ui.js");
const uiBaseUrl = pathToFileURL(uiPath).href;

function serveStaticFont(reqPath, method, res) {
  let decoded;
  try {
    decoded = decodeURIComponent(reqPath);
  } catch {
    res.writeHead(400, { "Content-Type": "text/plain; charset=utf-8" });
    res.end("Bad Request");
    return;
  }
  const rel = decoded.replace(/^\/+/, "");
  const resolved = path.resolve(publicDir, rel);
  if (resolved !== fontsDir && !resolved.startsWith(fontsDir + path.sep)) {
    res.writeHead(403, { "Content-Type": "text/plain; charset=utf-8" });
    res.end("Forbidden");
    return;
  }
  if (!fs.existsSync(resolved) || !fs.statSync(resolved).isFile()) {
    res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
    res.end("Not Found");
    return;
  }
  const ext = path.extname(resolved).toLowerCase();
  const ctype = ext === ".woff2" ? "font/woff2" : ext === ".css" ? "text/css; charset=utf-8" : "application/octet-stream";
  res.writeHead(200, {
    "Content-Type": ctype,
    "Cache-Control": "public, max-age=31536000, immutable",
    "X-Robots-Tag": "noindex, nofollow",
  });
  res.end(method === "HEAD" ? undefined : fs.readFileSync(resolved));
}

let cachedMtime = 0;
let cachedUi = null;

async function loadLatestUi() {
  const mtime = fs.statSync(uiPath).mtimeMs;
  if (!cachedUi || mtime !== cachedMtime) {
    cachedUi = await import(`${uiBaseUrl}?v=${mtime}`);
    cachedMtime = mtime;
  }
  return cachedUi;
}

const demo = process.argv.includes("--demo");
const port = Number(process.env.PORT || 8787);
const env = { ...process.env, DEMO_MODE: demo ? "1" : process.env.DEMO_MODE };

const server = http.createServer(async (req, res) => {
  try {
    const reqUrl = new URL(req.url || "/", `http://127.0.0.1:${port}`);
    if ((req.method === "GET" || req.method === "HEAD") && reqUrl.pathname.startsWith("/fonts/")) {
      serveStaticFont(reqUrl.pathname, req.method, res);
      return;
    }
    const url = reqUrl.toString();
    const chunks = [];
    if (req.method !== "GET" && req.method !== "HEAD") {
      for await (const chunk of req) chunks.push(chunk);
    }
    const init = { method: req.method, headers: req.headers };
    if (chunks.length) init.body = Buffer.concat(chunks);
    const webReq = new Request(url, init);
    const uiMod = await loadLatestUi();
    const webResp = await handleRequest(webReq, env, uiMod);
    res.writeHead(webResp.status, Object.fromEntries(webResp.headers.entries()));
    const buf = Buffer.from(await webResp.arrayBuffer());
    res.end(buf);
  } catch (err) {
    res.writeHead(500, { "Content-Type": "text/plain; charset=utf-8" });
    res.end(`Dev server error: ${err?.message || err}`);
  }
});

server.listen(port, "127.0.0.1", () => {
  const suffix = demo ? "" : `?k=${encodeURIComponent(env.WIDGET_KEY || "")}`;
  console.log(`DailyTrack PWA (${demo ? "demo" : "live"}, hot-reload ui.js) -> http://127.0.0.1:${port}/${suffix}`);
});
