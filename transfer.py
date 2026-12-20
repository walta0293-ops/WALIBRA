"""Resumable HTTP upload client (no Kivy). Continues from the byte the Receiver already holds."""
import hashlib, http.client, json, os, socket, time
from urllib.parse import quote

class Cancelled(Exception):
    """Raised by the progress callback to stop an upload on purpose (never retried)."""


def _get(ip, port, path, timeout=20):
    c = http.client.HTTPConnection(ip, port, timeout=timeout)
    try:
        c.request("GET", path); r = c.getresponse(); return r.status, json.loads(r.read() or b"{}")
    finally:
        c.close()

def probe_receiver(ip, port, timeout=2.0):
    """True if a WALIBRA media server answers at ip:port. The probe is
    deliberately UNAUTHENTICATED: the Receiver replies 403 {"error":
    "token"}, which identifies it without ever sending the upload token
    to an address that might turn out to be a router or another phone
    (gateway fallbacks are guessed addresses)."""
    try:
        status, d = _get(ip, port, "/probe", timeout=timeout)
    except Exception:
        return False
    if status == 200 and isinstance(d, dict) and d.get("walibra"):
        return True
    # Older Receiver without /probe answers 403 {"error":"token"}.
    return status == 403 and isinstance(d, dict) and d.get("error") == "token"


def choose_reachable_ip(candidates, port, token="", timeout=2.0):
    """Probe candidate Receiver addresses (advertised + gateway fallbacks)
    and return the first that answers, or "" when none does. Returning a
    dead address here used to make every upload retry the same wrong IP
    and fail with no explanation. `token` is accepted for compatibility
    but never sent by the probe (see probe_receiver)."""
    seen = []
    for ip in candidates or []:
        ip = str(ip or "").strip()
        if ip and ip not in seen:
            seen.append(ip)
    for ip in seen:
        if probe_receiver(ip, port, timeout=timeout):
            return ip
    return ""


_digest_cache = {}

def sha256_file(path):
    try:
        st = os.stat(path)
        key = (os.path.abspath(path), st.st_size, int(st.st_mtime))
    except OSError:
        key = None
    if key and key in _digest_cache:
        return _digest_cache[key]
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(4 << 20), b""): h.update(b)
    digest = h.hexdigest()
    if key:
        _digest_cache[key] = digest
    return digest

def _fast_conn(ip, port, timeout=30):
    c = http.client.HTTPConnection(ip, port, timeout=timeout)
    c.connect()
    try:
        c.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        c.sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1 << 20)
    except OSError:
        pass
    return c

def upload_resumable(ip, port, token, path, progress=None, retries=3, chunk=4194304, sleep=time.sleep):
    size = os.path.getsize(path); name = os.path.basename(path)
    digest = sha256_file(path)
    q = "t=%s&name=%s&size=%d&sha256=%s" % (token, quote(name), size, digest)
    last_err = None
    for attempt in range(retries + 1):
        try:
            status, d = _get(ip, port, "/has?" + q)
            if status != 200: raise RuntimeError("receiver /has HTTP %s: %s" % (status, d))
            if d.get("has") and d.get("sha256", digest) == digest: return d["name"]
            offset = int(d.get("partial", 0) or 0)
            c = _fast_conn(ip, port, timeout=30)
            try:
                c.putrequest("POST", "/upload?%s&offset=%d" % (q, offset))
                c.putheader("Content-Length", str(size - offset)); c.endheaders()
                sent = offset
                with open(path, "rb") as f:
                    f.seek(offset)
                    while True:
                        b = f.read(chunk)
                        if not b: break
                        c.send(b); sent += len(b)
                        if progress: progress(sent, size)
                r = c.getresponse(); raw = r.read()
                try: body = json.loads(raw or b"{}")
                except ValueError: body = {"error": "invalid receiver response"}
                if r.status not in (200, 202): body.setdefault("error", "HTTP %d" % r.status)
            finally:
                c.close()
            if body.get("done") and "name" in body: return body["name"]
            last_err = body.get("error", "incomplete")
        except Cancelled:
            raise
        except (OSError, http.client.HTTPException, ValueError) as e:
            last_err = e
        if attempt < retries: sleep(min(8, 1 + attempt * 2))
    raise RuntimeError("upload failed: %s" % last_err)


def upload_pyproject(ip, port, token, proj, path, rel=None, progress=None, timeout=60):
    """Send one .py file (kept at `rel`) or a .zip (replaces the whole project) to the Receiver. -> response dict. Raises on failure."""
    size = os.path.getsize(path); digest = sha256_file(path)
    is_zip = path.lower().endswith(".zip")
    q = "t=%s&proj=%s&sha256=%s" % (token, quote(proj), digest)
    if not is_zip: q += "&rel=" + quote(rel or os.path.basename(path))
    c = _fast_conn(ip, port, timeout=timeout)
    try:
        c.putrequest("POST", ("/pyzip?" if is_zip else "/pyfile?") + q)
        c.putheader("Content-Length", str(size)); c.endheaders()
        sent = 0
        with open(path, "rb") as f:
            while True:
                b = f.read(1048576)
                if not b: break
                c.send(b); sent += len(b)
                if progress: progress(sent, size)
        r = c.getresponse(); raw = r.read()
        try: body = json.loads(raw or b"{}")
        except ValueError: body = {"error": "invalid receiver response"}
        if r.status != 200 or not body.get("ok"):
            raise RuntimeError(str(body.get("result") or body.get("error") or "HTTP %d" % r.status))
        return body
    finally:
        c.close()


def upload_resumable_multi(candidates, port, token, path, progress=None):
    """Upload to the first candidate address that works. A single stale
    advertised address (hotspot restarted, subnet changed) must not fail
    the whole send when another candidate reaches the Receiver."""
    errors = []
    for ip in candidates or []:
        ip = str(ip or "").strip()
        if not ip:
            continue
        # Probe unauthenticated first: the upload token must never be
        # sent to a guessed gateway address that is not the Receiver.
        if not probe_receiver(ip, port):
            errors.append("%s: لا يرد" % ip)
            continue
        try:
            return ip, upload_resumable(ip, port, token, path,
                                        progress=progress, retries=1)
        except Cancelled:
            raise
        except Exception as e:
            errors.append("%s: %s" % (ip, e))
    raise RuntimeError("تعذر الوصول إلى جهاز العرض عبر الواي فاي على أي عنوان (%s). "
                       "تأكد أن نقطة الاتصال تعمل في هاتف المستقبل وأن هذا الهاتف "
                       "مشبوك عليها، ثم أعد الإرسال" % ("؛ ".join(errors) or "لا عناوين"))
