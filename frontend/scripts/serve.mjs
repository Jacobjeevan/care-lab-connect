// Local synthetic demo: real host and federated plug, same-origin CARE API.
import { createServer, request } from "node:http";
import { createReadStream, existsSync, statSync } from "node:fs";
import { resolve, extname, sep } from "node:path";
import { fileURLToPath } from "node:url";
const frontend = fileURLToPath(new URL("../", import.meta.url));
const host = resolve(
  process.env.CARE_FE_DIR ??
    process.env.CARE_FE_SRC ??
    resolve(
      process.env.LC_UPSTREAM ?? resolve(frontend, "../../upstream"),
      "care_fe",
    ),
  "build",
);
const plug = resolve(frontend, "dist");
const backend = new URL(process.env.CARE_URL || "http://127.0.0.1:9000");
if (
  backend.protocol !== "http:" ||
  !["127.0.0.1", "localhost", "[::1]"].includes(backend.hostname)
)
  throw new Error("Synthetic demo requires a loopback CARE backend");
for (const file of [
  resolve(host, "index.html"),
  ...(process.env.LC_STOCK_HOST === "1"
    ? []
    : [resolve(plug, "assets/remoteEntry.js")]),
])
  if (!existsSync(file)) throw new Error("Run frontend/setup-host.sh first");
const mimes = {
  ".html": "text/html",
  ".css": "text/css",
  ".js": "text/javascript",
  ".mjs": "text/javascript",
  ".json": "application/json",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".webp": "image/webp",
  ".ico": "image/x-icon",
  ".wasm": "application/wasm",
  ".woff2": "font/woff2",
  ".woff": "font/woff",
  ".ttf": "font/ttf",
  ".webmanifest": "application/manifest+json",
};
createServer((req, res) => {
  try {
    const url = new URL(req.url, "http://localhost");
    if (url.pathname.startsWith("/api/")) {
      const proxy = request(
        {
          hostname: backend.hostname,
          port: backend.port,
          path: url.pathname + url.search,
          method: req.method,
          headers: { ...req.headers, host: backend.host },
        },
        (up) => {
          res.writeHead(up.statusCode, up.headers);
          up.pipe(res);
        },
      );
      proxy.on("error", () => {
        if (!res.headersSent) res.writeHead(503);
        res.end();
      });
      req.on("aborted", () => proxy.destroy());
      req.pipe(proxy);
      return;
    }
    if (!["HEAD", "GET"].includes(req.method)) {
      res.writeHead(405).end();
      return;
    }
    const prefix = "/plugs/labconnect/";
    const isPlug = url.pathname.startsWith(prefix);
    if (isPlug && process.env.LC_STOCK_HOST === "1") {
      res.writeHead(404).end();
      return;
    }
    const root = isPlug ? plug : host;
    const path = decodeURIComponent(
      isPlug ? url.pathname.slice(prefix.length) : url.pathname.slice(1),
    );
    let file = resolve(root, path);
    if (file !== root && !file.startsWith(root + sep)) {
      res.writeHead(404).end();
      return;
    }
    if (!existsSync(file) || !statSync(file).isFile()) {
      if (isPlug || extname(path)) {
        res.writeHead(404).end();
        return;
      }
      file = resolve(host, "index.html");
    }
    res.writeHead(200, {
      "Content-Type": mimes[extname(file)] ?? "application/octet-stream",
      "Cache-Control": "no-cache",
      "X-Content-Type-Options": "nosniff",
    });
    if (req.method === "HEAD") {
      res.end();
      return;
    }
    createReadStream(file)
      .on("error", () => res.destroy())
      .pipe(res);
  } catch {
    if (!res.headersSent) res.writeHead(400);
    res.end();
  }
}).listen(
  Number(process.env.LAB_UI_PORT || 3000),
  process.env.LAB_UI_BIND || "127.0.0.1",
  () => console.log("CARE Lab Connect demo frontend ready"),
);
