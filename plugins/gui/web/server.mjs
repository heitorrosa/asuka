import http from "node:http"
import https from "node:https"
import fs from "node:fs"
import os from "node:os"
import path from "node:path"
import { fileURLToPath, pathToFileURL } from "node:url"

const DEFAULT_OPENCODE_URL = "http://127.0.0.1:49374"
const DEFAULT_SERVICE_FILE = path.join(os.homedir(), ".config", "opencode", "service.json")

const STATIC = new Map([
  ["/", ["index.html", "text/html; charset=utf-8"]],
  ["/app.js", ["app.js", "text/javascript; charset=utf-8"]],
  ["/style.css", ["style.css", "text/css; charset=utf-8"]],
])

export function readServicePassword(file = DEFAULT_SERVICE_FILE) {
  try {
    const parsed = JSON.parse(fs.readFileSync(file, "utf8"))
    return typeof parsed.password === "string" ? parsed.password : ""
  } catch {
    return ""
  }
}

function send(res, status, contentType, body) {
  res.writeHead(status, { "content-type": contentType, "cache-control": "no-store" })
  res.end(body)
}

function sendJson(res, status, value) {
  send(res, status, "application/json", JSON.stringify(value))
}

function fail(res, err, password) {
  if (res.headersSent) {
    res.destroy()
    return
  }
  let message = String(err?.message || err || "upstream error")
  if (password) message = message.split(password).join("[redacted]")
  sendJson(res, 502, { error: message })
}

function proxy(res, { baseUrl, password, method, pathname, body }) {
  let target
  try {
    target = new URL(pathname, baseUrl)
  } catch (err) {
    fail(res, err, password)
    return
  }
  const lib = target.protocol === "https:" ? https : http
  const headers = {
    authorization: "Basic " + Buffer.from("opencode:" + password).toString("base64"),
  }
  if (body !== undefined) {
    headers["content-type"] = "application/json"
    headers["content-length"] = Buffer.byteLength(body)
  }
  const upstream = lib.request(target, { method, headers }, (ur) => {
    const chunks = []
    ur.on("data", (c) => chunks.push(c))
    ur.on("end", () => {
      if (res.headersSent) return
      res.writeHead(ur.statusCode || 502, {
        "content-type": ur.headers["content-type"] || "application/json",
        "cache-control": "no-store",
      })
      res.end(Buffer.concat(chunks))
    })
    ur.on("error", (err) => fail(res, err, password))
  })
  upstream.on("error", (err) => fail(res, err, password))
  if (body !== undefined) upstream.write(body)
  upstream.end()
}

function readJson(req) {
  return new Promise((resolve, reject) => {
    let size = 0
    const chunks = []
    req.on("data", (chunk) => {
      size += chunk.length
      if (size > 1_000_000) {
        reject(new Error("body too large"))
        return
      }
      chunks.push(chunk)
    })
    req.on("end", () => {
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString("utf8")))
      } catch (err) {
        reject(err)
      }
    })
    req.on("error", reject)
  })
}

function serveStatic(res, rawPath, staticDir) {
  let decoded
  try {
    decoded = decodeURIComponent(rawPath)
  } catch {
    sendJson(res, 400, { error: "bad path" })
    return
  }
  if (decoded.includes("..") || decoded.includes("\\") || decoded.includes("\0")) {
    sendJson(res, 400, { error: "bad path" })
    return
  }
  const entry = STATIC.get(decoded)
  if (!entry) {
    sendJson(res, 404, { error: "not found" })
    return
  }
  const root = path.resolve(staticDir)
  const file = path.resolve(root, entry[0])
  if (!file.startsWith(root + path.sep)) {
    sendJson(res, 403, { error: "forbidden" })
    return
  }
  let data
  try {
    data = fs.readFileSync(file)
  } catch {
    sendJson(res, 404, { error: "not found" })
    return
  }
  send(res, 200, entry[1], data)
}

async function handle(req, res, { baseUrl, password, staticDir }) {
  const method = req.method || "GET"
  const rawPath = (req.url || "/").split("?")[0]

  if (method !== "GET" && method !== "POST") {
    res.setHeader("allow", "GET, POST")
    sendJson(res, 405, { error: "method not allowed" })
    return
  }

  if (method === "GET") {
    if (rawPath === "/api/sessions") {
      proxy(res, { baseUrl, password, method: "GET", pathname: "/api/session" })
      return
    }
    if (rawPath.startsWith("/api/sessions/")) {
      let id
      try {
        id = decodeURIComponent(rawPath.slice("/api/sessions/".length))
      } catch {
        sendJson(res, 400, { error: "bad session id" })
        return
      }
      if (!/^[A-Za-z0-9._-]+$/.test(id) || id === "." || id === "..") {
        sendJson(res, 400, { error: "bad session id" })
        return
      }
      proxy(res, {
        baseUrl,
        password,
        method: "GET",
        pathname: "/api/session/" + encodeURIComponent(id),
      })
      return
    }
    if (rawPath === "/api/snapshot") {
      sendJson(res, 405, { error: "method not allowed" })
      return
    }
    serveStatic(res, rawPath, staticDir)
    return
  }

  if (rawPath === "/api/snapshot") {
    let data
    try {
      data = await readJson(req)
    } catch {
      sendJson(res, 400, { error: "invalid json" })
      return
    }
    const sessionID = data && data.sessionID
    if (typeof sessionID !== "string" || !sessionID) {
      sendJson(res, 400, { error: "sessionID required" })
      return
    }
    proxy(res, {
      baseUrl,
      password,
      method: "POST",
      pathname: "/api/rpc/gui/snapshot",
      body: JSON.stringify({ input: { sessionID } }),
    })
    return
  }

  sendJson(res, 405, { error: "method not allowed" })
}

export function createServer({ opencodeUrl, password, staticDir, serviceFile } = {}) {
  const baseUrl = opencodeUrl || process.env.OPENCODE_URL || DEFAULT_OPENCODE_URL
  const pass =
    password ??
    (process.env.OPENCODE_PASSWORD || readServicePassword(serviceFile || DEFAULT_SERVICE_FILE))
  const dir = staticDir || path.dirname(fileURLToPath(import.meta.url))

  return http.createServer((req, res) => {
    handle(req, res, { baseUrl, password: pass, staticDir: dir }).catch((err) =>
      fail(res, err, pass),
    )
  })
}

const isMain = process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href
if (isMain) {
  const port = Number(process.env.PORT) || 4317
  const server = createServer()
  server.listen(port, "127.0.0.1", () => {
    console.log(`http://127.0.0.1:${port}`)
  })
}
