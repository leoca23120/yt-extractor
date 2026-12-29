import os, sys, json, time, shutil, tempfile, threading, subprocess, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

SECRET = os.environ.get("SECRET", "")
PORT = int(os.environ.get("PORT", "10000"))
COOKIES = "/tmp/cookies.txt"

if os.environ.get("COOKIES") and not os.path.exists(COOKIES):
    with open(COOKIES, "w", encoding="utf-8") as fh:
        fh.write(os.environ["COOKIES"])

CLIENTES = ["web_safari", "mweb", "web", "ios", "tv_simply", "android_vr"]
SEP = "\x1f"

_cache = {}
_lock = threading.Lock()
TTL = 4 * 3600

# ---------- YouTube Music (solo metadatos) ----------
MUSIC_HEADERS = {
    "content-type": "application/json",
    "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    "x-youtube-client-name": "67",
    "x-youtube-client-version": "1.20250101.01.00",
    "origin": "https://music.youtube.com",
    "referer": "https://music.youtube.com/",
}
PARAMS = {
    "songs": "EgWKAQIIAWoKEAkQBRAKEAMQBA%3D%3D",
    "albums": "EgWKAQIYAWoKEAkQChAFEAMQBA%3D%3D",
    "artists": "EgWKAQIgAWoKEAkQChAFEAMQBA%3D%3D",
    "playlists": "EgWKAQIoAWoKEAkQChAFEAMQBA%3D%3D",
}
_vis = {"v": None, "t": 0}


def remix(ruta, cuerpo):
    if not _vis["v"] or time.time() - _vis["t"] > 3600:
        base = {"clientName": "WEB_REMIX", "clientVersion": "1.20250101.01.00", "hl": "es", "gl": "ES"}
        r = urllib.request.urlopen(urllib.request.Request(
            "https://music.youtube.com/youtubei/v1/visitor_id",
            data=json.dumps({"context": {"client": base}}).encode(),
            headers=MUSIC_HEADERS), timeout=20)
        _vis["v"] = json.loads(r.read()).get("responseContext", {}).get("visitorData")
        _vis["t"] = time.time()
    ctx = {"client": {"clientName": "WEB_REMIX", "clientVersion": "1.20250101.01.00",
                      "hl": "es", "gl": "ES", "visitorData": _vis["v"]}}
    req = urllib.request.Request(
        "https://music.youtube.com/youtubei/v1/" + ruta,
        data=json.dumps({**cuerpo, "context": ctx}).encode(),
        headers=MUSIC_HEADERS)
    return json.loads(urllib.request.urlopen(req, timeout=20).read())


def nodos(obj, clave, salida):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == clave and isinstance(v, dict):
                salida.append(v)
            nodos(v, clave, salida)
    elif isinstance(obj, list):
        for x in obj:
            nodos(x, clave, salida)


def txt(renderer, idx):
    try:
        runs = renderer["flexColumns"][idx]["musicResponsiveListItemFlexColumnRenderer"]["text"]["runs"]
        return "".join(r.get("text", "") for r in runs)
    except Exception:
        return ""


def id_de(renderer):
    we, be = [], []
    nodos(renderer, "watchEndpoint", we)
    for w in we:
        if w.get("videoId"):
            return w["videoId"], "song"
    nodos(renderer, "browseEndpoint", be)
    for b in be:
        bid = b.get("browseId") or ""
        if bid.startswith("MPREb_"):
            return bid, "album"
        if bid.startswith("UC"):
            return bid, "artist"
        if bid.startswith("VL"):
            return bid[2:], "playlist"
    try:
        return renderer["playlistItemData"]["videoId"], "song"
    except Exception:
        return None, None


def thumb_de(renderer):
    t = []
    nodos(renderer, "musicThumbnailRenderer", t)
    for x in t:
        try:
            return x["thumbnail"]["thumbnails"][-1]["url"]
        except Exception:
            pass
    return None


def mmss(t):
    try:
        partes = [int(x) for x in t.strip().split(":")]
    except Exception:
        return None
    s = 0
    for p in partes:
        s = s * 60 + p
    return s or None


