"""WALIBRA 1.0 Receiver: independent layer systems owned by this phone.

Background system (Receiver-owned, persisted, rendered here) stays fixed
across every Sender command. Text and media are separate layers above it,
each replaced by its own command (set_background / set_text / set_media,
clear_text / clear_media); legacy full scenes are decomposed into the same
systems. Media arrives over Wi-Fi (mediaserver.py); BLE carries commands."""
import colorsys, json, os, secrets, threading, time, uuid
from kivy.animation import Animation
from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Rectangle, RoundedRectangle, Line, PushMatrix, PopMatrix, Rotate, Ellipse, Scale
from kivy.metrics import dp
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.button import Button
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.utils import get_color_from_hex as H
import theme as TH
from theme import RoundBtn
from protocol import Reassembler, encode, fragment, shape, to_bytes, dyn_text, BoundedSet
from textreveal import reveal_markup, reveal_steps
import mediaserver
import studio as S
import secure_flow as SF
from devinfo import battery_from, status_line
import typesound
from layers_view import LayersView
from paperview import PaperView
try:
    from library import LibraryIndex
except Exception as _e:                      # sqlite3 not packaged -> run without the media index
    print("library unavailable:", _e)
    class LibraryIndex:
        def __init__(self, *a, **k): pass
        def refresh(self, items): return 0
        def stats(self): return {"total": 0, "image": 0, "video": 0, "audio": 0}
        def set_alias(self, q, a): return False
        def search(self, *a, **k): return []
from commands import parse as parse_command, help_text as command_help
from playback import scene_media, media_ended, clamp_volume
import templates as TPL
import pyrun, pyfiles
import zones as Z
from zones_view import ZonesView
import livekit
import steps as ST
import stickman as SM
import ideas as ID
from animated_bg import AnimatedBg
from layerstate import LayerState, normalize_background

PORT = 8765

HERE = os.path.dirname(os.path.abspath(__file__))
def _fp(n): return os.path.join(HERE, "fonts", n)
# DejaVu first: joined Arabic forms AND Latin letters, digits, brackets (Noto Naskh is Arabic-only -> boxes for Latin).
FONT = next((p for p in (_fp("DejaVuSans.ttf"), _fp("Amiri-Regular.ttf"), _fp("NotoNaskhArabic-Regular.ttf")) if os.path.exists(p)), _fp("DejaVuSans.ttf"))
F = {"font_name": FONT} if os.path.exists(FONT) else {}
import fontlib
BUNDLED = fontlib.bundled()
PICK_BG_REQ = 7312
PERMS = ["android.permission.BLUETOOTH_CONNECT", "android.permission.BLUETOOTH_ADVERTISE",
         "android.permission.BLUETOOTH_SCAN", "android.permission.ACCESS_FINE_LOCATION",
         "android.permission.READ_MEDIA_IMAGES", "android.permission.READ_MEDIA_VIDEO",
         "android.permission.READ_MEDIA_AUDIO", "android.permission.READ_EXTERNAL_STORAGE"]

_ANSI_COLORS = {30: "000000", 31: "ff5555", 32: "50fa7b", 33: "f1fa8c",
                34: "6272a4", 35: "ff79c6", 36: "8be9fd", 37: "f8f8f2",
                90: "6272a4", 91: "ff6e6e", 92: "69ff94", 93: "ffffa5",
                94: "d6acff", 95: "ff92df", 96: "a4ffff", 97: "ffffff"}

def ansi_markup(text):
    """Render terminal output like Python: black screen, ANSI colors,
    clear-screen sequences honoured, Arabic shaped per segment."""
    import re as _re
    text = text or ""
    # honour clear screen: keep only what came after the last clear
    parts = _re.split(r"\x1b\[(?:2J|H|\?25[lh])", text)
    text = parts[-1] if parts else text
    out = []
    open_tags = []
    pos = 0
    for m in _re.finditer(r"\x1b\[([0-9;]*)m", text):
        seg = text[pos:m.start()]
        if seg:
            out.append(shape(seg).replace("[", "&bl;").replace("]", "&br;"))
        codes = [int(c) if c else 0 for c in m.group(1).split(";")]
        for code in codes:
            if code == 0:
                while open_tags:
                    out.append("[/%s]" % open_tags.pop())
            elif code == 1:
                out.append("[b]"); open_tags.append("b")
            elif code == 4:
                out.append("[u]"); open_tags.append("u")
            elif code in _ANSI_COLORS:
                out.append("[color=%s]" % _ANSI_COLORS[code]); open_tags.append("color")
        pos = m.end()
    seg = text[pos:]
    if seg:
        out.append(shape(seg).replace("[", "&bl;").replace("]", "&br;"))
    while open_tags:
        out.append("[/%s]" % open_tags.pop())
    return "".join(out)

def lab(text, size, color, font=None, **kw):
    ff = dict(F)
    if font: ff["font_name"] = font                   # font chosen on the Sender (bundled / downloaded)
    return Label(text=shape(text), font_size=size, color=H(color), **ff, **kw)

def clamp_speed(v):
    try: return max(1, min(10, int(v)))
    except (TypeError, ValueError): return 5

def set_brightness(level):
    """level 0.0-1.0 sets the app window brightness; a negative value restores the system setting."""
    try:
        from android.runnable import run_on_ui_thread
        from jnius import autoclass
        @run_on_ui_thread
        def go():
            act = autoclass("org.kivy.android.PythonActivity").mActivity
            lp = act.getWindow().getAttributes()
            lp.screenBrightness = float(level) if level >= 0 else -1.0
            act.getWindow().setAttributes(lp)
        go()
    except Exception as e:
        print("brightness:", e)

TRANSITIONS = TPL.TRANSITIONS

def keep_awake(enabled=True):
    """Immersive presentation via Java helper, with legacy-flag fallback."""
    try:
        from android.runnable import run_on_ui_thread
        from jnius import autoclass
        @run_on_ui_thread
        def go():
            act = autoclass("org.kivy.android.PythonActivity").mActivity
            try:
                autoclass("org.bleremote.KioskHelper").setImmersive(act, bool(enabled))
            except Exception:
                w = act.getWindow()
                if enabled:
                    w.addFlags(128); w.getDecorView().setSystemUiVisibility(5894)
                else:
                    w.clearFlags(128); w.getDecorView().setSystemUiVisibility(0)
        go()
    except Exception as e:
        print("keep_awake:", e)


class CharacterView(FloatLayout):
    """Stickman or car the Sender drives across the Receiver screen."""
    def __init__(self, **kw):
        super().__init__(**kw)
        self.man = SM.Stickman()
        self.car = SM.Car()
        self.kind = "stickman"
        self.speech = lab("", "20sp", "#FFFFFF", size_hint=(.8, .1),
                          pos_hint={"center_x": .5, "top": .98}, halign="center")
        self.add_widget(self.speech)
        Clock.schedule_interval(self._tick, 1 / 30.0)

    @property
    def actor(self):
        return self.car if self.kind == "car" else self.man

    def command(self, d):
        import time as _t
        kind = str(d.get("kind", "stickman"))
        if kind in ("stickman", "car"):
            self.kind = kind
        self.actor.command(d, _t.time())
        self._draw()

    def _tick(self, dt):
        import time as _t
        if not self.actor.visible:
            return
        self.actor.step(dt, _t.time())
        self._draw()

    def _draw(self):
        self.canvas.clear()
        a = self.actor
        self.speech.text = shape(a.speech) if a.visible and a.speech else ""
        if not a.visible:
            return
        W, Hh = self.width, self.height
        if self.kind == "car":
            self._draw_car(a, W, Hh)
        else:
            self._draw_man(a, W, Hh)

    def _draw_man(self, a, W, Hh):
        unit = Hh * 0.14 * a.size
        ox, oy = a.x * W, a.y * Hh
        j = a.joints()
        def P(name):
            x, y = j[name]
            return (ox + x * unit * a.facing, oy + y * unit)
        with self.canvas:
            Color(*H(a.color))
            hx, hy = P("head")
            Line(circle=(hx, hy, unit * 0.32), width=dp(4))
            Line(points=[*P("neck"), *P("hip")], width=dp(4))
            Line(points=[*P("neck"), *P("elbow_l"), *P("hand_l")], width=dp(4))
            Line(points=[*P("neck"), *P("elbow_r"), *P("hand_r")], width=dp(4))
            Line(points=[*P("hip"), *P("knee_l"), *P("foot_l")], width=dp(4))
            Line(points=[*P("hip"), *P("knee_r"), *P("foot_r")], width=dp(4))
            Color(1, 1, 1, 0.35)
            Line(points=[0, oy, W, oy], width=dp(1.5))

    def _draw_car(self, a, W, Hh):
        unit = Hh * 0.16 * a.size
        ox, oy = a.x * W, a.y * Hh + a.bounce * Hh
        f = a.facing
        bw, bh = unit * 2.6, unit * 0.62
        with self.canvas:
            Color(1, 1, 1, 0.35)
            Line(points=[0, a.y * Hh, W, a.y * Hh], width=dp(1.5))
            Color(*H(a.color))
            RoundedRectangle(pos=(ox - bw / 2, oy + unit * 0.32), size=(bw, bh), radius=[unit * 0.18])
            RoundedRectangle(pos=(ox - bw * 0.28 + (bw * 0.08 if f > 0 else -bw * 0.08), oy + bh + unit * 0.28),
                             size=(bw * 0.52, bh * 0.85), radius=[unit * 0.16])
            Color(0.75, 0.9, 1, 0.95)
            RoundedRectangle(pos=(ox - bw * 0.2 + (bw * 0.08 if f > 0 else -bw * 0.08), oy + bh + unit * 0.38),
                             size=(bw * 0.36, bh * 0.6), radius=[unit * 0.1])
            Color(1, 0.9, 0.4, 1)
            Ellipse(pos=(ox + f * bw * 0.46 - unit * 0.09, oy + unit * 0.55), size=(unit * 0.18, unit * 0.18))
            for dx in (-bw * 0.32, bw * 0.32):
                cx, cy, r = ox + dx, oy + unit * 0.3, unit * 0.3
                Color(0.08, 0.08, 0.1, 1)
                Ellipse(pos=(cx - r, cy - r), size=(r * 2, r * 2))
                Color(1, 1, 1, 1)
                import math as _m
                for k in range(3):
                    ang = a.wheel + k * 2.094
                    Line(points=[cx, cy, cx + r * 0.85 * _m.cos(ang), cy + r * 0.85 * _m.sin(ang)], width=dp(2.5))

class IdeaView(FloatLayout):
    """A user-created animated idea from the Sender, over the scene."""
    def __init__(self, **kw):
        super().__init__(**kw)
        self.actor = ID.IdeaActor()
        self.symbol = Label(text="", font_size="90sp", size_hint=(.6, .35),
                            halign="center", valign="middle", **F)
        self.caption = lab("", "24sp", "#FFFFFF", size_hint=(.9, .12),
                           pos_hint={"center_x": .5, "y": .04}, halign="center")
        self.add_widget(self.symbol); self.add_widget(self.caption)
        Clock.schedule_interval(self._tick, 1 / 30.0)

    def command(self, d):
        import time as _t
        self.actor.command(d, _t.time())
        self._draw()

    def _tick(self, dt):
        import time as _t
        if not self.actor.visible:
            return
        self.actor.step(dt, _t.time())
        self._draw()

    def _draw(self):
        a = self.actor
        if not a.visible:
            self.symbol.text = ""; self.caption.text = ""
            return
        dx, dy, scale, angle = a.transform()
        self.symbol.text = a.idea["symbol"]
        self.symbol.color = H(a.idea["color"])
        self.symbol.font_size = "%dsp" % int(90 * a.idea["size"] * scale)
        self.symbol.pos_hint = {"center_x": a.x + dx, "center_y": a.y + dy}
        self.symbol.canvas.before.clear()
        self.symbol.canvas.after.clear()
        with self.symbol.canvas.before:
            PushMatrix()
            Rotate(angle=angle, origin=self.symbol.center)
        with self.symbol.canvas.after:
            PopMatrix()
        self.caption.text = shape(a.speech or a.idea["text"])

def resolve_fit(fit, path):
    """Auto: measure the real screen and the picture; fill the screen
    (cover) unless that would crop too much of the picture."""
    if fit in ("cover", "contain", "fill"):
        return fit
    try:
        from kivy.core.image import Image as CoreImage
        iw, ih = CoreImage(path).size
        sw, sh = Window.size
        if iw > 0 and ih > 0 and sw > 0 and sh > 0:
            crop = abs((iw / float(ih)) / (sw / float(sh)) - 1.0)
            return "cover" if crop <= 0.45 else "contain"
    except Exception:
        pass
    return "cover"

