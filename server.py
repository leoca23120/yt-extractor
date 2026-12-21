import os, sys, json, time, threading, subprocess, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

SECRET = os.environ.get("SECRET", "")
PORT = int(os.environ.get("PORT", "10000"))
COOKIES = "/tmp/cookies.txt"

if os.environ.get("COOKIES") and not os.path.exists(COOKIES):
    with open(COOKIES, "w", encoding="utf-8") as fh:
        fh.write(os.environ["COOKIES"])

CLIENTES = ["tv_simply", "android_vr", "mweb", "ios", "web_embedded", "web"]
SEP = "\x1f"

_cache = {}
_lock = threading.Lock()
TTL = 4 * 3600


def args(cliente, extra):
    a = [sys.executable, "-m", "yt_dlp", "--no-playlist", "--no-warnings",
         "--no-progress", "--force-ipv4", "--retries", "2",
         "--socket-timeout", "15", "--user-agent", "Mozilla/5.0"]
    if os.path.exists(COOKIES):
        a += ["--cookies", COOKIES]
    a += ["--extractor-args", "youtube:player_client=" + cliente]
    return a + extra


def correr(cliente, extra, timeout=30):
    p = subprocess.run(args(cliente, extra), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or "fallo")[-200:])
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
        try:
            j = json.loads(correr(c, ["-j", vid]))
            lista = j.get("formats") or ([j] if j.get("url") else [])
            if not lista:
                raise RuntimeError("sin formatos")
            f = elegir(lista)
            ext = (f.get("ext") or "").lower()
            mime = "audio/mp4" if ext in ("m4a", "mp4") else "audio/webm"
            with _lock:
                _cache[vid] = (f["url"], mime, time.time())
            return f["url"], mime, c
        except Exception as e:
            fallos.append(c + ": " + str(e).replace("\n", " ")[-90:])
    raise RuntimeError("todas fallaron -> " + " ;; ".join(fallos)[:400])


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("content-length", str(len(b)))
        self.send_header("access-control-allow-origin", "*")
        self.end_headers()
        self.wfile.write(b)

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
            vid = q.get("id", ["CFPLIaMpGrY"])[0]
            out = {"cookies": os.path.exists(COOKIES),
                   "plugin": os.path.exists("/etc/yt-dlp/plugins/yt_dlp_plugins/extractor/getpot_bgutil_http.py")}
            for c in CLIENTES:
                try:
                    j = json.loads(correr(c, ["-j", vid]))
                    out[c] = str(len(j.get("formats") or [])) + " formatos / " + j.get("title", "")[:30]
                except Exception as e:
                    out[c] = str(e).replace("\n", " ")[:120]
            return self._json(200, out)

        if u.path == "/search":
            term = q.get("q", [""])[0]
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
                items.append({"id": partes[0], "title": partes[1],
                              "channel": partes[2] if len(partes) > 2 else "",
                              "duration": int(partes[3]) if len(partes) > 3 and partes[3].isdigit() else None})
            return self._json(200, {"items": items})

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