def a_items(data):
    rs = []
    nodos(data, "musicResponsiveListItemRenderer", rs)
    items = []
    for r in rs:
        vid, kind = id_de(r)
        if not vid:
            continue
        trozos = [t.strip() for t in txt(r, 1).split("•")]
        th = thumb_de(r)
        if th:
            th = th.replace("=w120-h120", "=w544-h544")
        items.append({
            "id": vid,
            "kind": kind,
            "title": txt(r, 0),
            "artist": trozos[0] if trozos else "",
            "album": trozos[1] if len(trozos) > 1 else None,
            "thumb": th,
            "duration": mmss(trozos[2]) if len(trozos) > 2 else None,
        })
    return items

# ---------- yt-dlp (audio) ----------
def args(cliente, extra, ck):
    a = [sys.executable, "-m", "yt_dlp", "--no-playlist", "--no-warnings",
         "--no-progress", "--force-ipv4", "--retries", "1",
         "--socket-timeout", "12", "--user-agent", "Mozilla/5.0"]
    if ck:
        a += ["--cookies", ck]
    a += ["--extractor-args", "youtube:player_client=" + cliente]
    return a + extra


def correr(cliente, extra, timeout=20):
    ck = None
    if os.path.exists(COOKIES):
        fd, ck = tempfile.mkstemp(suffix=".txt")
        os.close(fd)
        try:
            shutil.copyfile(COOKIES, ck)
        except Exception:
            ck = None
    try:
        p = subprocess.run(args(cliente, extra, ck), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
    finally:
        if ck:
            try:
                os.unlink(ck)
            except Exception:
                pass
    if p.returncode != 0:
        err = (p.stderr or "fallo").replace("\n", " ")
        raise RuntimeError((err[:300] + " ... " + err[-200:])[-500:])
    return p.stdout


def elegir(formats):
    utiles = [f for f in formats if f.get("url")]
    if not utiles:
        raise RuntimeError("sin formatos utilizables")
    audio = [f for f in utiles if f.get("acodec") not in (None, "none")
             and f.get("vcodec") in (None, "none")]
    if audio:
        audio.sort(key=lambda f: (f.get("ext") == "m4a", f.get("abr") or 0), reverse=True)
        return audio[0]
    completos = [f for f in utiles if f.get("acodec") not in (None, "none")]
    if completos:
        completos.sort(key=lambda f: (f.get("ext") == "mp4", f.get("tbr") or f.get("abr") or 0),
                       reverse=True)
        return completos[0]
    return utiles[0]


def extraer(vid):
    with _lock:
        hit = _cache.get(vid)
        if hit and time.time() - hit[2] < TTL:
            return hit[0], hit[1], "cache"
    fallos = []
    for c in CLIENTES:
        for intento in range(2):
            try:
                j = json.loads(correr(c, ["-f", "ba/b", "-j", vid]))
                f = j if j.get("url") else elegir(j.get("formats") or [])
                ext = (f.get("ext") or "").lower()
                mime = "audio/mp4" if ext in ("m4a", "mp4") else "audio/webm"
                with _lock:
                    _cache[vid] = (f["url"], mime, time.time())
                return f["url"], mime, c
            except Exception as e:
                if intento == 1:
                    fallos.append(c + ": " + str(e).replace("\n", " ")[-90:])
                else:
                    time.sleep(1.5)
    raise RuntimeError("todas fallaron -> " + " ;; ".join(fallos)[:400])


# ---------- servidor ----------
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        try:
            self.send_response(code)
            self.send_header("content-type", "application/json; charset=utf-8")
            self.send_header("content-length", str(len(b)))
            self.send_header("access-control-allow-origin", "*")
            self.end_headers()
            self.wfile.write(b)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("access-control-allow-origin", "*")
        self.send_header("access-control-allow-headers", "authorization, content-type")
        self.send_header("access-control-allow-methods", "GET, OPTIONS")
        self.send_header("content-length", "0")
        self.end_headers()

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)

        if u.path == "/health":
            return self._json(200, {"ok": True})

        if SECRET and q.get("k", [""])[0] != SECRET:
            return self._json(401, {"error": "no autorizado"})

        if u.path == "/debug":
            vid = q.get("id", ["ImGgRztt8EE"])[0]
            out = {"cookies": os.path.exists(COOKIES),
                   "plugin": os.path.exists("/etc/yt-dlp/plugins/yt_dlp_plugins/extractor/getpot_bgutil_http.py")}
            if os.path.exists(COOKIES):
                try:
                    ck = open(COOKIES, encoding="utf-8", errors="replace").read()
                    out["cookie_sid"] = "SID" in ck
                    out["cookie_lineas"] = len([l for l in ck.splitlines() if l and not l.startswith("#")])
                except Exception as e:
                    out["cookie_error"] = str(e)[:80]
            for c in CLIENTES:
                try:
                    j = json.loads(correr(c, ["-j", vid]))
                    fm = j.get("formats") or []
                    con_n = any("&n=" in (f.get("url") or "") for f in fm)
                    out[c] = "%d formatos / n=%s / %s" % (
                        len(fm), "si" if con_n else "no", (j.get("title") or "")[:20])
                except Exception as e:
                    out[c] = str(e).replace("\n", " ")[:120]
            return self._json(200, out)

        if u.path == "/formats":
            vid = q.get("id", ["ImGgRztt8EE"])[0]
            c = q.get("c", [CLIENTES[0]])[0]
            lista = CLIENTES if c == "all" else [c]
            out = {}
            for cl in lista:
                try:
                    out[cl] = correr(cl, ["-v", "-F", vid], 30)[-1500:]
                except Exception as e:
                    out[cl] = "ERROR " + str(e)
            return self._json(200, {"id": vid, "res": out})

        if u.path == "/search":
            term = q.get("q", [""])[0]
            tipo = q.get("type", ["songs"])[0]
            try:
                data = remix("search", {"query": term, "params": PARAMS.get(tipo, PARAMS["songs"])})
                return self._json(200, {"items": a_items(data)})
            except Exception:
                try:
                    out = correr(CLIENTES[0], ["--flat-playlist", "--print",
                                               "%(id)s" + SEP + "%(title)s" + SEP +
                                               "%(uploader)s" + SEP + "%(duration)s",
                                               "ytsearch12:" + term])
                except Exception as e:
                    return self._json(502, {"error": str(e)[-250:]})
                items = []
                for linea in out.strip().split("\n"):
                    partes = linea.split(SEP)
                    if len(partes) < 2 or not partes[0]:
                        continue
                    items.append({"id": partes[0], "kind": "song", "title": partes[1],
                                  "artist": partes[2] if len(partes) > 2 else "",
                                  "album": None, "thumb": None,
                                  "duration": int(partes[3]) if len(partes) > 3 and partes[3].isdigit() else None})
                return self._json(200, {"items": items})

        if u.path == "/browse":
            bid = q.get("id", ["FEmusic_home"])[0]
            try:
                return self._json(200, {"items": a_items(remix("browse", {"browseId": bid}))})
            except Exception as e:
                return self._json(502, {"error": str(e)[-250:]})

        if u.path.startswith("/stream/"):
            vid = u.path.split("/")[-1]
            try:
                url, mime, _via = extraer(vid)
            except Exception as e:
                return self._json(502, {"error": str(e)})
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                if self.headers.get("Range"):
                    req.add_header("Range", self.headers["Range"])
                up = urllib.request.urlopen(req, timeout=30)
            except urllib.error.HTTPError as e:
                with _lock:
                    _cache.pop(vid, None)
                return self._json(502, {"error": "origen " + str(e.code)})
            except Exception as e:
                return self._json(502, {"error": str(e)[:200]})
            self.send_response(up.getcode())
            self.send_header("content-type", mime)
            self.send_header("accept-ranges", "bytes")
            self.send_header("access-control-allow-origin", "*")
            self.send_header("access-control-expose-headers", "content-range, content-length, accept-ranges")
            for h in ("content-length", "content-range"):
                v = up.headers.get(h)
                if v:
                    self.send_header(h, v)
            self.end_headers()
            try:
                while True:
                    trozo = up.read(65536)
                    if not trozo:
                        break
                    self.wfile.write(trozo)
            except Exception:
                pass
            return

        self._json(404, {"error": "ruta desconocida"})


print("Servidor en el puerto %d" % PORT, flush=True)
ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