class Stage(FloatLayout):
    def __init__(self, app, **kw):
        super().__init__(**kw)
        self.app = app
        with self.canvas.before:
            self.c = Color(1, 1, 1, 1)
            self.r = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._u, size=self._u)
        self._evs = []; self._fx = []; self._text_evs = []; self.lbl = None; self.lv = None; self.zv = None; self.pv = None; self.abg = None
        # 1.0 layer containers, bottom -> top. The background container is
        # NEVER cleared by text/media renders: the background belongs to
        # the Receiver system, text/media are independent layers above it.
        self.bg_box = FloatLayout(size_hint=(1, 1), pos_hint={"x": 0, "y": 0})
        self.media_box = FloatLayout(size_hint=(1, 1), pos_hint={"x": 0, "y": 0})
        self.content_box = FloatLayout(size_hint=(1, 1), pos_hint={"x": 0, "y": 0})
        self.text_box = FloatLayout(size_hint=(1, 1), pos_hint={"x": 0, "y": 0})
        for box in (self.bg_box, self.media_box, self.content_box, self.text_box):
            self.add_widget(box)
        self._bg_key = None
        self.has_video = False

    def _u(self, *a): self.r.pos, self.r.size = self.pos, self.size

    def _sched(self, fn, dt, once=False, fx=False, text=False):
        ev = (Clock.schedule_once if once else Clock.schedule_interval)(fn, dt)
        (self._fx if fx else self._text_evs if text else self._evs).append(ev); return ev

    def _clear_fx(self):
        for e in self._fx: e.cancel()
        self._fx = []
        if self.lbl: Animation.cancel_all(self.lbl); self.lbl.opacity = 1

    def stop(self):
        # Stops content layers only; the Receiver background keeps running.
        for view in (self.pv, self.lv, self.zv):
            try:
                if view: view.stop()
            except Exception: pass
        self._clear_fx()
        for e in self._evs + self._text_evs: e.cancel()
        self._evs = []; self._text_evs = []
        self.has_video = False
        self.app.stop_media()

    def _clear_content_boxes(self):
        for box in (self.media_box, self.content_box, self.text_box):
            box.clear_widgets()
        self.lbl = None; self.lv = None; self.zv = None; self.pv = None

    def render_background(self, force=False):
        """Render ONLY the Receiver-owned background layer.

        Called at startup and on an explicit background command. Text and
        media renders never call this with force, and the background widget
        is never cleared by them -- so a text update cannot hide behind,
        or wait for, a background change.
        """
        bg = normalize_background(getattr(self.app, "layers_state", None).background
                                  if getattr(self.app, "layers_state", None) else
                                  self.app.settings.get("fixed_bg"))
        key = (bg.get("kind"), bg.get("color"), bg.get("name"), bg.get("fit"), bg.get("animated"))
        if not force and key == self._bg_key and (bg["kind"] in ("none", "color") or self.bg_box.children):
            return
        self._bg_key = key
        if self.abg is not None:
            try: self.abg.stop()
            except Exception: pass
            self.abg = None
        self.bg_box.clear_widgets()
        try:
            if bg["kind"] == "color":
                self.c.rgba = H(bg["color"])
            elif bg["kind"] == "animated":
                self.c.rgba = H(bg.get("color", "#0D1017"))
                self.abg = AnimatedBg(bg["animated"], size_hint=(1, 1))
                self.bg_box.add_widget(self.abg)
            elif bg["kind"] == "image":
                p = self.app.media_path({"name": bg.get("name", "")})
                if p:
                    self.c.rgba = (0, 0, 0, 1)
                    fit = resolve_fit(bg.get("fit") or "auto", p)
                    try: img = Image(source=p, fit_mode=fit, size_hint=(1, 1), nocache=True)
                    except TypeError: img = Image(source=p, allow_stretch=True, keep_ratio=False, size_hint=(1, 1), nocache=True)
                    self.bg_box.add_widget(img)
                else:
                    self.c.rgba = (0, 0, 0, 1)
            else:
                self.c.rgba = (1, 1, 1, 1)
        except Exception as e:
            print("background:", e)

    # Backwards-compatible name (older call sites / tests).
    def apply_fixed_bg(self):
        self.render_background(force=True)

    def render(self, c, animate=True):
        # Snapshot the outgoing scene so the chosen transition can fade/slide
        # the OLD image away over the NEW one (previously it vanished instantly).
        mode = TPL.normalize_transition(self.app.settings.get("transition", "none")) if animate else "none"
        snapshot = None
        # Never snapshot over a native video (GPU readback stalls, and the
        # snapshot cannot contain the video anyway).
        if mode != "none" and self.children and not getattr(self, "has_video", False):
            try:
                snapshot = self.export_as_image()
                snapshot.size_hint = (1, 1); snapshot.pos_hint = {"center_x": .5, "center_y": .5}
            except Exception:
                snapshot = None
        self.stop(); self._clear_content_boxes()
        Animation.cancel_all(self); self.opacity = 1; self.pos = (0, 0)
        self.render_background()
        if not c:
            return
        try:
            (self.scene if c["kind"] == "scene" else self.design)(c["d"])
        except Exception:
            import traceback
            tb = traceback.format_exc()
            import crashguard; crashguard.record(tb)
            self.stop(); self._clear_content_boxes()
            self.text_box.add_widget(Label(text="Render error:\n" + tb[-700:], color=(0.8, 0, 0, 1), font_size="13sp",
                                  halign="left", valign="top", size_hint=(1, 1)))
            return
        if animate: self.transition_between(snapshot, mode)

    def transition_between(self, snapshot, mode):
        mode = TPL.normalize_transition(mode)
        if snapshot is None or mode == "none":
            return self.transition_in(mode)
        try:
            duration = max(0.15, min(2.0, int(self.app.settings.get("transition_ms", 700) or 700) / 1000.0))
        except (TypeError, ValueError):
            duration = 0.7
        self.add_widget(snapshot)
        props = {"opacity": 0}
        if mode == "slide_left":
            props = {"x": -self.width, "opacity": 0.25}
        elif mode == "slide_right":
            props = {"x": self.width, "opacity": 0.25}
        elif mode == "slide_up":
            props = {"y": self.height, "opacity": 0.25}
        elif mode == "slide_down":
            props = {"y": -self.height, "opacity": 0.25}
        elif mode == "zoom":
            props = {"opacity": 0, "size_hint": (1.35, 1.35)}
        anim = Animation(duration=duration, t="out_quad", **props)
        def drop_snapshot(*_):
            if snapshot.parent is self:
                self.remove_widget(snapshot)
            # Whatever the transition did, text layers finish on top.
            lv = getattr(self, "lv", None)
            if lv is not None and lv.parent is self.text_box:
                self.text_box.remove_widget(lv); self.text_box.add_widget(lv)
        anim.bind(on_complete=drop_snapshot)
        anim.start(snapshot)
        # Failsafe: a snapshot that never finishes animating used to cover
        # the new scene forever -- old text stayed on screen and new text
        # only appeared after a background change forced a redraw.
        Clock.schedule_once(drop_snapshot, duration + 0.6)

    def transition_in(self, mode):
        mode = TPL.normalize_transition(mode)
        try:
            duration = max(0.15, min(2.0, int(self.app.settings.get("transition_ms", 700) or 700) / 1000.0))
        except (TypeError, ValueError):
            duration = 0.7
        if mode == "fade":
            self.opacity = 0
            Animation(opacity=1, duration=duration).start(self)
        elif mode in ("slide", "slide_left", "slide_right"):
            self.x = self.width if mode != "slide_right" else -self.width
            Animation(x=0, duration=duration, t="out_quad").start(self)
        elif mode in ("slide_up", "slide_down"):
            self.y = -self.height if mode == "slide_up" else self.height
            Animation(y=0, duration=duration, t="out_quad").start(self)
        elif mode == "zoom":
            # Safe cross-version fallback: fade entrance; no layout mutation.
            self.opacity = 0
            Animation(opacity=1, duration=duration, t="out_quad").start(self)

    # ---------- scene: background + image/video + audio + animated text ----------
    def paper_scene(self, cfg):
        """Typewriter paper: plain or decorated paper, lamp, text typed character by character."""
        import paperlogic as PL
        c = PL.clean_cfg(cfg)
        self.c.rgba = H(PL.STYLES[c["style"]]["bg"])
        self.pv = PaperView(c, font=FONT if os.path.exists(FONT) else "", fonts=BUNDLED, size_hint=(1, 1))
        self.content_box.add_widget(self.pv)

    def scene(self, sc):
        # Background is rendered by render_background() from Receiver state;
        # a scene dict never paints or replaces it here.
        pass
        if isinstance(sc.get("paper"), dict) and sc["paper"].get("text"):
            return self.paper_scene(sc["paper"])
        if sc.get("zones"): self.zones_scene(sc)           # split screen: independent zones
        t = sc.get("text") or {}
        msgs = [m for m in t.get("msgs", []) if str(m).strip()]
        v, a = sc.get("visual"), sc.get("audio")
        video = self.show_visual(v, msgs, t)
        if a:
            self.app.play_audio_media(a, bool(a.get("loop", True)))
        if msgs and not video: self.text_layer(t, msgs)
        if sc.get("layers"):                       # V8: independent text / ticker / box layers on top
            self.show_layers(S.normalize_scene(sc)["layers"])
        if sc.get("countdown_secs"): self.countdown_layer(sc["countdown_secs"])
        if isinstance(sc.get("raffle"), dict): self.raffle_layer(sc["raffle"])

    def clear_text_widgets(self):
        """Remove only the text layer; background and media keep running."""
        self._clear_fx()
        for e in self._text_evs: e.cancel()
        self._text_evs = []
        if self.lv is not None:
            try: self.lv.stop()
            except Exception: pass
        self.text_box.clear_widgets()
        self.lbl = None; self.lv = None

    def replace_text(self, state):
        """Apply a text-system update in place: background and any playing
        media are untouched, the new text replaces the old immediately."""
        self.clear_text_widgets()
        layers = state.layers or []
        t = state.text or {}
        msgs = [m for m in t.get("msgs", []) if str(m).strip()]
        if getattr(self, "has_video", False):
            if layers:
                self.app.video_overlay(S.normalize_scene({"layers": layers})["layers"])
            elif msgs:
                self.app.video_overlay([{"id": "main", "kind": "text", "text": msgs[0],
                                         "x": 0.04, "y": 0.06, "w": 0.92, "h": 0.18,
                                         "size": 0.09, "color": t.get("color", "#FFFFFF"),
                                         "bg": "#000000", "bg_opacity": 0.45, "align": "center"}])
        else:
            if msgs:
                self.text_layer(t, msgs)
            if layers:
                self.show_layers(S.normalize_scene({"layers": layers})["layers"])
        if state.countdown_secs:
            self.countdown_layer(state.countdown_secs)
        if isinstance(state.raffle, dict):
            self.raffle_layer(state.raffle)
        self._force_redraw()

    def clear_media_widgets(self):
        self.media_box.clear_widgets()
        self.has_video = False

    def show_visual(self, v, msgs=(), t=None):
        """Show/replace only the visual media slot (image or video)."""
        t = t or {}
        self.media_box.clear_widgets()
        vpath = self.app.media_path(v) if v else None
        # Videos selected from the Receiver gallery are played from their original
        # content:// URI. Images are cached locally because Kivy Image needs a file path.
        video = bool(v) and v.get("kind") == "video" and (v.get("src") == "gallery" or bool(vpath))
        if vpath and v.get("kind") == "image":
            fit = resolve_fit(v.get("fit") or "auto", vpath)
            try: z = max(0.2, min(8.0, float(v.get("zoom", 1.0) or 1.0)))
            except (TypeError, ValueError): z = 1.0
            self.media_box.add_widget(Image(source=vpath, fit_mode=fit, size_hint=(z, z), pos_hint={"center_x": .5, "center_y": .5}, nocache=True))
        self.has_video = bool(video)
        if video:
            if any(k in v for k in ("x", "y", "w", "h")):
                self.app.play_video_box(v)
            else:
                self.app.play_video_media(v, bool(v.get("loop", True)), str(msgs[0]) if msgs else "",
                                          t.get("color", "#FFFFFF"), int(t.get("size", 48)))
        return video

    def countdown_layer(self, secs):
        try: left = [max(5, min(600, int(secs)))]
        except (TypeError, ValueError): left = [30]
        l = lab(str(left[0]), "54sp", "#FFD54F", size_hint=(.4, .14),
                pos_hint={"center_x": .5, "top": .99}, halign="center")
        self.text_box.add_widget(l)
        def tick(dt):
            left[0] -= 1
            l.text = shape(str(left[0]) if left[0] > 0 else "انتهى الوقت")
            return left[0] > 0
        self._sched(tick, 1.0, text=True)

    def raffle_layer(self, raffle):
        names = [str(n) for n in (raffle.get("names") or []) if str(n).strip()][:50]
        winner = str(raffle.get("winner") or "")
        if not names or not winner: return
        l = lab(names[0], "48sp", "#FFFFFF", size_hint=(.9, .2),
                pos_hint={"center_x": .5, "center_y": .42}, halign="center")
        self.text_box.add_widget(l)
        st = {"i": 0, "n": 0}
        def spin(dt):
            st["n"] += 1
            if st["n"] >= 30:                      # ~3 s of cycling, then land on the winner
                l.text = shape("الفائز: " + winner); l.color = H("#7CFFB2")
                return False
            st["i"] = (st["i"] + 1) % len(names)
            l.text = shape(names[st["i"]])
            return True
        self._sched(spin, 0.1, text=True)

    def show_layers(self, layers):
        """Layers go into a Kivy view, except over a video: the native player covers Kivy, so native overlay views are used."""
        if getattr(self, "has_video", False):
            self.app.video_overlay(layers); return
        if self.lv is None:
            self.lv = LayersView(font=FONT, fonts=BUNDLED, resolver=self.app.layer_media_path,
                                 size_hint=(1, 1), pos_hint={"x": 0, "y": 0})
        # Text must always end up ABOVE the visual/fixed background, on the
        # first send and on every replacement. Re-adding the view puts it
        # on top of whatever the scene added before it; previously a
        # text-only update could stay behind the background image (or a
        # stale transition snapshot) until a background change forced a
        # full redraw -- the exact symptom reported.
        if self.lv.parent is self.text_box:
            self.text_box.remove_widget(self.lv)
        self.text_box.add_widget(self.lv)
        self.lv.set_layers(layers)
        self._force_redraw()

    def _force_redraw(self):
        """Next frame: exact stage size + fresh label textures, so a text
        update is visible immediately instead of waiting for a resize or
        background change to invalidate the canvas."""
        def redraw(dt):
            lv = getattr(self, "lv", None)
            if lv is not None and lv.parent is self.text_box:
                lv.pos = self.pos; lv.size = self.size
                for rt in list(getattr(lv, "rt", {}).values()):
                    lbl = getattr(rt, "lbl", None)
                    if lbl is not None:
                        try: lbl.texture_update()
                        except Exception: pass
            try: self.canvas.ask_update()
            except Exception: pass
        Clock.schedule_once(redraw, 0)
        Clock.schedule_once(redraw, 0.25)

    def zones_scene(self, sc):
        self.zv = ZonesView(self.app, font=FONT if os.path.exists(FONT) else "", size_hint=(1, 1))
        self.content_box.add_widget(self.zv)
        self.zv.build(sc["zones"])

    def text_layer(self, t, msgs):
        mode = t.get("mode", "static"); speed = clamp_speed(t.get("speed", 5))
        try: size = str(max(8, min(600, int(t.get("size", 48))))) + "sp"
        except (TypeError, ValueError): size = "48sp"
        color = t.get("color", "#000000")
        align = t.get("align", "center")
        fnt = BUNDLED.get(str(t.get("font", ""))) or None; self._tfont = fnt
        if mode in ("ticker_h", "ticker_v"):
            txt = ("     ".join(map(str, msgs))) if mode == "ticker_h" else "\n\n".join(map(str, msgs))
            self._sched(lambda dt: self.ticker(txt, size, color, align, mode, t.get("tdir", "r2l"), speed), 0.2, once=True, text=True)
            return
        # Optional normalized placement sent by Sender's touch-drag preview.
        # Defaults preserve the original centered full-screen layout for old scenes.
        x = max(0.0, min(1.0, float(t.get("x", 0.0))))
        y = max(0.0, min(1.0, float(t.get("y", 0.0))))
        w = max(0.10, min(1.0 - x, float(t.get("w", 1.0))))
        h = max(0.10, min(1.0 - y, float(t.get("h", 1.0))))
        l = lab("", size, color, font=fnt, size_hint=(w, h), pos_hint={"x": x, "y": y},
                halign=align, valign="middle")
        l.bind(size=lambda i, v: setattr(i, "text_size", (v[0] * 0.92, v[1] * 0.92)))
        self.text_box.add_widget(l); self.lbl = l
        st = {"i": 0}
        def show(dt=0):
            self._clear_fx()
            self.effect(l, str(msgs[st["i"] % len(msgs)]), mode, speed)
        show()
        if len(msgs) > 1:
            hold = max(2, int(t.get("hold", 5) or 5))
            def nxt(dt): st["i"] += 1; show()
            self._sched(nxt, hold, text=True)

    def _typewriter(self, l, txt, speed):
        """Letter by letter. The whole text is laid out from the first frame and the unrevealed part is hidden
        (see textreveal.py), so letters never re-order, jump, or change shape while they appear."""
        total = reveal_steps(txt, "typewriter")
        l.markup = True
        l.text = reveal_markup(txt, "typewriter", 0)
        if total <= 0:
            return
        st = {"n": 0}
        chars = [c for c in txt if c != "\n"]
        import typesound; typesound.enabled = bool(self.app.settings.get("type_sound", True)) if hasattr(self, "app") else True
        typesound.preload()
        def step(dt):
            st["n"] += 1
            l.text = reveal_markup(txt, "typewriter", st["n"])
            try:
                i = st["n"] - 1
                if i < len(chars):
                    typesound.key_for(chars[i], "\n" if typesound.line_end(txt, i) else "x")
            except Exception: pass
            return False if st["n"] >= total else None
        self._sched(step, 0.6 / max(1, speed), fx=True)

    def effect(self, l, txt, mode, speed):
        if mode == "typewriter":
            return self._typewriter(l, txt, speed)
        l.markup = False                                   # plain text: user characters are never parsed as markup
        l.text = shape(txt)
        if mode == "blink":
            self._sched(lambda dt: setattr(l, "opacity", 0 if l.opacity > 0.5 else 1), 1.1 - speed * 0.1, fx=True)
        elif mode == "fade":
            l.opacity = 0; Animation(opacity=1.0, duration=3.0 / speed).start(l)
        elif mode == "fade_loop":
            d = 3.0 / speed
            a = Animation(opacity=0.0, duration=d) + Animation(opacity=1.0, duration=d); a.repeat = True; a.start(l)
        elif mode == "color_cycle":                     # auto-changing text colour (rainbow cycle), text itself stays still
            st = {"h": 0.0}
            def step(dt):
                st["h"] = (st["h"] + dt * speed * 0.05) % 1.0
                l.color = (*colorsys.hsv_to_rgb(st["h"], 0.85, 1.0), 1)
            self._sched(step, 1 / 30.0, fx=True)

    def ticker(self, txt, size, color, align, mode, tdir, speed):
        v = 40.0 * speed
        if mode == "ticker_h":
            l = lab(txt, size, color, font=getattr(self, "_tfont", None), size_hint=(None, None)); l.texture_update(); l.size = l.texture_size
            self.text_box.add_widget(l)
            left = tdir == "r2l"
            l.x = self.right if left else self.x - l.width
            def step(dt):
                l.center_y = self.center_y
                if left:
                    l.x -= v * dt
                    if l.right < self.x: l.x = self.right
                else:
                    l.x += v * dt
                    if l.x > self.right: l.x = self.x - l.width
            self._sched(step, 1 / 60.0, text=True)
        else:
            l = lab(txt, size, color, font=getattr(self, "_tfont", None), size_hint=(None, None), halign=align)
            l.text_size = (self.width * 0.92, None); l.texture_update(); l.size = l.texture_size
            self.text_box.add_widget(l); l.center_x = self.center_x; l.y = self.y - l.height
            def step(dt):
                l.center_x = self.center_x; l.y += v * dt
                if l.y > self.top: l.y = self.y - l.height
            self._sched(step, 1 / 60.0, text=True)

    # ---------- designed screen ----------
    def _el_label(self, e, frac, shadow=False):
        op = max(0.05, min(1.0, float(e.get("opacity", 1.0))))
        fg = list(H(e.get("fg", "#000000"))); fg[3] = op
        pos = {"x": e["x"], "y": e["y"]}
        if shadow:
            fg = [0, 0, 0, 0.55 * op]; pos = {"x": e["x"] + 0.004, "y": e["y"] - 0.004}
        kw = {}
        if not shadow and int(e.get("outline", 0) or 0) > 0:
            kw = {"outline_width": int(e["outline"]), "outline_color": list(H(e.get("outline_color", "#000000")))}
        fp = BUNDLED.get(str(e.get("font", "")))                      # per-element font chosen in the Sender designer
        al = e.get("align") if e.get("align") in ("left", "center", "right") else "center"
        l = Label(text=shape(e.get("text", "")), font_size=20, color=fg, **({"font_name": fp} if fp else F), **kw,
                  size_hint=(e["w"], e["h"]), pos_hint=pos, halign=al, valign="middle")
        l.font_size = frac * max(self.height, 1)
        self.bind(height=lambda i, v, l=l, frac=frac: setattr(l, "font_size", frac * v))
        l.bind(size=lambda i, v: setattr(i, "text_size", v))
        with l.canvas.before:
            PushMatrix()
            rot = Rotate(angle=float(e.get("rotation", 0)), origin=l.center)
        l.bind(center=lambda i, v, rot=rot: setattr(rot, "origin", v))
        with l.canvas.after:
            PopMatrix()
        if e.get("bg") and not shadow:
            with l.canvas.before:
                bgc = list(H(e["bg"])); bgc[3] = max(0.05, min(1.0, float(e.get("bg_opacity", 1.0))))
                Color(*bgc); rr = Rectangle(pos=l.pos, size=l.size)
            l.bind(pos=lambda i, v, rr=rr: setattr(rr, "pos", v), size=lambda i, v, rr=rr: setattr(rr, "size", v))
        return l

    def design(self, d):
        # A design carries its own backdrop as content (above the Receiver
        # background, below its elements); it does not replace the
        # Receiver-owned background system.
        backdrop = FloatLayout(size_hint=(1, 1))
        with backdrop.canvas.before:
            Color(*H(d.get("bg", "#FFFFFF")))
            rect = Rectangle(pos=backdrop.pos, size=backdrop.size)
        backdrop.bind(pos=lambda i, v: setattr(rect, "pos", v), size=lambda i, v: setattr(rect, "size", v))
        self.content_box.add_widget(backdrop)
        dyn = []
        for e in d.get("els", []):
            if e.get("hidden"):
                continue
            frac = float(e.get("size", 0.05))
            for shadow in ((True, False) if e.get("shadow") else (False,)):
                l = self._el_label(e, frac, shadow)
                if dyn_text(e) is not None: dyn.append((l, e))
                self.content_box.add_widget(l)
        def tick(dt):
            for l, e in dyn: l.text = shape(dyn_text(e))
        if dyn: tick(0); self._sched(tick, 1.0)

