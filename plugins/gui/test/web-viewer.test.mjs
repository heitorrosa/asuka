import test from "node:test"
import assert from "node:assert/strict"
import http from "node:http"
import fs from "node:fs"
import os from "node:os"
import path from "node:path"
import { createServer } from "../web/server.mjs"

function listen(server) {
  return new Promise((resolve) => {
    server.listen(0, "127.0.0.1", () => resolve(server.address().port))
  })
}

function close(server) {
  return new Promise((resolve) => server.close(() => resolve()))
}

function mockUpstream(requests) {
  return http.createServer((req, res) => {
    const chunks = []
    req.on("data", (c) => chunks.push(c))
    req.on("end", () => {
      const body = Buffer.concat(chunks).toString("utf8")
      requests.push({ method: req.method, url: req.url, headers: req.headers, body })
      const json = (value) => {
        res.writeHead(200, { "content-type": "application/json" })
        res.end(JSON.stringify(value))
      }
      if (req.method === "GET" && req.url === "/api/session") {
        json({ sessions: [{ id: "s1" }] })
        return
      }
      if (req.method === "GET" && req.url === "/api/session/s1") {
        json({ session: { id: "s1", title: "one" } })
        return
      }
      if (req.method === "POST" && req.url === "/api/rpc/gui/snapshot") {
        json({ snapshot: { echo: JSON.parse(body) } })
        return
      }
      res.writeHead(404, { "content-type": "application/json" })
      res.end(JSON.stringify({ error: "not found" }))
    })
  })
}

function tempStatic() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "web-viewer-"))
  fs.writeFileSync(path.join(dir, "index.html"), "<!doctype html><h1>Board</h1>")
  fs.writeFileSync(path.join(dir, "app.js"), "console.log('app')")
  return dir
}

async function fetchText(url, init) {
  const res = await fetch(url, init)
  const text = await res.text()
  return { status: res.status, headers: res.headers, text }
}

function rawGet(port, rawPath) {
  return new Promise((resolve, reject) => {
    const req = http.request(
      { host: "127.0.0.1", port, path: rawPath, method: "GET" },
      (res) => {
        const chunks = []
        res.on("data", (c) => chunks.push(c))
        res.on("end", () =>
          resolve({ status: res.statusCode, text: Buffer.concat(chunks).toString("utf8") }),
        )
      },
    )
    req.on("error", reject)
    req.end()
  })
}

