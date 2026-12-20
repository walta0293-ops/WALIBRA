"""Typewriter paper mode: everything that needs no Kivy (styles, settings cleaning, line wrapping, typing progress).
paperview.py draws it; this file is unit-tested."""
import re

# key -> (display name, bg, paper, ink, lamp default).  Decoration is drawn by paperview.py using the key.
STYLES = {
    "lamp":      dict(name="ورقة داكنة بالمصباح",  bg="#0E0E0E", paper="#3A3835", ink="#0B0805", lamp=True),
    "white":     dict(name="ورقة بيضاء صافية",      bg="#FFFFFF", paper="#FFFFFF", ink="#111111", lamp=False),
    "cream":     dict(name="ورقة كريمية",           bg="#F4EBD6", paper="#F4EBD6", ink="#2B2118", lamp=False),
    "parchment": dict(name="رق قديم",               bg="#B89C6B", paper="#EAD9B5", ink="#3B2A18", lamp=False),
    "lined":     dict(name="دفتر مسطّر",            bg="#FFFDF4", paper="#FFFDF4", ink="#1B2A4A", lamp=False),
    "grid":      dict(name="ورق مربعات",            bg="#F7FBFF", paper="#F7FBFF", ink="#12263F", lamp=False),
    "floral":    dict(name="مزخرفة بالورود",        bg="#FFF1F4", paper="#FFF1F4", ink="#5A2A3A", lamp=False),
    "royal":     dict(name="مزخرفة بإطار ذهبي",     bg="#FBF6E6", paper="#FBF6E6", ink="#2B2118", lamp=False),
    "night":     dict(name="ليل بالنجوم",           bg="#0A1230", paper="#0A1230", ink="#EAF0FF", lamp=False),
    "kraft":     dict(name="ورق كرافت",             bg="#B88B5A", paper="#B88B5A", ink="#2A1B0E", lamp=False),
}
STYLE_ORDER = ("lamp", "white", "cream", "parchment", "lined", "grid", "floral", "royal", "night", "kraft")
MAX_TEXT = 20000

def clean_cfg(d):
    d = d if isinstance(d, dict) else {}
    text = str(d.get("text", ""))
    try: text = text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    except Exception: pass
    style = d.get("style") if d.get("style") in STYLES else "lamp"
    def num(k, default, lo, hi):
        try: return max(lo, min(hi, float(d.get(k, default))))
        except (TypeError, ValueError): return default
    lamp = d.get("lamp", "auto")
    return {"text": text[:MAX_TEXT], "style": style, "speed": int(num("speed", 5, 1, 10)),
            "size": num("size", 3.4, 1.5, 8.0), "font": str(d.get("font") or "")[:80],
            "sound": bool(d.get("sound", True)), "lamp": lamp if lamp in (True, False) else "auto"}

_RTL = re.compile(r"[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFF]")
_LTR = re.compile(r"[A-Za-z]")

def is_rtl(line):
    """First strong character decides the direction of the line."""
    for c in line:
        if _RTL.match(c): return True
        if _LTR.match(c): return False
    return False

def wrap_logical(text, maxw, measure):
    """Split LOGICAL text into rows that fit maxw. measure(row) must return the pixel width of the row as it is drawn.
    Wrapping before shaping keeps Arabic in reading order (first row = first words)."""
    rows = []
    for para in str(text).replace("\r", "").split("\n"):
        cur = ""
        for w in para.split(" "):
            t = (cur + " " + w) if cur else w
            if cur and measure(t) > maxw:
                rows.append(cur); cur = w
            else:
                cur = t
        rows.append(cur)
    return rows

def cps(speed):
    """Characters per second for speed 1..10."""
    return 2.0 + max(1, min(10, int(speed))) * 1.6

class Typist:
    """Typing progress over rows. step() types one character, or does the carriage return at the end of a row."""
    def __init__(self, rows):
        self.rows = list(rows) or [""]
        self.restart()
    def restart(self):
        self.li = 0; self.col = 0; self.done = not any(self.rows)
    def _last(self): return self.li == len(self.rows) - 1
    def step(self):
        """-> 'char' | 'line' | 'done'"""
        if self.done: return "done"
        row = self.rows[self.li]
        if self.col < len(row):
            self.col += 1
            if self._last() and self.col >= len(row): self.done = True
            return "char"
        if self._last(): self.done = True; return "done"
        self.li += 1; self.col = 0
        if self._last() and not self.rows[self.li]: self.done = True
        return "line"
    def last_char(self):
        return self.rows[self.li][self.col - 1] if 0 < self.col <= len(self.rows[self.li]) else ""
    def reveal_all(self):
        self.li = len(self.rows) - 1; self.col = len(self.rows[self.li]); self.done = True
    def revealed(self):
        return sum(len(r) + 1 for r in self.rows[:self.li]) + self.col
    def seek(self, n):
        self.restart()
        while not self.done and self.revealed() < n: self.step()
