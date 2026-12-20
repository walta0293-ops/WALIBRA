"""Tiny HTTP server on the Receiver (no Kivy). Token-protected.
Endpoints: GET /has /list /thumb /files /space   POST /upload (resumable) /delete /rename /pyfile /pyzip /pyclear, GET /pylist."""
import hashlib, hmac, json, os, shutil, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

def safe(name):
    n = os.path.basename(name or "").replace("..", "_").strip()
    return n or ("file_%d" % int(time.time()))

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()

def part_path(media_dir, name, size, digest=""):
    # Bind resumable chunks to the content hash so a different file with the
    # same name/size can never inherit another upload's partial bytes.
    suffix = ("." + digest[:16]) if digest else ""
    return os.path.join(media_dir, "%s.%d%s.part" % (name, size, suffix))

def disk_space(path):
    try:
        u = shutil.disk_usage(path)
        return {"free": u.free, "total": u.total}
    except Exception:
        return {"free": 0, "total": 0}

def list_files(media_dir):
    out = []
    for n in sorted(os.listdir(media_dir)):
        p = os.path.join(media_dir, n)
        if os.path.isfile(p):
            st = os.stat(p)
            out.append({"name": n, "size": st.st_size, "mtime": int(st.st_mtime), "partial": n.endswith(".part")})
    return out

MAX_UPLOAD = 512 * 1024 * 1024          # one file may not exceed 512 MB
MIN_FREE_AFTER = 64 * 1024 * 1024       # keep at least this much disk free
MAX_CONCURRENT = 8                      # bounded worker threads: a flood cannot hang the Receiver
LOCK_AFTER = 10                         # wrong-token tries from one address...
LOCK_SECONDS = 60.0                     # ...lock that address out for a minute

