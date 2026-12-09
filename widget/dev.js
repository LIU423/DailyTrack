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
import { computeAnalytics, handleRequest } from "./core.js";
import { buildM12SyntheticPayload, loadM12Cases } from "./m12_fixture.js";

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
    const m12Arg = process.argv.find((a) => a.startsWith("--m12="));
    const m12Case = reqUrl.searchParams.get("m12") || (m12Arg ? m12Arg.slice(6) : null);
    if (demo && m12Case) {
      if (m12Case === "list") {
        const list = loadM12Cases().map((c) => ({ case: c.case, use_for_today: c.use_for_today }));
        res.writeHead(200, { "Content-Type": "application/json; charset=utf-8" });
        res.end(JSON.stringify(list));
        return;
      }
      const data = buildM12SyntheticPayload(m12Case);
      const secHeaders = {
        "Cache-Control": "private, no-store, max-age=0",
        "X-Robots-Tag": "noindex, nofollow",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data:; manifest-src 'self'; worker-src 'self'; base-uri 'none'; form-action 'self'",
      };
      if (reqUrl.searchParams.get("format") === "json") {
        res.writeHead(200, { ...secHeaders, "Content-Type": "application/json; charset=utf-8" });
        res.end(JSON.stringify(data));
        return;
      }
      const uiMod = await loadLatestUi();
      const html = uiMod.renderHtml(data, {
        lang: reqUrl.searchParams.get("lang") || "auto",
        theme: reqUrl.searchParams.get("theme") || "auto",
        canLogout: false,
        analyticsFnSource: computeAnalytics.toString().replace(/<\//g, "<\\/"),
      });
      res.writeHead(200, { ...secHeaders, "Content-Type": "text/html; charset=utf-8" });
      res.end(html);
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
