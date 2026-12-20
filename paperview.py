"""Typewriter paper screen: paper (plain or decorated), a lamp whose beam follows the caret, and the text typed one
character at a time (carriage-return bell at the end of every row, key sounds, rows scroll up like a real typewriter).
Used by the Receiver (full screen) and by the Sender (small preview, silent). The logic lives in paperlogic.py."""
import math, random

from kivy.clock import Clock
from kivy.graphics import Color, Ellipse, InstructionGroup, Line, Rectangle, RoundedRectangle
from kivy.graphics.texture import Texture
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.utils import get_color_from_hex as H

import paperlogic as PL
import typesound
from protocol import shape

_BEAM = [None]


def beam_texture():
    """Soft warm oval of light (alpha falls off from the centre)."""
    if _BEAM[0] is None:
        n = 64
        buf = bytearray()
        for j in range(n):
            for i in range(n):
                r = math.hypot((i - n / 2.0) / (n / 2.0), (j - n / 2.0) / (n / 2.0))
                a = max(0.0, 1.0 - r) ** 1.5
                buf += bytes((255, 232, 176, int(255 * a)))
        tex = Texture.create(size=(n, n), colorfmt="rgba")
        tex.blit_buffer(bytes(buf), colorfmt="rgba", bufferfmt="ubyte")
        tex.mag_filter = "linear"; tex.min_filter = "linear"
        _BEAM[0] = tex
    return _BEAM[0]


def _flower(g, cx, cy, r, petal, centre="#FFD54F"):
    for k in range(6):
        a = k * math.pi / 3.0
        px, py = cx + math.cos(a) * r * 0.62, cy + math.sin(a) * r * 0.62
        g.add(Color(*H(petal))); g.add(Ellipse(pos=(px - r * 0.42, py - r * 0.42), size=(r * 0.84, r * 0.84)))
    g.add(Color(*H(centre))); g.add(Ellipse(pos=(cx - r * 0.35, cy - r * 0.35), size=(r * 0.7, r * 0.7)))


def _leaf(g, cx, cy, r, ang):
    g.add(Color(*H("#7CB342")))
    px, py = cx + math.cos(ang) * r, cy + math.sin(ang) * r
    g.add(Ellipse(pos=(px - r * 0.45, py - r * 0.22), size=(r * 0.9, r * 0.44)))