class ReceiverApp(App):
    def build(self):
        Window.clearcolor = (1, 1, 1, 1)
        # The Receiver is normally a clean presentation surface. While it has no
        # content, show a small connection panel so the operator can explicitly
        # enable/retry BLE advertising from the Receiver itself.
        self.root = FloatLayout()
        self.stage = Stage(self)
        self.root.add_widget(self.stage)
        self._build_connection_panel()
        self.rdir = os.path.join(self.user_data_dir, "received"); os.makedirs(self.rdir, exist_ok=True)
        self.pydir = os.path.join(self.user_data_dir, "pyprojects"); os.makedirs(self.pydir, exist_ok=True)
        self.fdir = os.path.join(self.user_data_dir, "fonts"); os.makedirs(self.fdir, exist_ok=True)
        import glob
        for f in glob.glob(os.path.join(self.fdir, "*.[to]tf")): BUNDLED[os.path.splitext(os.path.basename(f))[0]] = f
        self.store = os.path.join(self.user_data_dir, "approved.json")
        self.pstore = os.path.join(self.user_data_dir, "projects.json")
        self.tfile = os.path.join(self.user_data_dir, "token.txt")
        try: self.library = LibraryIndex(os.path.join(self.user_data_dir, "library.sqlite3"))
        except Exception as e:
            print("library:", e)
            class _NoLib:
                def refresh(self, items): return 0
                def stats(self): return {"total": 0, "image": 0, "video": 0, "audio": 0}
                def set_alias(self, q, a): return False
                def search(self, *a, **k): return []
            self.library = _NoLib()
        self.token = self._token()
        self.rid = self._rid()
        self.sec = SF.ReceiverSecurity(os.path.join(self.user_data_dir, "secure.json"), self.rid)
        self.overlay = None; self._pair_ev = None
        self.seen = BoundedSet(); self.ra = Reassembler(); self.ble = None; self.mh = None; self.act = None; self.zvh = None; self.ovh = None; self.box_video = False
        self.base = None; self.projects = {}; self.hidden = False; self.emerg = None
        self.idx = 0; self._pl = None; self._em = None; self._py_busy = set(); self.py_overlay = None; self._py_ev = None
        self.sfile = os.path.join(self.user_data_dir, "settings.json")
        try:
            with open(self.sfile, encoding="utf-8") as f: self.settings = json.load(f)
        except Exception: self.settings = {}
        try:
            import typesound; typesound.enabled = bool(self.settings.get("type_sound", True))   # key sounds for letter-by-letter text
        except Exception: pass
        self._sync_py_button()
        saved_layers = None
        try:
            with open(self.store, encoding="utf-8") as f:
                data = json.load(f)
            self.base = data.get("content"); self.seen = set(data.get("seen", []))
            saved_layers = data.get("layers")
        except Exception: pass
        # 1.0: Receiver-owned layer state. Migrate a pre-1.0 saved scene +
        # fixed_bg setting into independent background/text/media systems.
        if isinstance(saved_layers, dict):
            self.layers_state = LayerState.from_dict(saved_layers)
        else:
            self.layers_state = LayerState.migrate(self.base, self.settings.get("fixed_bg"))
        if isinstance(self.base, dict) and self.base.get("kind") == "scene":
            self.base = None      # scene content now lives in the layer systems
        self._sync_bg_setting()
        try:
            with open(self.pstore, encoding="utf-8") as f: self.projects = json.load(f)
        except Exception: pass
        Clock.schedule_once(lambda dt: self.refresh(), 0.6)
        return self.root

    def _build_connection_panel(self):
        panel = FloatLayout(size_hint=(.94, .66), pos_hint={"center_x": .5, "center_y": .5})
        with panel.canvas.before:
            Color(*H(TH.SURFACE)[:3], .97)
            panel._bg = RoundedRectangle(pos=panel.pos, size=panel.size, radius=[dp(26)])
            Color(*H(TH.BORDER))
            panel._ln = Line(rounded_rectangle=(panel.x, panel.y, panel.width, panel.height, dp(26)), width=1)
        def _sync(w, v):
            w._bg.pos = w.pos; w._bg.size = w.size
            w._ln.rounded_rectangle = (w.x + .5, w.y + .5, max(0, w.width - 1), max(0, w.height - 1), dp(26))
        panel.bind(pos=_sync, size=_sync)
        panel.add_widget(lab("جهاز العرض WALIBRA", "25sp", TH.TEXT,
                             size_hint=(1, .20), pos_hint={"x": 0, "top": .98}, halign="center"))
        panel.add_widget(lab("اتبع الخطوات بالترتيب، وكل خطوة تقول «تم ✔» فقط بعد التحقق منها فعلياً",
                             "15sp", TH.MUTED, size_hint=(.92, .10),
                             pos_hint={"center_x": .5, "y": .80}, halign="center", valign="middle"))
        self.steps_label = lab("", "16sp", TH.TEXT, size_hint=(.94, .34),
                               pos_hint={"center_x": .5, "y": .45}, halign="right", valign="top")
        self.steps_label.bind(size=lambda w, v: setattr(w, "text_size", v))
        panel.add_widget(self.steps_label)
        self.connection_status = lab("جارٍ تجهيز استقبال الاتصال...", "16sp", "#1B7F5C",
                                      size_hint=(.94, .13), pos_hint={"center_x": .5, "y": .31},
                                      halign="center", valign="middle")
        self.connection_status.bind(size=lambda w, v: setattr(w, "text_size", v))
        panel.add_widget(self.connection_status)
        self.connection_button = RoundBtn(text=shape("تشغيل الاتصال"), font_name=FONT,
                                        font_size="17sp", color=(1, 1, 1, 1),
                                        background_normal="", background_color=H(TH.GREEN),
                                        size_hint=(.42, .22), pos_hint={"x": .03, "y": .045})
        self.connection_button.bind(on_release=self.activate_receiver_connection)
        panel.add_widget(self.connection_button)
        bg_button = RoundBtn(text=shape("تغيير الخلفية"), font_name=FONT, font_size="15sp", color=(1, 1, 1, 1),
                           background_normal="", background_color=H(TH.ACCENT),
                           size_hint=(.28, .22), pos_hint={"x": .47, "y": .045})
        bg_button.bind(on_release=lambda *a: self.pick_background())
        panel.add_widget(bg_button)
        sw_button = RoundBtn(text=shape("تبديل الدور"), font_name=FONT, font_size="12sp", color=(1, 1, 1, 1),
                           background_normal="", background_color=H(TH.GREY),
                           size_hint=(.24, .12), pos_hint={"x": .02, "top": .98})
        def _switch(*a):
            import role
            role.clear_role(); role.restart_app()
        sw_button.bind(on_release=_switch)
        panel.add_widget(sw_button)
        self.py_button = RoundBtn(text="", font_name=FONT, font_size="12sp", color=(1, 1, 1, 1), background_normal="",
                                  background_color=H(TH.GREY), size_hint=(.26, .12), pos_hint={"right": .98, "top": .98})
        self.py_button.bind(on_release=lambda *a: self.toggle_py())
        panel.add_widget(self.py_button); self._sync_py_button()
        rm_button = RoundBtn(text=shape("إزالة"), font_name=FONT, font_size="15sp", color=(1, 1, 1, 1),
                           background_normal="", background_color=H(TH.RED),
                           size_hint=(.20, .22), pos_hint={"x": .77, "y": .045})
        rm_button.bind(on_release=lambda *a: self.clear_background())
        panel.add_widget(rm_button)
        hs_button = RoundBtn(text=shape("فتح إعدادات نقطة الاتصال"), font_name=FONT, font_size="15sp",
                             color=(1, 1, 1, 1), background_normal="", background_color=H(TH.GREEN),
                             size_hint=(.48, .11), pos_hint={"x": .02, "y": .165})
        hs_button.bind(on_release=lambda *a: self.open_hotspot_settings())
        panel.add_widget(hs_button)
        wf_button = RoundBtn(text=shape("فتح إعدادات الواي فاي"), font_name=FONT, font_size="15sp",
                             color=(1, 1, 1, 1), background_normal="", background_color=H(TH.ACCENT),
                             size_hint=(.48, .11), pos_hint={"right": .98, "y": .165})
        wf_button.bind(on_release=lambda *a: self.open_wifi_settings())
        panel.add_widget(wf_button)
        self.receiver_panel = panel

    def _show_connection_panel(self, visible):
        if not hasattr(self, "receiver_panel"):
            return
        if visible and self.receiver_panel.parent is None:
            self.root.add_widget(self.receiver_panel)
        elif not visible and self.receiver_panel.parent is not None:
            self.root.remove_widget(self.receiver_panel)

    def _set_connection_status(self, message, color="#1B7F5C"):
        if hasattr(self, "connection_status"):
            self.connection_status.text = shape(message)
            self.connection_status.color = H(color)

    def activate_receiver_connection(self, *args):
        """Enable/retry the Receiver's BLE GATT server and advertising.

        BLE role is intentionally peripheral/server here: Sender scans for this
        Receiver and initiates the GATT connection. This button makes the
        Receiver discoverable; it does not reverse the BLE roles.
        """
        self._set_connection_status("جارٍ تفعيل استقبال الاتصال...")
        try:
            if self.ble is None:
                self.start_ble()
            else:
                state = str(self.ble.getState())
                if state not in ("advertising", "connected"):
                    self.ble.start()
                self.ble_check(0)
            Clock.schedule_once(self.update_receiver_status, 0.8)
        except Exception as e:
            self._set_connection_status("تعذر تشغيل البلوتوث: " + str(e), "#B83A3A")

    def pick_background(self):
        """Choose the fixed background picture from this phone's gallery."""
        if not self.act or not self.mh: return self._set_connection_status("متاح على الأندرويد فقط", "#B83A3A")
        try:
            from jnius import autoclass
            from android import activity
            Intent = autoclass("android.content.Intent")
            i = Intent(Intent.ACTION_OPEN_DOCUMENT); i.addCategory(Intent.CATEGORY_OPENABLE); i.setType("image/*")
            def on_result(req, res, intent):
                if req != PICK_BG_REQ: return
                activity.unbind(on_activity_result=on_result)
                if res != -1 or intent is None or intent.getData() is None: return
                uri = intent.getData().toString()
                self._set_connection_status("جاري نسخ الصورة...")
                def work():
                    name = str(self.mh.copyUri(self.act, uri, self.rdir))
                    def fin(dt):
                        if name:
                            self.layers_state.set_background({"kind": "image", "name": name})
                            self._sync_bg_setting(); self.save_settings(); self.save()
                            self.stage.render_background(force=True)
                            self._set_connection_status("تم تعيين الخلفية", "#8FE3C1")
                        else: self._set_connection_status("تعذر قراءة الصورة", "#B83A3A")
                    Clock.schedule_once(fin, 0)
                threading.Thread(target=work, daemon=True).start()
            activity.bind(on_activity_result=on_result)
            self.act.startActivityForResult(i, PICK_BG_REQ)
        except Exception as e: self._set_connection_status("تعذر فتح المعرض: " + str(e), "#B83A3A")

    def clear_background(self):
        self.layers_state.set_background({"kind": "none"})
        self._sync_bg_setting(); self.save_settings(); self.save()
        self.stage.render_background(force=True)
        self._set_connection_status("تمت إزالة الخلفية", "#8FE3C1")

    def bring_to_front_once(self):
        """Open WALIBRA automatically when the Sender connection is verified."""
        if getattr(self, "_brought_front", False):
            return
        self._brought_front = True
        if not self.settings.get("auto_open_on_connect", True):
            return
        keep_awake()
        try:
            from jnius import autoclass
            autoclass("org.bleremote.KioskHelper").bringToFront(self.act)
        except Exception as e:
            print("bring_to_front:", e)

    def wifi_helper(self):
        if getattr(self, "_wh", None) is None:
            try:
                from jnius import autoclass
                self._wh = autoclass("org.bleremote.WifiHelper")
            except Exception:
                self._wh = False
        return self._wh or None

    def open_wifi_settings(self):
        wh = self.wifi_helper()
        try:
            if wh and self.act: wh.openWifiSettings(self.act)
        except Exception:
            pass

    def open_hotspot_settings(self):
        wh = self.wifi_helper()
        try:
            if wh and self.act: wh.openHotspotSettings(self.act)
        except Exception:
            pass

    def update_receiver_status(self, dt=0):
        try:
            state = str(self.ble.getState()) if self.ble else "idle"
        except Exception:
            state = "error"
        messages = {
            "advertising": ("جاهز للاتصال — افتح Sender واضغط بحث واتصال", "#8FE3C1"),
            "connected": ("تم اتصال Sender بهذا المستقبل عبر Bluetooth", "#8FE3C1"),
            "bt_off": ("البلوتوث مغلق — فعّله في هذا الهاتف", "#B83A3A"),
            "perm_denied": ("صلاحية البلوتوث مرفوضة — امنح التطبيق صلاحية الأجهزة القريبة", "#B83A3A"),
            "starting": ("جارٍ تجهيز خدمة استقبال البلوتوث...", "#DCE8F5"),
            "no_advertiser": ("هذا الهاتف لا يدعم إعلان BLE", "#B83A3A"),
            "idle": ("اضغط تشغيل الاتصال", "#DCE8F5"),
            "error": ("تعذر تشغيل خدمة BLE — اضغط تشغيل الاتصال للمحاولة مجدداً", "#B83A3A"),
        }
        if state.startswith("adv_retrying_"):
            msg, color = ("هاتفك رفض صيغة إعلان البلوتوث — أجرّب صيغة أخف تلقائياً، انتظر ثواني…", "#E8C18D")
        elif state.startswith("adv_failed_"):
            msg, color = ("تعذّر إعلان البلوتوث بكل الصيغ (" + state + ") — أغلق البلوتوث وافتحه ثم اضغط تشغيل الاتصال، وإن تكرر أعد تشغيل الهاتف", "#B83A3A")
        else:
            msg, color = messages.get(state, ("حالة الاتصال: " + state, "#DCE8F5"))
        if time.time() - getattr(self, "_ip_t", 0) > 5:
            self._ip_t = time.time(); self._ip_cache = self._ips()
        ips = getattr(self, "_ip_cache", "")
        msg += "\nعنوان الواي فاي: " + (ips if ips else "لا يوجد — شغّل نقطة الاتصال في هذا الهاتف")
        self._set_connection_status(msg, color)
        if hasattr(self, "steps_label"):
            facts = {"hotspot_or_ip": bool(ips),
                     "ble_advertising": state in ("advertising", "connected")
                     or state.startswith("adv_retrying_"),
                     "sender_paired": bool(getattr(self.sec, "paired", False))
                     and state == "connected",
                     "display_ok": bool(getattr(self, "_display_ok", False))}
            txt = shape(ST.format_steps(ST.receiver_steps(facts)))
            if self.steps_label.text != txt:
                self.steps_label.text = txt
        if state != "connected":
            self._brought_front = False
        return True

    def _rid(self):
        f = os.path.join(self.user_data_dir, "rid.txt")
        try:
            with open(f) as fh:
                v = fh.read().strip()
                if v: return v
        except Exception: pass
        v = uuid.uuid4().hex[:8]
        try:
            with open(f, "w") as fh: fh.write(v)
        except Exception: pass
        return v

    def _token(self):
        try:
            with open(self.tfile) as f: t = f.read().strip()
            if len(t) >= 32: return t
        except Exception: pass
        return self._new_token()                   # migrate the old 10-char token
    def _new_token(self):
        t = secrets.token_hex(16)                  # 128-bit Wi-Fi token
        try:
            with open(self.tfile, "w") as f: f.write(t)
        except Exception: pass
        return t
    def rotate_token(self):
        """New Wi-Fi token on pairing and on unpairing: a former Sender (or
        anyone who saw the old token) loses media-server access immediately."""
        self.token = self._new_token()
        srv = getattr(self, "http_srv", None)
        if srv is not None:
            try: srv.set_token(self.token)
            except Exception: pass
        return self.token

    # ---------- lifecycle ----------
    def on_start(self):
        try:
            Window.bind(on_keyboard=self._on_key)
            Window.bind(on_resize=self._on_resize)
        except Exception as e: print("key:", e)
        keep_awake()
        if self.settings.get("brightness") is not None: set_brightness(self.settings["brightness"])
        try:
            from jnius import autoclass
            self.act = autoclass("org.kivy.android.PythonActivity").mActivity
            self.mh = autoclass("org.bleremote.MediaHelper")
            try: autoclass("org.bleremote.TextRender").cutout(self.act)
            except Exception: pass
        except Exception as e: print("jnius:", e)
        self.http_srv = None
        self.start_http()
        try:
            from android.permissions import request_permissions
            request_permissions(PERMS, lambda p, g: Clock.schedule_once(self.start_ble, 0))
        except Exception: self.start_ble()
        Clock.schedule_interval(self.update_receiver_status, 1.0)

    def _on_key(self, win, key, *a):
        """Android Back: if a video/audio is on screen, stop it and return to the idle screen (so another file can be sent)."""
        if key != 27: return False
        busy = getattr(self.stage, "has_video", False) or self.box_video or getattr(self.stage, "zv", None) is not None
        if not busy: return False
        self.base = None; self.hidden = False; self.emerg = None
        try: self.save()
        except Exception: pass
        self.refresh(); return True

    def on_pause(self): return True
    def on_resume(self):
        keep_awake()
        self._ip_t = 0            # back from settings: re-detect IPs now
        if self.ble: self.ble_check(0)
        self.update_receiver_status()
        if self.settings.get("brightness") is not None: set_brightness(self.settings["brightness"])

    def save_settings(self):
        try:
            with open(self.sfile, "w", encoding="utf-8") as f: json.dump(self.settings, f)
        except Exception as e: print("settings:", e)

    def start_ble(self, *a):
        if self.ble:
            self.ble_check(0); return
        try:
            from jnius import autoclass
            self.ble = autoclass("org.bleremote.BleServer")(self.act)
            try: self.ble.setIdentity(SF.identity_data(self.rid))
            except Exception: pass
            Clock.schedule_interval(self.poll, 0.05)
            Clock.schedule_interval(self.ble_check, 5.0)          # watchdog: restart advertising if it stopped
            self.ble_check(0)
            # Permissions have been requested before this callback; index on a worker thread.
            threading.Thread(target=self.refresh_library_index, daemon=True).start()
        except Exception as e:
            print("BLE start failed:", e)
            import crashguard, traceback; crashguard.record("BLE start failed:\n" + traceback.format_exc())

    def start_http(self):
        """Start the Wi-Fi media server; retried by the watchdog if the port
        was busy at launch (previously it failed once, silently, forever)."""
        if getattr(self, "http_srv", None) is not None:
            return
        try:
            self.http_srv = mediaserver.start(PORT, self.token, self.rdir,
                              lambda: str(self.mh.listMedia(self.act)) if self.mh else "[]",
                              lambda uri: (lambda b: bytes((x & 0xFF) for x in b) if b else None)(self.mh.thumb(self.act, uri, 256)) if self.mh else None,
                              py_dir=lambda: self.pydir if self.settings.get("allow_py") else None)
        except Exception as e:
            self.http_srv = None
            print("http server:", e)

    def ble_check(self, dt):
        """(Re)start the GATT server + advertising whenever it is not running (BT turned on later, etc.)."""
        try:
            self.ble.ensureRunning()
        except Exception as e:
            print("ble_check:", e)
        self.start_http()

    # ---------- media helpers ----------
    def layer_media_path(self, d):
        """Local file of an image layer (uploaded, or copied from the Receiver gallery by prepare())."""
        return self.media_path({"name": d.get("file", "")}) if d.get("src") in ("upload", "gallery") else None

    def media_path(self, m):
        if not m: return None
        p = os.path.join(self.rdir, os.path.basename(str(m.get("name", ""))))
        return p if os.path.isfile(p) else None
    def play_video_media(self, media, loop, text, color, size):
        if not self.mh: return
        try:
            c = 0xFF000000 | int(color.lstrip("#")[:6], 16)
            if c > 0x7FFFFFFF: c -= 1 << 32
            sp = int(max(14, size * 0.6))
            if media.get("src") == "gallery" and media.get("uri"):
                self.mh.playVideoUri(self.act, media["uri"], loop, text, c, sp)
            else:
                path = self.media_path(media)
                if path: self.mh.playVideo(self.act, path, loop, text, c, sp)
            self.check_media_error("video")
        except Exception as e: print("video:", e)
    def install_fonts(self, fonts):
        """Fonts uploaded by the Sender (e.g. downloaded from Google Fonts): keep them and make them selectable by name."""
        if not isinstance(fonts, dict): return
        import re, shutil
        for fam, nm in fonts.items():
            try:
                fam = str(fam)[:60]; src = os.path.join(self.rdir, os.path.basename(str(nm)))
                if not fam or not os.path.isfile(src): continue
                dst = os.path.join(self.fdir, re.sub(r"[^\w\- ]", "_", fam) + (".otf" if src.lower().endswith(".otf") else ".ttf"))
                if not os.path.isfile(dst) or os.path.getsize(dst) != os.path.getsize(src): shutil.copy(src, dst)
                BUNDLED[fam] = dst
            except Exception as e: print("font:", e)

    def play_video_box(self, m):
        """Main video inside a rectangle (x, y, w, h = screen fractions, y from the bottom) using the zone player."""
        d = {"id": "main", "kind": "video", "src": m.get("src"), "name": m.get("name", ""), "uri": m.get("uri", ""),
             "x": float(m.get("x", 0.0)), "y": float(m.get("y", 0.0)), "w": float(m.get("w", 1.0)), "h": float(m.get("h", 1.0)),
             "loop": bool(m.get("loop", True)), "mute": False, "volume": 100}
        self.box_video = True
        self.zone_video(d, True)

    def video_overlay(self, layers):
        """Draw the layers as native views above the video player."""
        if not self.mh: return
        try:
            if self.ovh is None:
                from jnius import autoclass
                self.ovh = autoclass("org.bleremote.OverlayHelper")
            out = []
            for l in layers:
                if l.get("hidden"): continue
                k = l.get("kind")
                o = {kk: l.get(kk) for kk in ("kind", "x", "y", "w", "h", "rotation", "opacity", "anim_in", "dur", "hold",
                                              "align", "color", "bg", "bg_opacity", "size", "fit", "delay", "dur_out")}
                if k == "text": o["text"] = l.get("text", "")
                elif k == "ticker":
                    o["text"] = S.ticker_item(l, 0) if l.get("mode") == "sequential" else S.ticker_text(l)
                    o["scroll"] = l.get("mode") == "continuous"
                elif k == "image": o["path"] = self.layer_media_path(l) or ""
                out.append(o)
            self.ovh.show(self.act, json.dumps(out))
        except Exception as e: print("overlay:", e)

    def update_layers(self, layers):
        """New layers for the scene that is on screen; a playing video is not touched."""
        self._show_connection_panel(False)
        self.stage.show_layers(S.normalize_scene({"layers": layers})["layers"])

    def play_audio_media(self, media, loop):
        if not self.mh: return
        try:
            if media.get("src") == "gallery" and media.get("uri"):
                ok = self.mh.playAudioUri(self.act, media["uri"], loop)
                if not ok:
                    # Fallback for providers that do not support direct MediaPlayer access.
                    name = str(self.mh.copyUri(self.act, media["uri"], self.rdir))
                    if name: self.mh.playAudio(os.path.join(self.rdir, name), loop)
            else:
                path = self.media_path(media)
                if path: self.mh.playAudio(path, loop)
            self.check_media_error("audio")
        except Exception as e: print("audio:", e)
    def _media_error(self):
        try:
            getter = getattr(self.mh, "getLastMediaError", None)
            return str(getter() if getter else getattr(self.mh, "lastMediaError", "") or "")
        except Exception:
            return ""

    def _media_status(self):
        try:
            return str(self.mh.status(self.act)) if self.mh else ""
        except Exception:
            return ""

    def check_media_error(self, kind):
        # Poll for a few seconds: decode errors often arrive after the old
        # single 1.8 s check, and then nobody was told anything.
        state = {"n": 0}
        def check(dt):
            state["n"] += 1
            err = self._media_error()
            if not err:
                if state["n"] < 6:
                    Clock.schedule_once(check, 1.0)
                return
            name = "الفيديو" if kind == "video" else "الصوت"
            msg = "تعذر تشغيل %s على هذا الهاتف (%s). جرّب صيغة %s" % (
                name, err[:80], "MP4" if kind == "video" else "MP3 أو M4A")
            note = lab(msg, "17sp", "#FF8A8A", size_hint=(.94, .16),
                       pos_hint={"center_x": .5, "top": .97}, halign="center", valign="middle")
            self.stage.add_widget(note)
            Clock.schedule_once(lambda *_: self.stage.remove_widget(note) if note.parent is self.stage else None, 10)
        Clock.schedule_once(check, 1.2)

    def stop_media(self):
        if self.mh:
            try: self.mh.stopAudio()
            except Exception: pass
            try: self.mh.stopVideo(self.act)
            except Exception: pass
        if self.zvh is not None:
            try: self.zvh.clear(self.act)
            except Exception: pass
        self.box_video = False
        if self.ovh is not None:
            try: self.ovh.clear(self.act)
            except Exception: pass

    def zone_video(self, z, on=True):
        """Play (or stop) the video of ONE zone with its own native player; the other zones are untouched."""
        if not self.mh: return                              # not on Android
        try:
            if self.zvh is None:
                from jnius import autoclass
                self.zvh = autoclass("org.bleremote.ZoneVideo")
            if not on or z.get("kind") != "video": return self.zvh.stop(self.act, str(z["id"]))
            path = self.media_path(z) or ""
            uri = str(z.get("uri", "")) if z.get("src") == "gallery" else ""
            if not path and not uri: return self.zvh.stop(self.act, str(z["id"]))
            self.zvh.play(self.act, str(z["id"]), path, uri, float(z["x"]), float(z["y"]), float(z["w"]), float(z["h"]),
                          bool(z.get("loop", True)), bool(z.get("mute", False)), float(z.get("volume", 100)) / 100.0)
        except Exception:
            import crashguard, traceback; crashguard.record("zone_video failed:\n" + traceback.format_exc())

    def _zones(self):
        z = self.layers_state.extras.get("zones")
        if isinstance(z, list):
            return z
        b = self.base
        return b["d"].get("zones") or [] if (b and b.get("kind") == "scene") else []

    def control_zone(self, zid, action, value):
        """Pause / resume / restart / volume / mute of ONE video zone. Returns (ok, extra)."""
        zone = Z.find(self._zones(), zid)
        if zone is None or zone.get("kind") != "video": return False, {"result": "هذه المنطقة ليست منطقة فيديو"}
        if self.zvh is None or not self.mh: return False, {"result": "التحكم بالفيديو يعمل على أندرويد فقط"}
        try: self.zvh.control(self.act, zid, action, int(value))
        except Exception as e: return False, {"result": str(e)}
        if action in ("mute", "unmute"): zone["mute"] = (action == "mute")
        if action == "volume": zone["volume"] = int(value); zone["mute"] = False
        return True, {"result": "تم"}

    def set_zone(self, z):
        """Replace the content of one zone of the active split-screen scene. Returns (ok, extra)."""
        holder = {"zones": self._zones()}
        if not holder["zones"]:
            return False, {"result": "أرسل التقسيم أولاً"}
        if not Z.apply_zone(holder, z): return False, {"result": "المنطقة غير موجودة في التقسيم الحالي"}
        self.layers_state.extras["zones"] = holder["zones"]
        self.save()
        zone = Z.find(holder["zones"], z["id"]); zv = getattr(self.stage, "zv", None)
        if zv and not self.hidden and not self.emerg: zv.update(zone)
        return True, {"result": "تم تحديث المنطقة"}

    def media_problem(self, content):
        """Arabic error if a referenced upload is missing or its format cannot
        be shown; None when everything referenced is playable. Previously a
        missing/unsupported file was silently skipped and the screen stayed
        blank with no explanation on either phone."""
        d = content.get("d") or {}
        scenes = [d] if content.get("kind") == "scene" else (d.get("scenes", []) if content.get("kind") == "playlist" else [])
        for sc in scenes:
            if not isinstance(sc, dict): continue
            refs = [(sc.get(k) or {}) for k in ("visual", "audio")]
            refs += [z for z in (sc.get("zones") or []) if isinstance(z, dict)]
            for m in refs:
                kind = m.get("kind")
                if kind not in ("image", "video", "audio"): continue
                name = str(m.get("name") or "")
                err = livekit.media_error(name or "file", kind) if name else None
                if err and m.get("src") != "gallery": return err
                if m.get("src") == "upload" and not self.media_path(m):
                    return "الملف «%s» لم يصل إلى جهاز العرض بعد. تأكد أن الجهازين على نفس الواي فاي ثم أعد الإرسال" % (name[:40] or kind)
            for l in (sc.get("layers") or []):
                if isinstance(l, dict) and l.get("kind") == "image" and l.get("src") == "upload":
                    if not self.media_path({"name": l.get("file", "")}):
                        return "صورة الطبقة لم تصل إلى جهاز العرض بعد. أعد الإرسال بعد التأكد من الواي فاي"
        return None

    def prepare(self, content, done, guard=False, on_superseded=None, channel="scene"):
        gen = None
        if guard:
            gens = getattr(self, "_gens", None)
            if gens is None:
                gens = self._gens = {}
            gens[channel] = gens.get(channel, 0) + 1
            gen = gens[channel]
        """Use Receiver gallery URIs directly for audio/video; cache images for Kivy."""
        d = content["d"]
        scenes = [d] if content["kind"] == "scene" else (d.get("scenes", []) if content["kind"] == "playlist" else [])
        for s_ in scenes: self.install_fonts(s_.get("fonts"))
        # Keep receiver-gallery audio/video as content URIs: no media upload and
        # no duplicate copy. Cache only images because Kivy's Image widget expects
        # a filesystem path rather than a content:// URI.
        need = [(m, "name") for s in scenes for k in ("visual", "audio") for m in [s.get(k)]
                if m and m.get("src") == "gallery" and m.get("kind") == "image"]
        need += [(z, "name") for s in scenes for z in Z.gallery_refs(s)]            # split-screen zones and slides: gallery images too
        need += [(l, "file") for s in scenes for l in (s.get("layers") or [])          # free image layers
                 if isinstance(l, dict) and l.get("kind") == "image" and l.get("src") == "gallery"]
        # Large photos are decoded by Kivy on the UI thread at full size and
        # can freeze/OOM the live screen: make a <=1920px display copy on a
        # worker thread first (original file is kept untouched).
        big = []
        for sc in scenes:
            if not isinstance(sc, dict): continue
            v = sc.get("visual") or {}
            if v.get("kind") == "image" and v.get("src") == "upload":
                p = self.media_path(v)
                if p and os.path.getsize(p) > 2 * 1024 * 1024: big.append((v, "name", p))
        if (not need and not big) or not self.mh: return done(content)
        def run():
            cache = {}
            for m, key in need:
                try:
                    u = m.get("uri", "")
                    if u not in cache: cache[u] = str(self.mh.copyUri(self.act, u, self.rdir))
                    if cache[u]:
                        m["src"] = "upload"; m[key] = cache[u]
                except Exception as e:
                    print("prepare copy:", e)
            for m, key, p in big:
                try:
                    out = os.path.join(self.rdir, "preview_%s_%d_%d.jpg" % (os.path.splitext(os.path.basename(p))[0][:40], os.path.getsize(p), int(os.path.getmtime(p))))
                    if not os.path.isfile(out):
                        try: self.mh.makeThumb(p, out, 1920)
                        except Exception: pass
                    if os.path.isfile(out) and os.path.getsize(out) > 0:
                        m[key] = os.path.basename(out)
                except Exception as e:
                    print("prepare preview:", e)
            def deliver(dt):
                if gen is None or gen == getattr(self, "_gens", {}).get(channel, 0):
                    done(content)
                elif on_superseded:
                    on_superseded()
            Clock.schedule_once(deliver, 0)
        threading.Thread(target=run, daemon=True).start()

    # ---------- state ----------
    def _sync_bg_setting(self):
        """Mirror the Receiver background into settings (persistence +
        backwards compatibility with the fixed_bg setting)."""
        bg = self.layers_state.background
        self.settings["background"] = bg
        if bg["kind"] in ("color", "image"):
            self.settings["fixed_bg"] = bg
        else:
            self.settings.pop("fixed_bg", None)

    def current(self):
        if self.emerg: return self.emerg
        if self.hidden: return None
        b = self.base
        if b and b["kind"] == "playlist":
            sc = b["d"].get("scenes", [])
            return {"kind": "scene", "d": sc[self.idx % len(sc)]} if sc else None
        if b:
            return b
        if self.layers_state.has_content() or self.layers_state.background["kind"] != "none":
            return {"kind": "scene", "d": self.layers_state.compose()}
        return None

    def _on_resize(self, _win, _size):
        Clock.unschedule(self._resize_refresh)
        Clock.schedule_once(self._resize_refresh, 0.3)

    def _resize_refresh(self, _dt):
        try:
            self.refresh()
        except Exception:
            pass

    def _playlist_scene(self):
        b = self.base
        if b and b["kind"] == "playlist":
            sc = b["d"].get("scenes", [])
            return sc[self.idx % len(sc)] if sc else None
        return None

    def _apply_playlist_scene(self):
        sc = self._playlist_scene()
        if isinstance(sc, dict):
            self.layers_state.apply_scene(sc, full=True)
            self._sync_bg_setting()
        self._pl_applied = self.idx

    def refresh(self):
        if self.base and self.base["kind"] == "playlist" and not self.emerg and not self.hidden:
            if getattr(self, "_pl_applied", None) != self.idx:
                self._apply_playlist_scene()
            content = {"kind": "scene", "d": self.layers_state.compose()}
        else:
            content = self.current()
        self.stage.render(content)
        # Show connection controls only while the Receiver is idle/cleared.
        # Real presentation content always has the full screen available.
        self._show_connection_panel(content is None)
        self.schedule_next()

    def schedule_next(self):
        if self._pl: self._pl.cancel(); self._pl = None
        b = self.base
        if not (b and b["kind"] == "playlist" and not self.emerg and not self.hidden): return
        scenes = b["d"].get("scenes", [])
        if len(scenes) < 2: return
        if scene_media(scenes[self.idx % len(scenes)]):
            self._pl = Clock.schedule_interval(self.check_media_end, 1.0)     # advance when the clip finishes
        else:
            self._pl = Clock.schedule_once(self.advance, max(2, int(b["d"].get("secs", 10) or 10)))

    def check_media_end(self, dt):
        try: st = json.loads(str(self.mh.status(self.act)))
        except Exception: return
        if media_ended(st): self.advance(0)

    def advance(self, dt):
        self.idx += 1; self.refresh(); self.schedule_next()

    def set_base(self, c):
        # A full scene is decomposed into the independent layer systems;
        # design/playlist remain whole-content modes above the background.
        if isinstance(c, dict) and c.get("kind") == "scene":
            self.layers_state.apply_scene(c.get("d") or {}, full=True)
            self._sync_bg_setting(); self.save_settings()
            self.base = None
        else:
            self.base = c
        self.idx = 0; self.hidden = False; self.emerg = None
        self._pl_applied = None
        self.save(); self.refresh()

    def save(self):
        tmp = self.store + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"content": self.base, "layers": self.layers_state.to_dict(),
                       "seen": list(self.seen)[-50:]}, f, ensure_ascii=False)
        os.replace(tmp, self.store)

    def save_projects(self):
        with open(self.pstore, "w", encoding="utf-8") as f: json.dump(self.projects, f, ensure_ascii=False)

    # ---------- persistent media library + typed commands ----------
    def refresh_library_index(self):
        try:
            if not self.mh or not self.act: return 0
            raw = str(self.mh.listMedia(self.act))
            items = json.loads(raw or "[]")
            return self.library.refresh(items)
        except Exception as e:
            print("library index:", e)
            return 0

    def control_playback(self, action, value=None):
        """Pause/resume/restart/volume for whatever is currently playing (split-screen 'main' video, or the normal player)."""
        if not self.mh: return False, "التحكم بالوسائط متاح على أندرويد فقط"
        try:
            if action == "volume_delta":
                st = json.loads(str(self.mh.status(self.act)))
                value = max(0, min(100, int(st.get("vol", 50)) + int(value or 0)))
                action = "volume"
            if self.box_video and self.zvh is not None and action in ("pause", "resume", "volume", "restart"):
                if action == "restart": self.zvh.control(self.act, "main", "restart", 0)
                elif action == "volume": self.zvh.control(self.act, "main", "volume", int(value))
                else: self.zvh.control(self.act, "main", action, 0)
                return True, "تم"
            if action == "restart": self.mh.control(self.act, "seek", -1000000000)
            elif action == "volume": self.mh.control(self.act, "volume", int(value))
            else: self.mh.control(self.act, action, 0)
            return True, "تم"
        except Exception as e:
            return False, str(e)

    def run_text_command(self, text):
        cmd = parse_command(text)
        action = cmd.get("action")
        if action == "help": return True, command_help()
        if action == "hide": self.hidden = True; self.refresh(); return True, "تم إخفاء العرض"
        if action == "restore": self.hidden = False; self.refresh(); return True, "تمت استعادة العرض"
        if action == "stop_audio":
            if self.mh:
                try: self.mh.stopAudio()
                except Exception: pass
            return True, "تم إيقاف الصوت"
        if action == "stop_media": self.stop_media(); return True, "تم إيقاف الوسائط"
        if action == "refresh":
            n = self.refresh_library_index()
            return True, "تم تحديث فهرس المكتبة: %d ملف" % n
        if action == "stats":
            st = self.library.stats()
            return True, "المكتبة: %d ملف | صور: %d | فيديو: %d | صوت: %d" % (st['total'], st['image'], st['video'], st['audio'])
        if action == "alias":
            ok = self.library.set_alias(cmd.get('query', ''), cmd.get('alias', ''))
            return ok, ("تم حفظ الاسم البديل" if ok else "لم أجد ملفاً بهذا الاسم")
        if action == "pause":
            ok, msg = self.control_playback("pause"); return ok, ("تم الإيقاف المؤقت" if ok else msg)
        if action == "resume":
            ok, msg = self.control_playback("resume"); return ok, ("تم الاستئناف" if ok else msg)
        if action == "restart_media":
            ok, msg = self.control_playback("restart"); return ok, ("تمت إعادة التشغيل من البداية" if ok else msg)
        if action == "volume_up":
            ok, msg = self.control_playback("volume_delta", 15); return ok, ("تم رفع الصوت" if ok else msg)
        if action == "volume_down":
            ok, msg = self.control_playback("volume_delta", -15); return ok, ("تم خفض الصوت" if ok else msg)
        if action == "volume_set":
            ok, msg = self.control_playback("volume", cmd.get("value", 50)); return ok, ("تم ضبط الصوت" if ok else msg)
        if action == "next":
            b = self.base
            if not (b and b.get("kind") == "playlist"): return False, "لا توجد قائمة تشغيل نشطة"
            self.idx += 1; self.refresh(); self.schedule_next(); return True, "التالي"
        if action == "prev":
            b = self.base
            if not (b and b.get("kind") == "playlist"): return False, "لا توجد قائمة تشغيل نشطة"
            self.idx -= 1; self.refresh(); self.schedule_next(); return True, "السابق"
        rows = self.library.search(cmd.get('query', ''), cmd.get('kind'), newest=bool(cmd.get('newest')), limit=30)
        if action == "search":
            if not rows: return False, "لم يتم العثور على ملفات مطابقة"
            return True, "النتائج: " + "، ".join((r.get('alias') or r['name']) for r in rows[:8])
        if action == "play":
            if not rows: return False, "لم أجد الملف المطلوب. جرّب: تحديث المكتبة"
            item = rows[0]
            media = {"kind": item['kind'], "src": "gallery", "uri": item['uri'],
                     "name": item['name'], "loop": True}
            d = {"audio": media} if item['kind'] == 'audio' else {"visual": media}
            self.apply_media_command(d, lambda ok=True, extra=None: None)
            return True, "جاري تشغيل: %s" % (item.get('alias') or item['name'])
        return False, command_help()

    # ---------- Python runner (paired sender only + local switch) ----------
    def _sync_py_button(self):
        on = bool(getattr(self, "settings", {}).get("allow_py"))
        self.py_button.text = shape("بايثون: مفتوح" if on else "بايثون: مغلق")
        self.py_button.background_color = H(TH.RED if on else TH.GREY)

    def toggle_py(self):
        self.settings["allow_py"] = not self.settings.get("allow_py"); self.save_settings(); self._sync_py_button()

    def show_py_output(self, name, res, secs):
        self.hide_py_output()
        mono = _fp("DejaVuSansMono.ttf")
        ov = FloatLayout()
        with ov.canvas.before:
            Color(0, 0, 0, 1); r = Rectangle(pos=ov.pos, size=ov.size)
        ov.bind(pos=lambda i, v: setattr(r, "pos", v), size=lambda i, v: setattr(r, "size", v))
        head = "%s  %s  (%.1fs)" % ("✔" if res["ok"] else "✘", name, res["secs"])
        ov.add_widget(lab(head, "18sp", "#7CFFB2" if res["ok"] else "#FF8A80", size_hint=(.9, .08),
                          pos_hint={"center_x": .5, "top": .99}, halign="left"))
        from kivy.uix.scrollview import ScrollView
        sv = ScrollView(size_hint=(.94, .78), pos_hint={"center_x": .5, "y": .1}, bar_width=dp(4))
        text = res["out"] or "(لا يوجد ناتج)"
        body = Label(text=ansi_markup(text), markup=True, font_size="16sp", color=H("#FFFFFF"),
                     font_name=mono if os.path.exists(mono) else FONT, size_hint_y=None, halign="left", valign="top")
        body.bind(width=lambda w, v: setattr(w, "text_size", (v, None)))
        def _grow(w, v, sv=sv):
            w.height = v[1] + dp(12)
            Clock.schedule_once(lambda dt: setattr(sv, "scroll_y", 0), 0)
        body.bind(texture_size=_grow)
        sv.add_widget(body); ov.add_widget(sv)
        close = Button(text=shape("إغلاق"), size_hint=(.3, .07), pos_hint={"center_x": .5, "y": .015},
                       background_normal="", background_color=(.25, .3, .38, 1), **F)
        close.bind(on_release=lambda *_: self.hide_py_output()); ov.add_widget(close)
        Window.add_widget(ov); self.py_overlay = ov
        if secs > 0: self._py_ev = Clock.schedule_once(lambda dt: self.hide_py_output(), secs)

    def show_py_live(self, name):
        self.show_py_output(name, {"ok": True, "out": "جارٍ التشغيل…", "secs": 0.0}, 0)
        ov = getattr(self, "py_overlay", None)
        self._py_body = None
        if ov is not None:
            for w in ov.walk():
                if isinstance(w, Label) and "جارٍ" in (w.text or "") or isinstance(w, Label) and w.font_size == 16:
                    self._py_body = w
        # walk order is not guaranteed; find the scroll body explicitly
        if ov is not None:
            for w in ov.walk():
                if w.__class__.__name__ == "ScrollView" and w.children:
                    self._py_body = w.children[0]

    def update_py_live(self, text):
        body = getattr(self, "_py_body", None)
        if body is None:
            return
        now = time.time() if "time" in globals() else 0
        import time as _t
        now = _t.time()
        if now - getattr(self, "_py_live_t", 0) < 0.25:
            self._py_live_pending = text
            if not getattr(self, "_py_live_ev", None):
                def flush(dt):
                    self._py_live_ev = None
                    self._py_live_t = 0
                    self.update_py_live(getattr(self, "_py_live_pending", ""))
                self._py_live_ev = Clock.schedule_once(flush, 0.26)
            return
        self._py_live_t = now
        body.text = ansi_markup("\n".join((text or "").split("\n")[-120:]))

    def hide_py_output(self):
        ev = getattr(self, "_py_ev", None)
        if ev: ev.cancel(); self._py_ev = None
        ov = getattr(self, "py_overlay", None)
        if ov is not None:
            try: Window.remove_widget(ov)
            except Exception: pass
            self.py_overlay = None

    def run_python(self, mid, d, finish):
        """Executes the script on a worker thread (the UI never blocks), shows the output, acknowledges with it."""
        if not self.settings.get("allow_py"):
            return finish(False, {"result": "تنفيذ بايثون مغلق: فعّله من شاشة جهاز العرض (زر بايثون)"})
        name = os.path.basename(str(d.get("name") or "script.py"))[:60] or "script.py"
        code = d.get("code"); proj = d.get("project")
        if mid in self._py_busy: return                    # the sender re-sent a late request: never run twice
        self._py_busy.add(mid)
        try: show = max(0, min(600, int(d.get("show", 30))))
        except (TypeError, ValueError): show = 30
        wd = os.path.join(self.user_data_dir, "pywork")
        def work():
            paths, limit, run_wd, run_name, src = (), pyrun.MAX_CODE, wd, name, code
            if proj:                                             # large script / project uploaded over Wi-Fi
                path, err = pyfiles.resolve_entry(self.pydir, proj, d.get("entry"))
                if err: res = {"ok": False, "out": err, "secs": 0.0, "timeout": False}
                else:
                    root = pyfiles.proj_dir(self.pydir, proj)
                    try:
                        with open(path, encoding="utf-8") as f: src = f.read()
                        run_name = os.path.relpath(path, root); paths = (root, os.path.dirname(path)); run_wd = root
                        limit = pyfiles.MAX_RUN_SOURCE
                        res = None
                    except (OSError, UnicodeDecodeError) as e:
                        res = {"ok": False, "out": "تعذر قراءة الملف: %s" % e, "secs": 0.0, "timeout": False}
            else: res = None
            if res is None:
                if d.get("display", True):
                    Clock.schedule_once(lambda dt: self.show_py_live(run_name), 0)
                res = pyrun.run(src, run_name, d.get("timeout", pyrun.DEFAULT_TIMEOUT), run_wd, paths, limit,
                                on_output=lambda text: Clock.schedule_once(
                                    lambda dt, t=text: self.update_py_live(t), 0))
            name_ = run_name
            def fin(dt):
                self._py_busy.discard(mid)
                if d.get("display", True): self.show_py_output(name_, res, show)
                finish(res["ok"], {"result": res["out"] or ("تم التنفيذ بنجاح (%.1fs)" % res["secs"])})
            Clock.schedule_once(fin, 0)
        threading.Thread(target=work, daemon=True).start()

    # ---------- BLE ----------
    def ack(self, mid, ok=True, extra=None, secure=False):
        if ok and extra and str(extra.get("result", "")).startswith("تم"):
            self._display_ok = True
        try:
            env = self.sec.ack_envelope(mid, {"ok": ok, **(extra or {})}, secure)
            for p in fragment(env, self.ble.chunkSize()):
                self.ble.notifyData(p)
        except Exception as e:
            print("ack failed:", e)

    # ---------- V9: pairing screen + status ----------
    def show_pair(self, sas):
        from kivy.uix.button import Button
        self.hide_pair()
        ov = FloatLayout()
        with ov.canvas.before:
            Color(0, 0, 0, 0.93); r = Rectangle(pos=ov.pos, size=ov.size)
        ov.bind(pos=lambda i, v: setattr(r, "pos", v), size=lambda i, v: setattr(r, "size", v))
        ov.add_widget(lab("رمز الاقتران", "28sp", "#FFFFFF", size_hint=(1, .12), pos_hint={"x": 0, "y": .78}))
        ov.add_widget(lab(sas, "64sp", "#FFD54F", size_hint=(1, .22), pos_hint={"x": 0, "y": .5}))
        ov.add_widget(lab("قارن الرمز مع شاشة المرسل، وإن تطابقا اضغط قبول", "18sp", "#FFFFFF", size_hint=(1, .12), pos_hint={"x": 0, "y": .36}))
        for txt, col, hx, fn in (("قبول", (0, .6, .5, 1), .05, self.pair_accept), ("رفض", (.7, .1, .1, 1), .55, self.pair_decline)):
            b = Button(text=shape(txt), size_hint=(.4, .14), pos_hint={"x": hx, "y": .12}, background_normal="", background_color=col, **F)
            b.bind(on_release=lambda *_, fn=fn: fn()); ov.add_widget(b)
        Window.add_widget(ov); self.overlay = ov
        self._pair_ev = Clock.schedule_once(lambda dt: self.pair_decline(), SF.X.PAIR_WINDOW)

    def hide_pair(self):
        if self._pair_ev: self._pair_ev.cancel(); self._pair_ev = None
        if self.overlay is not None:
            try: Window.remove_widget(self.overlay)
            except Exception: pass
            self.overlay = None

    def pair_accept(self):
        if self.sec.accept():
            Clock.schedule_once(lambda dt: self.hide_pair(), 1.0)       # the sender will now confirm and finish

    def pair_decline(self): self.sec.decline(); self.hide_pair()

    def handle_pair(self, kind, mid, d):
        if kind == "pair_begin":
            ok, body, sas = self.sec.begin(d)
            if ok:
                self._brought_front = False
                self.bring_to_front_once()
                self.show_pair(sas)
            return self.ack(mid, ok, body)
        st, body = self.sec.confirm(d)
        if st == "ok":
            self.hide_pair(); self.rotate_token(); self.bring_to_front_once()
            return self.ack(mid, True, {"result": "تم الاقتران", "ip": self._ip(), "ips": self._ips(), "port": PORT, "token": self.token, "rid": self.rid}, secure=True)
        if st != "pending": self.hide_pair()
        self.ack(mid, False, body)

    def _ip(self):
        try: return str(self.mh.localIp())
        except Exception: return ""

    def _ips(self):
        try: return str(self.mh.localIps())
        except Exception: return self._ip()

    def battery(self):
        try:
            from jnius import autoclass
            i = self.act.registerReceiver(None, autoclass("android.content.IntentFilter")(autoclass("android.content.Intent").ACTION_BATTERY_CHANGED))
            return battery_from(i.getIntExtra("level", -1), i.getIntExtra("scale", 100), i.getIntExtra("status", -1))
        except Exception: return {"level": -1, "charging": False}

    def status_text(self):
        import shutil
        try: free = shutil.disk_usage(self.rdir).free
        except Exception: free = 0
        ble = ""
        try: ble = str(self.ble.getState())
        except Exception: pass
        return status_line({"battery": self.battery(), "free": free, "paired": self.sec.paired, "ble": ble})

    def poll(self, dt):
        for _ in range(20):
            raw = self.ble.poll()
            if raw is None: return
            try:
                msg = self.ra.feed(to_bytes(raw))
                if msg: self.handle(msg)
            except Exception:
                import crashguard, traceback; crashguard.record("handle failed:\n" + traceback.format_exc())

    # ---------- 1.0 independent layer commands ----------
    def apply_background_command(self, d, finish):
        """Background system only: text/media keep playing untouched."""
        kind = str(d.get("kind", "none"))
        if kind == "fit":
            bg = dict(self.layers_state.background)
            if bg.get("kind") == "image" and d.get("fit") in ("auto", "cover", "contain", "fill"):
                bg["fit"] = d["fit"]
                self.layers_state.set_background(bg)
                self._sync_bg_setting(); self.save_settings(); self.save()
                self.stage.render_background(force=True)
            return finish(True, {"result": "تم تحديث ملاءمة الخلفية"})
        if kind == "color":
            col = d.get("color")
            if not (isinstance(col, str) and len(col) == 7 and col[0] == "#"):
                return finish(False, {"result": "لون غير صالح"})
            self.layers_state.set_background({"kind": "color", "color": col})
        elif kind == "animated":
            if d.get("animated") not in livekit.ANIMATED_BGS:
                return finish(False, {"result": "خلفية متحركة غير معروفة"})
            self.layers_state.set_background({"kind": "animated", "animated": d["animated"],
                                              "color": d.get("color")})
        elif kind == "image":
            m = {"kind": "image", "src": "gallery" if d.get("src") == "gallery" else "upload",
                 "name": os.path.basename(str(d.get("name", ""))), "uri": str(d.get("uri", ""))}
            def done(c):
                nm = c["d"]["visual"].get("name", "")
                if self.media_path({"name": nm}):
                    self.layers_state.set_background(
                        {"kind": "image", "name": nm,
                         "fit": d.get("fit") if d.get("fit") in ("auto", "cover", "contain", "fill") else "auto"})
                    self._sync_bg_setting(); self.save_settings(); self.save()
                    self.stage.render_background(force=True)
                    finish(True, {"result": "تم تعيين صورة الخلفية"})
                else:
                    finish(False, {"result": "صورة الخلفية لم تصل إلى جهاز العرض"})
            return self.prepare({"kind": "scene", "d": {"visual": m}}, done, guard=True, channel="background",
                                on_superseded=lambda: finish(True, {"result": "وصلت خلفية أحدث، تم تجاوز هذه الخلفية"}))
        else:
            self.layers_state.set_background({"kind": "none"})
        self._sync_bg_setting(); self.save_settings(); self.save()
        self.stage.render_background(force=True)
        return finish(True, {"result": "تم تحديث خلفية المستقبل"})

    def apply_text_command(self, d, finish):
        """Text system only: replaces text immediately above the fixed
        Receiver background; media keeps playing."""
        self.install_fonts(d.get("fonts"))
        def apply(c):
            self.layers_state.set_text(c["d"])
            self.hidden = False; self.emerg = None
            self.save()
            self._show_connection_panel(False)
            self.stage.replace_text(self.layers_state)
            finish(True, {"result": "تم تحديث النص"})
        return self.prepare({"kind": "scene", "d": {k: d[k] for k in
                                ("text", "layers", "countdown_secs", "raffle") if k in d}},
                            apply, guard=True, channel="text",
                            on_superseded=lambda: finish(True, {"result": "وصل نص أحدث، تم تجاوز هذا النص"}))

    def apply_media_command(self, d, finish):
        """Media system only: replaces image/video/audio slots; background
        and text are untouched, and a failure reports an Arabic reason."""
        problem = self.media_problem({"kind": "scene", "d": d})
        if problem:
            return finish(False, {"result": problem})
        def apply(c):
            data = c["d"]
            self.layers_state.set_media(data)
            self.hidden = False; self.emerg = None
            self.save()
            self._show_connection_panel(False)
            if "visual" in data:
                self._stop_video_only()
                t = self.layers_state.text or {}
                msgs = [m for m in t.get("msgs", []) if str(m).strip()]
                self.stage.show_visual(data.get("visual"), msgs, t)
                if self.layers_state.layers:
                    # Text layer stays above the new media.
                    self.stage.replace_text(self.layers_state)
            if "audio" in data:
                if self.mh:
                    try: self.mh.stopAudio()
                    except Exception: pass
                if data.get("audio"):
                    self.play_audio_media(data["audio"], bool(data["audio"].get("loop", True)))
            finish(True, {"result": "تم تحديث الوسائط", "media_error": self._media_error()})
        return self.prepare({"kind": "scene", "d": {k: d[k] for k in ("visual", "audio") if k in d}},
                            apply, guard=True, channel="media",
                            on_superseded=lambda: finish(True, {"result": "وصلت وسائط أحدث، تم تجاوز هذه الوسائط"}))

    def _stop_video_only(self):
        if self.mh:
            try: self.mh.stopVideo(self.act)
            except Exception: pass
        if self.box_video and self.zvh is not None:
            try: self.zvh.stop(self.act, "main")
            except Exception: pass
        self.box_video = False
        if self.ovh is not None:
            try: self.ovh.clear(self.act)
            except Exception: pass

    def handle(self, m):
        kind, pl = self.sec.route(m)                     # V9: encryption / pairing gate (open mode = unchanged)
        if kind == "drop": return
        if kind == "plain": return self.ack(m["id"], pl.get("ok", False), {k: v for k, v in pl.items() if k not in ("id", "ok")})
        if kind in ("pair_begin", "pair_confirm"): return self.handle_pair(kind, *pl)
        m, secure = pl
        mid, t, d = m["id"], m["t"], m.get("d", {})
        if not isinstance(d, dict):
            self.ack(mid, False, {"result": "بنية الأمر غير صالحة"}, secure=secure); return
        if mid in self.seen: self.ack(mid, secure=secure); return
        def finish(ok=True, extra=None):
            if ok and t != "hello": self.seen.add(mid)
            self.ack(mid, ok, extra, secure=secure)
        if t == "hello":
            if secure:
                self.bring_to_front_once()
            return finish(True, {"ip": self._ip(), "ips": self._ips(), "port": PORT, "token": self.token, "rid": self.rid, "paired": self.sec.paired,
                                 "screen": [int(Window.width), int(Window.height)]})
        if t == "status":
            import shutil
            try: free = shutil.disk_usage(self.rdir).free
            except Exception: free = 0
            return finish(True, {"result": self.status_text(), "battery": self.battery(), "free": free,
                                 "ip": self._ip(), "ips": self._ips(), "port": PORT, "token": self.token,
                                 "media": self._media_status(), "media_error": self._media_error()})
        if t == "unpair":
            if not secure: return finish(False, {"result": "يتطلب اتصالاً مشفراً"})
            finish(True, {"result": "تم إلغاء الاقتران"}); self.sec.unpair(); self.rotate_token(); return
        if t == "idea":
            if getattr(self, "idea_view", None) is None:
                self.idea_view = IdeaView(size_hint=(1, 1))
                Window.add_widget(self.idea_view)
            self.idea_view.command(d)
            return finish(True, {"result": "تم"})
        if t == "character":
            if getattr(self, "character_view", None) is None:
                self.character_view = CharacterView(size_hint=(1, 1))
                Window.add_widget(self.character_view)
            self.character_view.command(d)
            return finish(True, {"result": "تم"})
        if t == "py_input":
            ok = pyrun.provide_input(str(d.get("text", "")))
            return finish(ok, {"result": "تم إرسال الإدخال" if ok else "البرنامج لا ينتظر إدخالاً الآن"})
        if t == "py_stop":
            stopped = pyrun.stop_current()
            return finish(True, {"result": "تم إيقاف برنامج بايثون" if stopped else "لا يوجد برنامج بايثون يعمل"})
        if t == "run_py":
            return self.run_python(mid, d, finish)
        if t == "command":
            ok, result = self.run_text_command(str(d.get("text", "")))
            return finish(ok, {"result": result})
        if t in ("set_background", "set_bg"):
            return self.apply_background_command(d, finish)
        if t in ("set_text", "layers"):
            return self.apply_text_command(d, finish)
        if t == "set_media":
            return self.apply_media_command(d, finish)
        if t == "clear_text":
            self.layers_state.clear_text(); self.save()
            self.stage.clear_text_widgets()
            if self.ovh is not None:
                try: self.ovh.clear(self.act)
                except Exception: pass
            return finish(True, {"result": "تمت إزالة النص"})
        if t == "clear_media":
            self.layers_state.clear_media(); self.save()
            self.stop_media(); self.stage.clear_media_widgets()
            if self.layers_state.layers:
                self.stage.replace_text(self.layers_state)
            return finish(True, {"result": "تمت إزالة الوسائط"})
        if t in ("apply_scene", "apply_design", "apply_playlist"):
            kind = {"apply_scene": "scene", "apply_design": "design", "apply_playlist": "playlist"}[t]
            problem = self.media_problem({"kind": kind, "d": d})
            if problem: return finish(False, {"result": problem})
            keep_awake()                           # safe-live: immersive, screen stays on
            if kind == "scene" and not d.pop("_full", False):
                # Partial scene (live cards, quick media, memos): decompose
                # into layer systems; background moves only if explicit.
                def apply_partial(c):
                    self.layers_state.apply_scene(c["d"], full=False)
                    self._sync_bg_setting(); self.save_settings()
                    self.base = None; self.hidden = False; self.emerg = None
                    self.save(); self.refresh(); finish()
                return self.prepare({"kind": kind, "d": d}, apply_partial, guard=True, channel="scene",
                                    on_superseded=lambda: finish(True, {"result": "وصل مشهد أحدث، تم تجاوز هذا المشهد"}))
            return self.prepare({"kind": kind, "d": d}, lambda c: (self.set_base(c), finish()), guard=True, channel="scene",
                                on_superseded=lambda: finish(True, {"result": "وصل مشهد أحدث، تم تجاوز هذا المشهد"}))
        if t == "zone_set":
            z = Z.valid_zone_command(d)
            if not z: return finish(False, {"result": "أمر المنطقة غير صالح"})
            def zone_ready(c):
                ok, extra = self.set_zone(c["d"]["zones"][0]); finish(ok, extra)
            return self.prepare({"kind": "scene", "d": {"zones": [z]}}, zone_ready, guard=True, channel="zone",
                                on_superseded=lambda: finish(True, {"result": "وصل مشهد أحدث، تم تجاوز تحديث المنطقة"}))
        if t == "zone_ctl":
            c = Z.valid_zone_control(d)
            if not c: return finish(False, {"result": "أمر التحكم غير صالح"})
            ok, extra = self.control_zone(*c); return finish(ok, extra)
        if t == "store_project":
            def stored(c):
                self.projects[str(d.get("id"))] = {"name": d.get("name", ""), "scenes": c["d"].get("scenes", []),
                                                   "secs": d.get("secs", 10)}
                self.save_projects(); finish()
            return self.prepare({"kind": "playlist", "d": d}, stored)
        if t == "play_project":
            p = self.projects.get(str(d.get("id")))
            if not p: return finish(False)
            self.set_base({"kind": "playlist", "d": {"scenes": p["scenes"], "secs": p["secs"], "loop": True}})
            return finish()
        if t == "media":
            act = str(d.get("action", ""))
            if act not in ("toggle", "pause", "resume", "seek", "volume", "status") or not self.mh:
                return finish(False, {"result": "أمر تشغيل غير معروف"})
            if self.box_video and self.zvh is not None and act in ("pause", "resume", "seek", "volume"):
                try:
                    if act == "seek": self.zvh.control(self.act, "main", "restart", 0)
                    elif act == "volume":
                        v = clamp_volume(d.get("value"))
                        if v is None: return finish(False, {"result": "قيمة الصوت غير صالحة"})
                        self.zvh.control(self.act, "main", "volume", v)
                    else: self.zvh.control(self.act, "main", act, 0)
                except Exception as e: return finish(False, {"result": str(e)})
                return finish(True, {"media": "{}"})
            try:
                if act == "status": st = str(self.mh.status(self.act))
                elif act == "volume":
                    v = clamp_volume(d.get("value"))
                    if v is None: return finish(False, {"result": "قيمة الصوت غير صالحة"})
                    st = str(self.mh.control(self.act, act, v))
                else: st = str(self.mh.control(self.act, act, int(d.get("value", 0) or 0)))
            except Exception as e: return finish(False, {"result": str(e)})
            return finish(True, {"media": st})
        if t == "paper_ctl":
            pv = getattr(self.stage, "pv", None)
            ok = bool(pv and pv.control(str(d.get("cmd", "")), d.get("val")))
            return finish(ok, {"result": "تم" if ok else "لا توجد ورقة كتابة معروضة"})
        if t == "layer":
            cmd = S.valid_layer_command(d)
            lv = getattr(self.stage, "lv", None)
            ok = bool(cmd and lv and lv.control(*cmd))
            return finish(ok, {"result": "تم" if ok else "الطبقة غير موجودة أو الإجراء غير معروف"})
        if t == "brightness":
            try: lv = float(d.get("level", -1))
            except (TypeError, ValueError): return finish(False, {"result": "قيمة غير صالحة"})
            lv = -1.0 if lv < 0 else max(0.02, min(1.0, lv))
            self.settings["brightness"] = lv; self.save_settings(); set_brightness(lv)
            return finish(True, {"result": "السطوع: " + ("تلقائي" if lv < 0 else "%d%%" % round(lv * 100))})
        if t == "transition":
            raw_mode = str(d.get("mode", "none"))
            mode = TPL.normalize_transition(raw_mode)
            if raw_mode != mode: return finish(False, {"result": "انتقال غير معروف"})
            self.settings["transition"] = mode
            try:
                self.settings["transition_ms"] = max(150, min(2000, int(d.get("ms", 700) or 700)))
            except (TypeError, ValueError):
                self.settings["transition_ms"] = 700
            self.save_settings()
            return finish(True, {"result": "الانتقال: " + mode})
        if t == "clear":
            # Clear text/media/content only: the Receiver background stays.
            self.base = None; self.layers_state.clear_content()
            self.hidden = False; self.emerg = None; self.save(); self.refresh()
        elif t == "hide": self.hidden = True; self.refresh()
        elif t == "restore": self.hidden = False; self.emerg = None; self.refresh()
        elif t == "reload": self.refresh()
        elif t in ("next", "prev"):
            self.idx += 1 if t == "next" else -1; self.refresh(); self.schedule_next()
        elif t == "emergency":
            self.emerg = {"kind": "scene", "d": {"bg": d.get("bg", "#B71C1C"), "text": {
                "msgs": [d.get("text", "")], "color": d.get("color", "#FFFFFF"), "size": d.get("size", 64),
                "mode": "blink", "speed": 5}}}
            self.refresh()
            if self._em: self._em.cancel(); self._em = None
            try: secs = int(d.get("seconds", 0) or 0)
            except (TypeError, ValueError): secs = 0
            if secs > 0: self._em = Clock.schedule_once(lambda dt: self.end_emergency(), secs)
        elif t == "emergency_off": self.end_emergency()
        elif t != "ping": return finish(False)
        finish()

    def end_emergency(self): self.emerg = None; self.refresh()

ReceiverApp().run()
