"""Drawn animated live backgrounds (sea / rain / night road) for the Receiver.
Pure Kivy canvas, capped at ~20 fps and a fixed number of shapes, so a long
TikTok live never heats the phone or stalls the UI."""
import math
from kivy.clock import Clock
from kivy.graphics import Color, Ellipse, Line, Rectangle
from kivy.uix.widget import Widget
from kivy.utils import get_color_from_hex as H

SKY = {"sea": ("#2E3D4A", "#5A6B74"), "rain": ("#0B1220", "#1E2E42"), "road": ("#0A1020", "#2A2A3A")}


class AnimatedBg(Widget):
    def __init__(self, style="road", **kw):
        super().__init__(**kw)
        self.style = style if style in SKY else "road"
        self.phase = 0.0
        self._ev = Clock.schedule_interval(self._tick, 1 / 20.0)
        self.bind(pos=lambda *_: self._draw(), size=lambda *_: self._draw())
        self._draw()

    def stop(self):
        if self._ev:
            self._ev.cancel()
            self._ev = None

    def _tick(self, dt):
        self.phase = (self.phase + dt / 9.0) % 1.0
        self._draw()

    def _draw(self):
        w, h = self.width, self.height
        if w <= 0 or h <= 0:
            return
        x0, y0 = self.x, self.y
        top, bottom = SKY[self.style]
        with self.canvas:
            self.canvas.clear()
            Color(*H(bottom)); Rectangle(pos=(x0, y0), size=(w, h * 0.55))
            Color(*H(top)); Rectangle(pos=(x0, y0 + h * 0.55), size=(w, h * 0.45))
            if self.style == "sea":
                Color(*H("#33454F")); Rectangle(pos=(x0, y0), size=(w, h * 0.42))
                for i in range(6):
                    yy = y0 + h * (0.06 + i * 0.06) + 6 * math.sin(self.phase * 6.28 + i)
                    Color(0.91, 0.94, 0.95, 0.35)
                    Line(points=[x0, yy, x0 + w, yy + 10], width=1.4)
                Color(*H("#101418"))                       # lone chair silhouette
                Rectangle(pos=(x0 + w * 0.44, y0 + h * 0.10), size=(w * 0.12, h * 0.10))
                Ellipse(pos=(x0 + w * 0.465, y0 + h * 0.205), size=(w * 0.07, w * 0.07))
            elif self.style == "rain":
                Color(*H("#E8E4D8")); Ellipse(pos=(x0 + w * 0.72, y0 + h * 0.82), size=(w * 0.13, w * 0.13))
                Color(0.74, 0.82, 0.91, 0.55)
                for i in range(70):
                    rx = x0 + ((i * 97) % 100) / 100.0 * w
                    ry = y0 + (((i * 57) / 100.0 + self.phase * 1.4) % 1.0) * h
                    Line(points=[rx, ry, rx - 5, ry - 30], width=1.1)
            else:                                          # road + moon + stars
                Color(*H("#F0EAD8")); Ellipse(pos=(x0 + w * 0.70, y0 + h * 0.80), size=(w * 0.16, w * 0.16))
                Color(1, 1, 1, 0.65)
                for i in range(50):
                    sx = x0 + ((i * 83) % 100) / 100.0 * w
                    sy = y0 + h * 0.55 + ((i * 41) % 45) / 100.0 * h
                    Ellipse(pos=(sx, sy), size=(2.4, 2.4))
                Color(*H("#14161C"))
                from kivy.graphics import Triangle
                Triangle(points=[x0 + w * 0.40, y0, x0 + w * 0.49, y0 + h * 0.38,
                                 x0 + w * 0.54, y0 + h * 0.38])
                Triangle(points=[x0 + w * 0.40, y0, x0 + w * 0.54, y0 + h * 0.38,
                                 x0 + w * 0.74, y0])
                Color(*H("#E8C18D"))
                for i in range(5):
                    yy = y0 + h * (0.03 + ((i / 5.0 + self.phase) % 1.0) * 0.32)
                    Line(points=[x0 + w * 0.515, yy, x0 + w * 0.525, yy + 22], width=3)
            Color(0, 0, 0, 0.22); Rectangle(pos=(x0, y0), size=(w, h))
