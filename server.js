import express from "express";
import { spawn } from "node:child_process";
import { Readable } from "node:stream";
import { existsSync, readFileSync } from "node:fs";

const PORT = process.env.PORT || 10000;
const SECRET = process.env.SECRET || "";
const app = express();

const BASE = [
  "--no-playlist", "--no-warnings", "--no-progress",
  ...(existsSync("/tmp/cookies.txt") ? ["--cookies", "/tmp/cookies.txt"] : []),
  "--extractor-args", "youtube:player_client=web,android,tv_simply",
];

const cache = new Map();

app.use((req, res, next) => {
  res.set("access-control-allow-origin", "*");
  res.set("access-control-expose-headers", "content-range, content-length, accept-ranges");
  if (SECRET && req.query.k !== SECRET) return res.status(401).json({ error: "no autorizado" });
  next();
});

function run(args) {
  return new Promise((ok, ko) => {
    const p = spawn("yt-dlp", args);
    let out = "", err = "";
    p.stdout.on("data", (d) => (out += d));
    p.stderr.on("data", (d) => (err += d));
    p.on("close", (c) => (c === 0 ? ok(out) : ko(new Error(err.slice(-1500)))));
  });
}

async function resolver(id) {
  const hit = cache.get(id);
  if (hit && Date.now() - hit.ts < 4 * 3600_000) return hit;

  const raw = await run([...BASE, "-f", "140/139/251/bestaudio", "-j", id]);
  const info = JSON.parse(raw);
  const f = info.requested_formats?.[0] ?? info;
  const mime = f.ext === "m4a" ? "audio/mp4" : "audio/webm";
  const entry = { url: f.url, mime, ts: Date.now() };
  cache.set(id, entry);
  return entry;
}

app.get("/health", (_req, res) => res.json({ ok: true }));

app.get("/search", async (req, res) => {
  try {
    const q = String(req.query.q ?? "");
    const raw = await run([
      ...BASE, "--flat-playlist",
      "--print", "%(id)s\t%(title)s\t%(uploader)s\t%(duration)s",
      `ytsearch12:${q}`,
    ]);
    const items = raw.trim().split("\n").filter(Boolean).map((line) => {
      const [id, title, channel, duration] = line.split("\t");
      return { id, title, channel, duration: Number(duration) || null };
    });
    res.json({ items });
  } catch (e) {
    res.status(502).json({ error: String(e.message) });
  }
});

app.get("/meta/:id", async (req, res) => {
  try {
    const raw = await run([...BASE, "-j", req.params.id]);
    const i = JSON.parse(raw);
    res.json({ id: i.id, title: i.title, channel: i.uploader, duration: i.duration, thumb: i.thumbnail });
  } catch (e) {
    res.status(502).json({ error: String(e.message) });
  }
});

app.get("/stream/:id", async (req, res) => {
  try {
    const { url, mime } = await resolver(req.params.id);
    const up = await fetch(url, { headers: req.headers.range ? { range: req.headers.range } : {} });
    if (!up.ok && up.status !== 206) throw new Error(`origen ${up.status}`);
    res.status(up.status).set({
      "content-type": mime,
      "accept-ranges": "bytes",
      "content-length": up.headers.get("content-length") ?? "",
      "content-range": up.headers.get("content-range") ?? "",
    });
    Readable.fromWeb(up.body).pipe(res);
  } catch (e) {
    res.status(502).json({ error: String(e.message) });
  }
});

app.get("/debug", async (req, res) => {
  const hay = existsSync("/tmp/cookies.txt");
  const info = { cookies: hay };
  if (hay) {
    try {
      const txt = readFileSync("/tmp/cookies.txt", "utf8");
      info.bytes = txt.length;
      info.primeraLinea = txt.split("\n")[0];
      info.lineasYoutube = txt.split("\n").filter((l) => l.includes("youtube.com")).length;
    } catch (e) { info.errorLectura = String(e); }
  }
  try { info.ytdlp = (await run(["--version"])).trim(); } catch (e) { info.ytdlp = String(e.message); }
  try {
    const out = await run([...BASE, "-v", "-f", "140/bestaudio", "-j", "CFPLIaMpGrY"]);
    info.ok = true; info.titulo = JSON.parse(out).title;
  } catch (e) { info.ok = false; info.traza = String(e.message).slice(-1500); }
  res.json(info);
});

app.listen(PORT, "0.0.0.0");
