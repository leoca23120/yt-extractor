import express from "express";
import { spawn } from "node:child_process";
import { Readable } from "node:stream";
import { existsSync, readFileSync } from "node:fs";

const PORT = process.env.PORT || 10000;
const SECRET = process.env.SECRET || "";
const app = express();

const HAY_COOKIES = existsSync("/tmp/cookies.txt");

const BASE = [
  "--no-playlist", "--no-warnings", "--no-progress",
  ...(HAY_COOKIES ? ["--cookies", "/tmp/cookies.txt"] : []),
  "--extractor-args", "youtubepot-bgutilhttp:base_url=http://127.0.0.1:4416",
  "--extractor-args", "youtube:player_client=mweb,web_safari,tv,web_embedded;fetch_pot=always",
];

const cache = new Map();

app.use((req, res, next) => {
  res.set("access-control-allow-origin", "*");
  res.set("access-control-expose-headers", "content-range, content-length, accept-ranges");
  if (SECRET && req.query.k !== SECRET) return res.status(401).json({ error: "no autorizado" });
  next();
});

function run(args, ms = 45000) {
  return new Promise((ok, ko) => {
    const p = spawn("yt-dlp", args);
    let out = "", err = "", listo = false;
    const t = setTimeout(() => {
      if (listo) return;
      listo = true;
      try { p.kill("SIGKILL"); } catch (_) {}
      ko(new Error("timeout"));
    }, ms);
    p.stdout.on("data", (d) => (out += d));
    p.stderr.on("data", (d) => (err += d));
    p.on("close", (c) => {
      if (listo) return;
      listo = true;
      clearTimeout(t);
      c === 0 ? ok(out) : ko(new Error(err.slice(-1200)));
    });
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

app.get("/debug", async (req, res) => {
  const id = String(req.query.id || "CFPLIaMpGrY");
  const info = { cookies: HAY_COOKIES, cliente: [] };
  if (HAY_COOKIES) {
    try {
      const txt = readFileSync("/tmp/cookies.txt", "utf8");
      info.bytes = txt.length;
      info.lineasYoutube = txt.split("\n").filter((l) => l.includes("youtube.com")).length;
    } catch (e) { info.errorLectura = String(e); }
  }
  try { info.ytdlp = (await run(["--version"])).trim(); } catch (e) { info.ytdlp = String(e.message); }

  for (const c of ["mweb", "web_safari", "tv", "web_embedded", "android_vr"]) {
    try {
      const out = await run([...BASE, "--extractor-args", `youtube:player_client=${c};fetch_pot=always`, "-f", "140/bestaudio", "-j", id]);
      const j = JSON.parse(out);
      info[c] = "OK · " + j.title;
    } catch (e) {
      info[c] = String(e.message).replace(/\s+/g, " ").slice(-160);
    }
  }
  res.json(info);
});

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

app.listen(PORT, "0.0.0.0");