test("web viewer server contract", async (t) => {
  const password = "secret-pw-123"
  const expectedAuth = "Basic " + Buffer.from("opencode:" + password).toString("base64")
  const requests = []
  const upstream = mockUpstream(requests)
  const upPort = await listen(upstream)
  const staticDir = tempStatic()
  const prevEnv = process.env.OPENCODE_PASSWORD
  process.env.OPENCODE_PASSWORD = password
  const viewer = createServer({
    opencodeUrl: `http://127.0.0.1:${upPort}`,
    staticDir,
  })
  const port = await listen(viewer)
  const base = `http://127.0.0.1:${port}`

  t.after(async () => {
    await close(viewer)
    await close(upstream)
    if (prevEnv === undefined) delete process.env.OPENCODE_PASSWORD
    else process.env.OPENCODE_PASSWORD = prevEnv
    fs.rmSync(staticDir, { recursive: true, force: true })
  })

  await t.test("GET / serves index.html", async () => {
    const r = await fetchText(base + "/")
    assert.equal(r.status, 200)
    assert.match(r.headers.get("content-type"), /text\/html/)
    assert.equal(r.headers.get("cache-control"), "no-store")
    assert.match(r.text, /Board/)
    assert.ok(!r.text.includes(password))
  })

  await t.test("GET /app.js serves javascript", async () => {
    const r = await fetchText(base + "/app.js")
    assert.equal(r.status, 200)
    assert.match(r.headers.get("content-type"), /text\/javascript/)
    assert.match(r.text, /console\.log/)
  })

  await t.test("GET /api/sessions proxies with auth", async () => {
    requests.length = 0
    const r = await fetchText(base + "/api/sessions")
    assert.equal(r.status, 200)
    assert.match(r.headers.get("content-type"), /application\/json/)
    assert.deepEqual(JSON.parse(r.text), { sessions: [{ id: "s1" }] })
    assert.equal(requests.length, 1)
    assert.equal(requests[0].method, "GET")
    assert.equal(requests[0].url, "/api/session")
    assert.equal(requests[0].headers.authorization, expectedAuth)
    assert.ok(!r.text.includes(password))
  })

  await t.test("GET /api/sessions/<id> proxies", async () => {
    requests.length = 0
    const r = await fetchText(base + "/api/sessions/s1")
    assert.equal(r.status, 200)
    assert.deepEqual(JSON.parse(r.text), { session: { id: "s1", title: "one" } })
    assert.equal(requests[0].url, "/api/session/s1")
    assert.equal(requests[0].headers.authorization, expectedAuth)
  })

  await t.test("POST /api/snapshot forwards input wrapper", async () => {
    requests.length = 0
    const r = await fetchText(base + "/api/snapshot", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ sessionID: "s1" }),
    })
    assert.equal(r.status, 200)
    assert.deepEqual(JSON.parse(r.text), {
      snapshot: { echo: { input: { sessionID: "s1" } } },
    })
    assert.equal(requests.length, 1)
    assert.equal(requests[0].method, "POST")
    assert.equal(requests[0].url, "/api/rpc/gui/snapshot")
    assert.match(requests[0].headers["content-type"], /application\/json/)
    assert.equal(requests[0].headers.authorization, expectedAuth)
    assert.equal(requests[0].body, JSON.stringify({ input: { sessionID: "s1" } }))
    assert.ok(!r.text.includes(password))
  })

  await t.test("GET /api/sessions/bad%2Fpath rejected", async () => {
    requests.length = 0
    const r = await fetchText(base + "/api/sessions/bad%2Fpath")
    assert.equal(r.status, 400)
    assert.equal(requests.length, 0)
  })

  await t.test("missing static file is 404", async () => {
    const r = await fetchText(base + "/style.css")
    assert.equal(r.status, 404)
    assert.ok(!r.text.includes(password))
  })

  await t.test("traversal rejected", async () => {
    const r1 = await rawGet(port, "/%2e%2e/%2e%2e/package.json")
    assert.equal(r1.status, 400)
    const r2 = await rawGet(port, "/..%2f..%2fetc/passwd")
    assert.equal(r2.status, 400)
    assert.ok(!r1.text.includes(password) && !r2.text.includes(password))
  })

  await t.test("unsupported method 405", async () => {
    const r = await fetchText(base + "/api/sessions", { method: "DELETE" })
    assert.equal(r.status, 405)
  })

  await t.test("service.json password is read via injected path", async () => {
    const file = path.join(os.tmpdir(), `service-${Date.now()}-${Math.random()}.json`)
    fs.writeFileSync(file, JSON.stringify({ password: "file-pw-456" }))
    const saved = process.env.OPENCODE_PASSWORD
    delete process.env.OPENCODE_PASSWORD
    const viewers = []
    try {
      const v = createServer({
        opencodeUrl: `http://127.0.0.1:${upPort}`,
        staticDir,
        serviceFile: file,
      })
      viewers.push(v)
      const p = await listen(v)
      requests.length = 0
      const r = await fetchText(`http://127.0.0.1:${p}/api/sessions`)
      assert.equal(r.status, 200)
      const expected = "Basic " + Buffer.from("opencode:file-pw-456").toString("base64")
      assert.equal(requests[0].headers.authorization, expected)
      assert.ok(!r.text.includes("file-pw-456"))
    } finally {
      if (saved !== undefined) process.env.OPENCODE_PASSWORD = saved
      for (const v of viewers) await close(v)
      fs.rmSync(file, { force: true })
    }
  })

  await t.test("upstream failure returns 502 json", async () => {
    const dead = createServer({
      opencodeUrl: "http://127.0.0.1:1",
      password,
      staticDir,
    })
    const p = await listen(dead)
    try {
      const r = await fetchText(`http://127.0.0.1:${p}/api/sessions`)
      assert.equal(r.status, 502)
      assert.match(r.headers.get("content-type"), /application\/json/)
      const parsed = JSON.parse(r.text)
      assert.equal(typeof parsed.error, "string")
      assert.ok(!r.text.includes(password))
    } finally {
      await close(dead)
    }
  })
})
