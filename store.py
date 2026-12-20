import json, os, threading, time, uuid

DEFAULT = {"memos": [], "pages": [], "templates": [], "playlists": [],
           "schedules": [], "projects": [], "media": [], "scenes": [], "alerts": [], "ideas": [], "log": [], "settings": {}}

class Store:
    def __init__(self, path):
        self.path = path
        self.d = json.loads(json.dumps(DEFAULT))
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                for k, v in data.items():
                    if k in DEFAULT and type(v) is type(DEFAULT[k]):
                        self.d[k] = v
        except Exception:
            # Keep the corrupt file as a backup instead of overwriting it
            # silently on the first save.
            try:
                if os.path.isfile(path):
                    os.replace(path, path + ".corrupt-%d" % int(time.time()))
            except Exception:
                pass

    def save(self, force=False):
        """Write in the background, debounced: saving used to block the UI
        thread on slow phone storage and made the app hang."""
        if force:
            self._write()
            return
        if getattr(self, "_save_timer", None) is not None:
            self._save_timer.cancel()
        self._save_timer = threading.Timer(0.8, self._write)
        self._save_timer.daemon = True
        self._save_timer.start()

    def _write(self):
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.d, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except Exception:
            pass

    def items(self, col, q=""):
        q = q.strip().lower()
        out = [i for i in self.d[col] if not q or q in json.dumps(i, ensure_ascii=False).lower()]
        return sorted(out, key=lambda i: (not i.get("fav"), i.get("name", "")))

    def put(self, col, item):
        item = dict(item)
        item.setdefault("id", uuid.uuid4().hex[:8])
        item["ts"] = int(time.time())
        lst = self.d[col]
        for n, o in enumerate(lst):
            if o["id"] == item["id"]:
                lst[n] = item; break
        else:
            lst.append(item)
        self.save(); return item

    def delete(self, col, id_):
        self.d[col] = [i for i in self.d[col] if i["id"] != id_]
        self.save()

    def log(self, text):
        # Logging used to rewrite the whole data file on every send/ack, which
        # could stall the UI on slow storage. Keep it in memory and flush at
        # most every 5 seconds (put/delete still save immediately).
        self.d["log"].append({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "m": text})
        self.d["log"] = self.d["log"][-200:]
        now = time.time()
        if now - getattr(self, "_log_saved", 0.0) >= 5.0:
            self._log_saved = now
            self.save()

    def export_to(self, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump({k: v for k, v in self.d.items() if k != "log"}, f, ensure_ascii=False)

    def import_from(self, path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("invalid backup file")
        for k in DEFAULT:
            if k in data and k != "log" and type(data[k]) is type(DEFAULT[k]):
                self.d[k] = data[k]
        self.save()
