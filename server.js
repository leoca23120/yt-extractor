import express from "express";
import { spawn } from "node:child_process";
import { Readable } from "node:stream";
import { existsSync, readFileSync, readdirSync } from "node:fs";

const PORT = process.env.PORT || 10000;
const SECRET = process.env.SECRET || "";
const app = express();

const COOKIES = "/tmp/cookies.txt";
const HAY_COOKIES = existsSync(COOKIES);
const PLUGINS = "/etc/yt-dlp/plugins";

const COMUN = ["--no-playlist", "--no-warnings", "--no-progress", "--force-ipv4", "--plugin-dirs", PLUGINS];

const ESTRATEGIAS = [
  { n: "tv_simply", args: ["--extractor-args", "youtube:player_client=tv_simply"] },
  { n: "android_vr", args: ["--extractor-args", "youtube:player_client=android_vr"] },
  { n: "ios", args: ["--extractor-args", "youtube:player_client=ios"] },
  { n: "android", args: ["--extractor-args", "youtube:player_client=android"] },
  { n: "tv_simply_pot", args: ["--extractor-args", "youtube:player_client=tv_simply;fetch_pot=always"] },
  { n: "web_embedded", args: ["--extractor-args", "youtube:player_client=web_embedded"] },
  { n: "web_cookies", c: true, args: ["--extractor-args", "youtube:player_client=web"] },
  { n: "mweb_cookies", c: true, args: ["--extractor-args", "youtube:player_client=mweb;fetch_pot=always"] },
];

const cache = new Map();
let preferida = null;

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
      c === 0 ? ok(out) : ko(new Error(err));
    });
  });
}

const limpio = (s) =>
  s.split("\n")
    .filter((l) => /ERROR|403|Unable|Sign in|not a bot|players|Plugin/i.test(l))
    .slice(0, 3).join(" | ").slice(0, 300);

function argsDe(s, extra = []) {
  return [...COMUN, ...(s.c && HAY_COOKIES ? ["--cookies", COOKIES] : []), ...s.args, ...extra];
}

async function conEstrategia(s, id) {
  const raw = await run(argsDe(s, ["-f", "140/139/251/bestaudio", "-j", id]));
  return JSON.parse(raw);
}

async function extraer(id) {
  const orden = preferida
    ? [ESTRATEGIAS.find((e) => e.n === preferida), ...ESTRATEGIAS.filter((e) => e.n !== preferida)]
    : ESTRATEGIAS;

  const fallos = [];
  for (const s of orden.filter(Boolean)) {
    try {
      const info = await conEstrategia(s, id);
      preferida = s.n;
      const f = info.requested_formats?.[0] ?? info;
      if (!f?.url) throw new Error("sin url");
      const mime = f.ext === "m4a" ? "audio/mp4" : "audio/webm";
      return { url: f.url, mime, via: s.n };
    } catch (e) {
      fallos.push(s.n + ": " + limpio(String(e.message)));
    }
  }
  throw new Error("todas fallaron → " + fallos.join(" ;; ").slice(0, 500));
}

async function resolver(id) {
  const hit = cache.get(id);
  if (hit && Date.now() - hit.ts < 4 * 3600_000) return hit;
  const r = await extraer(id);
  const entry = { ...r, ts: Date.now() };
  cache.set(id, entry);
  return entry;
}

app.get("/health", (_req, res) => res.json({ ok: true }));

app.get("/debug", async (req, res) => {
  const id = String(req.query.id || "CFPLIaMpGrY");
  const out = { cookies: HAY_COOKIES, preferida };

  try { out.ytdlp = (await run(["--version"], 15000)).trim(); } catch (e) { out.ytdlp = "?"; }

  try {
    out.plugins = readdirSync(PLUGINS + "/yt_dlp_plugins/extractor").join(", ") || "vacio";
  } catch (e) { out.plugins = "SIN PLUGINS"; }

  for (const s of ESTRATEGIAS) {
    try {
      const j = await conEstrategia(s, id);
      out[s.n] = "OK · " + j.title;
    } catch (e) { out[s.n] = limpio(String(e.message)) || "error"; }
  }
  res.json(out);
});

app.get("/search", async (req, res) => {
  try {
    const q = String(req.query.q ?? "");
    const s = preferida ? ESTRATEGIAS.find((e) => e.n === preferida) : ESTRATEGIAS[0];
    let raw;
    try {
      raw = await run(argsDe(s, ["--flat-playlist", "--print", "%(id)s\t%(title)s\t%(uploader)s\t%(duration)s", `ytsearch12:${q}`]));
    } catch (_) {
      raw = await run(argsDe(ESTRATEGIAS[0], ["--flat-playlist", "--print", "%(id)s\t%(title)s\t%(uploader)s\t%(duration)s", `ytsearch12:${q}`]));
    }
    const items = raw.trim().split("\n").filter(Boolean).map((line) => {
      const [id, title, channel, duration] = line.split("\t");
      return { id, title, channel, duration: Number(duration) || null };
    });
    res.json({ items });
  } catch (e) {
    res.status(502).json({ error: limpio(String(e.message)) });
  }
});

app.get("/meta/:id", async (req, res) => {
  try {
    const info = await extraer(req.params.id);
    res.json({ id: req.params.id, url: info.url, mime: info.mime, via: info.via });
  } catch (e) {
    res.status(502).json({ error: limpio(String(e.message)) });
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
    res.status(502).json({ error: limpio(String(e.message)) });
  }
});

app.listen(PORT, "0.0.0.0");