class PaperView(FloatLayout):
    def __init__(self, cfg, font="", fonts=None, preview=False, **kw):
        super().__init__(**kw)
        self.cfg = PL.clean_cfg(cfg)
        self.style = PL.STYLES[self.cfg["style"]]
        self.key = self.cfg["style"]
        self.font = font or ""
        fam = self.cfg.get("font")
        if fam and fonts and fonts.get(fam): self.font = fonts[fam]
        self.preview = bool(preview)
        self.sound = bool(self.cfg["sound"]) and not self.preview
        self.speed = self.cfg["speed"]
        lamp = self.cfg["lamp"]
        self.lamp = self.style["lamp"] if lamp == "auto" else bool(lamp)
        self.paused = False; self.caret_on = True
        self.typ = None; self.labels = []; self.rows = []; self.rtl = []
        self._ev = None; self._start = None; self._blink = None
        self._geom = None; self._cl = None
        self._static = InstructionGroup(); self._dyn = InstructionGroup()
        self._beam_col = Color(1, 1, 1, 0.0); self._beam = Rectangle(texture=beam_texture(), pos=(0, 0), size=(1, 1))
        self.canvas.before.add(self._static); self.canvas.before.add(self._beam_col); self.canvas.before.add(self._beam)
        self.canvas.after.add(self._dyn)
        self.bind(size=self._on_size, pos=self._on_size)
        if self.sound: typesound.preload()
        self._blink = Clock.schedule_interval(self._toggle_caret, 0.5)
        Clock.schedule_once(self._on_size, 0)

    # ---------- geometry / drawing ----------
    def _measure(self, s):
        try: return self._cl.get_extents(shape(s))[0]
        except Exception: return len(s) * self.font_px * 0.55

    def _on_size(self, *a):
        W, Hh = self.size
        if W < 60 or Hh < 60: return
        g = (round(W), round(Hh), round(self.x), round(self.y))
        if g == self._geom: return
        self._geom = g
        x0, y0 = self.pos
        self.font_px = max(16.0, min(200.0, self.cfg["size"] / 100.0 * Hh))
        self.line_h = self.font_px * 1.55
        self.mx = W * 0.09; self.maxw = W * 0.82
        self.typing_y = y0 + Hh * 0.42
        self.top_y = y0 + Hh * (0.88 if self.key == "lamp" else 0.93)
        try:
            from kivy.core.text import Label as CoreLabel
            kw = {"font_size": self.font_px}
            if self.font: kw["font_name"] = self.font
            self._cl = CoreLabel(**kw)
        except Exception: self._cl = None
        done_n = self.typ.revealed() if self.typ else 0
        self.rows = PL.wrap_logical(self.cfg["text"], self.maxw, self._measure)
        self.rtl = [PL.is_rtl(r) for r in self.rows]
        self.typ = PL.Typist(self.rows); self.typ.seek(done_n)
        for l in self.labels: self.remove_widget(l)
        self.labels = []
        self._draw_static()
        self._refresh()
        if self._start is None and self._ev is None:
            self._start = Clock.schedule_once(lambda dt: self._begin(), 0.7)

    def _draw_static(self):
        g = self._static; g.clear()
        x0, y0 = self.pos; W, Hh = self.size; st = self.style
        g.add(Color(*H(st["bg"]))); g.add(Rectangle(pos=self.pos, size=self.size))
        k = self.key
        if k == "lamp":
            g.add(Color(*H(st["paper"])))
            g.add(RoundedRectangle(pos=(x0 + W * 0.035, y0 + Hh * 0.04), size=(W * 0.93, Hh * 0.89), radius=[W * 0.08, W * 0.08, 12, 12]))
        elif k == "parchment":
            g.add(Color(*H(st["paper"]))); g.add(Rectangle(pos=self.pos, size=self.size))
            for i in range(14):                                         # darker edges (vignette)
                t = i * W * 0.012
                g.add(Color(0.35, 0.22, 0.08, 0.05))
                g.add(Line(rectangle=(x0 + t, y0 + t, W - 2 * t, Hh - 2 * t), width=W * 0.012))
        elif k in ("lined", "grid"):
            g.add(Color(*H(st["paper"]))); g.add(Rectangle(pos=self.pos, size=self.size))
            lh = self.line_h; y = self.typing_y - lh * 0.3
            while y < y0 + Hh:
                if y > y0:
                    g.add(Color(*(H("#9DB8E0") if k == "lined" else H("#C9DCF0")))); g.add(Line(points=[x0, y, x0 + W, y], width=1))
                y += lh
            y = self.typing_y - lh * 0.3 - lh
            while y > y0:
                g.add(Color(*(H("#9DB8E0") if k == "lined" else H("#C9DCF0")))); g.add(Line(points=[x0, y, x0 + W, y], width=1)); y -= lh
            if k == "grid":
                x = x0
                while x < x0 + W:
                    g.add(Color(*H("#C9DCF0"))); g.add(Line(points=[x, y0, x, y0 + Hh], width=1)); x += lh
            else:
                g.add(Color(*H("#E57373"))); g.add(Line(points=[x0 + W * 0.075, y0, x0 + W * 0.075, y0 + Hh], width=1.4))
                g.add(Color(*H("#E57373"))); g.add(Line(points=[x0 + W * 0.925, y0, x0 + W * 0.925, y0 + Hh], width=1.4))
        elif k == "floral":
            g.add(Color(*H("#F3A6B8"))); g.add(Line(rectangle=(x0 + W * 0.04, y0 + W * 0.04, W * 0.92, Hh - W * 0.08), width=2))
            rng = random.Random(5)
            for (cx, cy, sx, sy) in ((x0, y0, 1, 1), (x0 + W, y0, -1, 1), (x0, y0 + Hh, 1, -1), (x0 + W, y0 + Hh, -1, -1)):
                for i, (dx, dy, r, col) in enumerate(((0.07, 0.05, 0.075, "#F48FB1"), (0.17, 0.035, 0.05, "#FFB74D"), (0.04, 0.15 * W / Hh, 0.05, "#CE93D8"),
                                                       (0.16, 0.115 * W / Hh, 0.04, "#F8BBD0"))):
                    fx, fy = cx + sx * W * dx, cy + sy * (Hh * dy if i else W * 0.05)
                    if i == 0: fy = cy + sy * W * 0.07
                    _leaf(g, fx, fy, W * r * 0.9, math.radians(rng.randint(0, 360)))
                    _flower(g, fx, fy, W * r, col)
        elif k == "royal":
            gold = "#C9A227"
            for inset, wd in ((0.03, 3), (0.045, 1.2)):
                g.add(Color(*H(gold))); g.add(Line(rectangle=(x0 + W * inset, y0 + W * inset, W * (1 - 2 * inset), Hh - 2 * W * inset), width=wd))
            r = W * 0.07
            for (cx, cy, a0) in ((x0 + W * 0.03, y0 + W * 0.03, 0), (x0 + W * 0.97, y0 + W * 0.03, 90),
                                 (x0 + W * 0.97, y0 + Hh - W * 0.03, 180), (x0 + W * 0.03, y0 + Hh - W * 0.03, 270)):
                g.add(Color(*H(gold))); g.add(Line(circle=(cx, cy, r, a0, a0 + 90), width=2))
                g.add(Line(circle=(cx, cy, r * 0.55, a0, a0 + 90), width=1.4))
        elif k == "night":
            rng = random.Random(11)
            for i in range(90):
                sz = rng.choice((1.5, 2, 2.5, 3.5))
                g.add(Color(1, 1, 0.92, rng.uniform(0.35, 0.95)))
                g.add(Ellipse(pos=(x0 + rng.random() * W, y0 + rng.random() * Hh), size=(sz, sz)))
        # white / cream / kraft: only the plain paper colour (already drawn as background)

    def _toggle_caret(self, dt):
        self.caret_on = not self.caret_on; self._draw_dynamic()

    def _row_x(self):
        return self.x + self.mx

    def _caret_x(self):
        t = self.typ
        prefix = self.rows[t.li][:t.col] if t else ""
        w = self._measure(prefix) if prefix else 0
        return (self._row_x() + self.maxw - w) if self.rtl[t.li] else (self._row_x() + w)

    def _label(self, k):
        kw = dict(text="", font_size=self.font_px, color=H(self.style["ink"]), size_hint=(None, None), size=(self.maxw, self.line_h),
                  text_size=(self.maxw, self.line_h), halign="right" if self.rtl[k] else "left", valign="middle")
        if self.font: kw["font_name"] = self.font
        l = Label(**kw)
        self.add_widget(l)
        return l

    def _refresh(self):
        t = self.typ
        if not t: return
        while len(self.labels) <= t.li: self.labels.append(self._label(len(self.labels)))
        for k in range(len(self.labels)):
            l = self.labels[k]
            y = self.typing_y + (t.li - k) * self.line_h - self.line_h * 0.5
            l.pos = (self._row_x(), y)
            if k < t.li: l.text = shape(self.rows[k]) if l.text == "" else l.text
            l.opacity = 0 if (y + self.line_h) > self.top_y else 1
        cur = self.labels[t.li]
        cur.text = shape(self.rows[t.li][:t.col]) if t.col else ""
        self._draw_dynamic()

    def _draw_dynamic(self):
        t = self.typ
        g = self._dyn; g.clear()
        if not t or not self.labels: return
        cx = self._caret_x(); cy = self.typing_y
        lh = self.line_h
        # lamp beam (under the text)
        bw, bh = self.width * 1.1, self.height * 0.55
        self._beam.pos = (cx - bw / 2.0, cy + lh * 0.7 - bh / 2.0); self._beam.size = (bw, bh)
        self._beam_col.a = 0.95 if (self.lamp and self.key == "lamp") else (0.4 if self.lamp else 0.0)
        # rail + capsule that slides under the caret
        if self.lamp:
            ry = cy - lh * 1.15
            g.add(Color(0.1, 0.1, 0.1, 1)); g.add(Rectangle(pos=(self.x, ry), size=(self.width, lh * 0.22)))
            cw, ch = self.width * 0.2, lh * 0.9
            g.add(Color(0.17, 0.17, 0.17, 1)); g.add(RoundedRectangle(pos=(cx - cw / 2, ry - ch * 0.35), size=(cw, ch), radius=[ch / 2]))
            typing = (not self.paused) and not t.done
            for i, col in enumerate(((1, 0.62, 0.2), (0.3, 0.85, 0.4) if typing else (0.35, 0.35, 0.35), (0.3, 0.3, 0.3))):
                g.add(Color(*col, 1)); d = ch * 0.2
                g.add(Ellipse(pos=(cx - cw * 0.14 + i * cw * 0.14 - d / 2, ry + ch * 0.15 - d / 2 + ch * 0.1), size=(d, d)))
        # I-beam caret
        if self.caret_on or not t.done:
            ink = H(self.style["ink"])
            col = (ink[0], ink[1], ink[2], 1) if self.key != "night" else (1, 1, 1, 1)
            if self.key == "lamp": col = (0.07, 0.05, 0.03, 1)
            g.add(Color(*col))
            top, bot, s = cy + lh * 0.42, cy - lh * 0.42, lh * 0.14
            g.add(Line(points=[cx, bot, cx, top], width=1.6))
            g.add(Line(points=[cx - s, top, cx + s, top], width=1.6)); g.add(Line(points=[cx - s, bot, cx + s, bot], width=1.6))

    # ---------- typing ----------
    def _begin(self):
        self._start = None
        self._schedule()

    def _schedule(self):
        if self._ev: self._ev.cancel()
        self._ev = Clock.schedule_interval(self._tick, 1.0 / PL.cps(self.speed))

    def _tick(self, dt):
        t = self.typ
        if not t or self.paused: return
        if t.done:
            self._draw_dynamic(); return False
        ev = t.step()
        if ev == "char":
            if self.sound: typesound.key(t.last_char())
        elif ev == "line":
            if self.sound: typesound.bell()
        self._refresh()
        if t.done: return False

    def control(self, cmd, val=None):
        t = self.typ
        if not t: return False
        if cmd in ("pause", "stop"): self.paused = True
        elif cmd == "resume":
            self.paused = False
            if not t.done and not self._ev: self._schedule()
            elif not t.done: self._schedule()
        elif cmd == "toggle": return self.control("resume" if self.paused else "pause")
        elif cmd == "all": t.reveal_all(); self.paused = True; self._refresh()
        elif cmd == "restart":
            t.restart()
            for l in self.labels: self.remove_widget(l)
            self.labels = []; self.paused = False; self._refresh(); self._schedule()
        elif cmd in ("faster", "slower"):
            self.speed = max(1, min(10, self.speed + (1 if cmd == "faster" else -1))); self._schedule()
        elif cmd == "sound": self.sound = bool(val) and not self.preview
        else: return False
        self._draw_dynamic()
        return True

    def stop(self):
        for e in (self._ev, self._start, self._blink):
            try:
                if e: e.cancel()
            except Exception: pass
        self._ev = self._start = self._blink = None