def start(port, token, media_dir, list_fn, thumb_fn, py_dir=None):
    """Returns the server; call srv.set_token(new) to rotate the token live
    (pairing / unpairing) without restarting anything."""
    os.makedirs(media_dir, exist_ok=True)
    state = {"token": token}
    gate = threading.BoundedSemaphore(MAX_CONCURRENT)
    fails = {}                          # ip -> [count, locked_until]
    fails_lock = threading.Lock()

    def token_ok(handler, q):
        ip = handler.client_address[0] if handler.client_address else "?"
        now = time.time()
        with fails_lock:
            rec = fails.get(ip)
            if rec and rec[1] > now:
                return 429
        given = q.get("t") or ""
        if hmac.compare_digest(str(given), str(state["token"])):
            with fails_lock:
                fails.pop(ip, None)
            return 200
        with fails_lock:
            rec = fails.setdefault(ip, [0, 0.0])
            rec[0] += 1
            if rec[0] >= LOCK_AFTER:
                rec[0] = 0; rec[1] = now + LOCK_SECONDS
        return 403

    class H(BaseHTTPRequestHandler):
        timeout = 30                    # a stalled client can never hold a worker forever
        def log_message(self, *a): pass

        def handle(self):
            if not gate.acquire(timeout=5):
                return
            try:
                super().handle()
            finally:
                gate.release()

        def reply(self, code, body, ctype="application/json"):
            if not isinstance(body, bytes): body = json.dumps(body).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body)

        def parts(self):
            u = urlparse(self.path)
            return u.path, {k: v[0] for k, v in parse_qs(u.query).items()}

        def do_GET(self):
            try:
                path, q = self.parts()
                if path == "/probe":
                    # Unauthenticated identity probe: must NOT count as a
                    # wrong-token attempt, or repeated probing locks out
                    # the legitimate Sender for 60 s.
                    return self.reply(200, {"walibra": True})
                auth = token_ok(self, q)
                if auth != 200: return self.reply(auth, {"error": "token"})
                if path == "/pylist": return self.py_endpoint(path, q)
                if path == "/has":
                    name = safe(q.get("name")); size = int(q.get("size", -1)); digest = (q.get("sha256") or "").lower()
                    if size < 0 or (digest and (len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest))):
                        return self.reply(400, {"error": "invalid size or sha256"})
                    f = os.path.join(media_dir, name)
                    if os.path.isfile(f) and os.path.getsize(f) == size:
                        actual = sha256_file(f)
                        if digest and actual == digest:
                            return self.reply(200, {"has": True, "name": name, "sha256": actual})
                    pp = part_path(media_dir, name, size, digest)
                    have = os.path.getsize(pp) if os.path.isfile(pp) else 0
                    return self.reply(200, {"has": False, "partial": have if 0 < have < size else 0})
                if path == "/list":
                    return self.reply(200, list_fn().encode("utf-8"))
                if path == "/thumb":
                    b = thumb_fn(q.get("uri", ""))
                    return self.reply(200, b, "image/jpeg") if b else self.reply(404, {"error": "nothumb"})
                if path == "/files":
                    return self.reply(200, {"files": list_files(media_dir), **disk_space(media_dir)})
                if path == "/space":
                    return self.reply(200, disk_space(media_dir))
                self.reply(404, {"error": "path"})
            except Exception as e:
                try: self.reply(500, {"error": str(e)})
                except Exception: pass

        def py_endpoint(self, path, q):
            import pyfiles as PF
            # pd may be a callable so the Receiver's allow-python
            # switch takes effect live, without restarting the server.
            pd = py_dir() if callable(py_dir) else py_dir
            if not pd: return self.reply(404, {"error": "python projects disabled"})
            if path == "/pylist": return self.reply(200, {"projects": PF.list_projects(pd)})
            proj = PF.safe_proj(q.get("proj"))
            if not proj: return self.reply(400, {"error": "invalid project"})
            if path == "/pyclear":
                d = PF.proj_dir(pd, proj)
                if d and os.path.isdir(d): shutil.rmtree(d)
                return self.reply(200, {"ok": True})
            n = int(self.headers.get("Content-Length", 0))
            cap = PF.MAX_ZIP if path == "/pyzip" else PF.MAX_FILE
            if n <= 0 or n > cap: return self.reply(413, {"error": "size"})
            digest = (q.get("sha256") or "").lower()
            os.makedirs(pd, exist_ok=True)
            tmp = os.path.join(pd, ".up_%d_%d.tmp" % (os.getpid(), threading.get_ident()))
            try:
                left = n
                with open(tmp, "wb") as f:
                    while left > 0:
                        b = self.rfile.read(min(1048576, left))
                        if not b: break
                        f.write(b); left -= len(b)
                if left > 0: return self.reply(400, {"error": "incomplete"})
                if digest and PF.sha256_file(tmp) != digest: return self.reply(422, {"error": "sha256"})
                if path == "/pyzip": ok, msg = PF.extract_zip(pd, proj, tmp)
                else: ok, msg = PF.save_file(pd, proj, q.get("rel", ""), tmp)
                return self.reply(200 if ok else 400, {"ok": ok, "result": msg, "project": proj})
            finally:
                try: os.remove(tmp)
                except OSError: pass

        def do_POST(self):
            try:
                path, q = self.parts()
                auth = token_ok(self, q)
                if auth != 200: return self.reply(auth, {"error": "token"})
                if path == "/delete":
                    f = os.path.join(media_dir, safe(q.get("name")))
                    if not os.path.isfile(f): return self.reply(404, {"error": "missing"})
                    os.remove(f); return self.reply(200, {"ok": True})
                if path == "/rename":
                    a = os.path.join(media_dir, safe(q.get("old"))); b = os.path.join(media_dir, safe(q.get("new")))
                    if not os.path.isfile(a): return self.reply(404, {"error": "missing"})
                    if os.path.exists(b): return self.reply(409, {"error": "exists"})
                    os.replace(a, b); return self.reply(200, {"ok": True, "name": os.path.basename(b)})
                if path in ("/pyfile", "/pyzip", "/pyclear"):
                    return self.py_endpoint(path, q)
                if path != "/upload": return self.reply(404, {"error": "path"})
                n = int(self.headers.get("Content-Length", 0)); name = safe(q.get("name"))
                offset = int(q.get("offset", 0) or 0)
                total = int(q.get("size", offset + n) or (offset + n))
                digest = (q.get("sha256") or "").lower()
                if total < 0 or (digest and (len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest))):
                    return self.reply(400, {"error": "invalid size or sha256"})
                if total > MAX_UPLOAD:
                    return self.reply(413, {"error": "الملف أكبر من الحد المسموح (512 ميغابايت). قصّ المقطع أو اضغطه ثم أعد الإرسال"})
                if total - offset > max(0, disk_space(media_dir)["free"] - MIN_FREE_AFTER):
                    return self.reply(507, {"error": "مساحة جهاز العرض لا تكفي لهذا الملف. احذف ملفات قديمة من مدير الملفات ثم أعد الإرسال"})
                if offset < 0 or offset > total or n < 0 or n > total - offset:
                    return self.reply(400, {"error": "invalid upload range"})
                pp = part_path(media_dir, name, total, digest)
                have = os.path.getsize(pp) if os.path.isfile(pp) else 0
                if offset != have:                      # resume point must match what we hold
                    return self.reply(409, {"error": "offset", "have": have})
                left = n
                with open(pp, "ab") as f:
                    while left > 0:
                        b = self.rfile.read(min(1048576, left))
                        if not b: break
                        f.write(b); left -= len(b)
                have = os.path.getsize(pp)
                if have < total:                        # connection dropped: keep the partial file
                    return self.reply(202, {"done": False, "have": have})
                want = digest
                if want and sha256_file(pp) != want:     # corrupted in transit: discard so the client restarts clean
                    os.remove(pp); return self.reply(422, {"error": "sha256"})
                dest = os.path.join(media_dir, name)
                if os.path.exists(dest) and os.path.getsize(dest) == total and (not want or sha256_file(dest) == want):
                    os.remove(pp)
                    return self.reply(200, {"name": os.path.basename(dest), "done": True, "sha256": sha256_file(dest)})
                if os.path.exists(dest): dest = os.path.join(media_dir, "%d_%s" % (int(time.time() * 1000), name))
                os.replace(pp, dest)
                self.reply(200, {"name": os.path.basename(dest), "done": True, "sha256": sha256_file(dest)})
            except Exception as e:
                try: self.reply(500, {"error": str(e)})
                except Exception: pass

    srv = ThreadingHTTPServer(("0.0.0.0", port), H)
    srv.daemon_threads = True
    srv.set_token = lambda new: state.__setitem__("token", new)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
