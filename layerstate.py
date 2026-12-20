"""WALIBRA 1.0 layer state: the Receiver owns independent systems.

Architecture (وليد's redesign, 2026-12-20): the background is part of the
RECEIVER system. It is chosen, persisted and rendered by the Receiver and
stays fixed across every Sender command. Text and media are separate layers
above it, each replaced by its own command:

    background  <- set_background only (color / image / animated / none)
    media       <- set_media only (visual / audio, null clears that slot)
    text        <- set_text only (text / layers / countdown / raffle)

A text command therefore can never touch the background, and replacing the
text never needs a background change -- the exact failure of the old
monolithic scene model, where texts only appeared after the background
changed and could not be replaced.

This module is pure Python (no Kivy) so the layer rules are unit-tested
directly. The Receiver composes a render scene from the state; the Sender
mirrors the same command split.
"""
import copy

ANIMATED_BGS = ("sea", "rain", "road")
FITS = ("auto", "cover", "contain", "fill")
_TEXT_KEYS = ("text", "layers", "countdown_secs", "raffle")
_EXTRA_KEYS = ("zones", "paper")


def _is_color(v):
    return isinstance(v, str) and len(v) == 7 and v[0] == "#"


def normalize_background(d):
    """Validate a background spec; returns a clean dict (kind none = no bg)."""
    if not isinstance(d, dict):
        return {"kind": "none"}
    kind = str(d.get("kind", "none"))
    if kind == "color" and _is_color(d.get("color")):
        return {"kind": "color", "color": d["color"].upper()}
    if kind == "image" and str(d.get("name", "")).strip():
        return {"kind": "image", "name": str(d["name"]).replace("\\", "/").rsplit("/", 1)[-1],
                "fit": d.get("fit") if d.get("fit") in FITS else "auto"}
    if kind == "animated" and d.get("animated") in ANIMATED_BGS:
        out = {"kind": "animated", "animated": d["animated"]}
        if _is_color(d.get("color")):
            out["color"] = d["color"].upper()
        return out
    return {"kind": "none"}


def background_from_scene(sc):
    """Background implied by a legacy/full scene dict, or None if it has none."""
    if not isinstance(sc, dict):
        return None
    if sc.get("animated_bg") in ANIMATED_BGS:
        return normalize_background({"kind": "animated", "animated": sc["animated_bg"],
                                     "color": sc.get("bg")})
    if _is_color(sc.get("bg")):
        return normalize_background({"kind": "color", "color": sc["bg"]})
    return None


class LayerState:
    """Receiver-owned layer state. Every mutator touches ONE system only."""

    def __init__(self, background=None):
        self.background = normalize_background(background)
        self.text = None          # {"msgs": [...], style...} or None
        self.layers = []          # text/ticker/box layers above media
        self.countdown_secs = None
        self.raffle = None
        self.visual = None        # image/video slot
        self.audio = None         # audio slot
        self.extras = {}          # zones / paper (full-content modes)

    # ---- background system (Receiver-owned) ----
    def set_background(self, d):
        self.background = normalize_background(d)
        return self.background

    # ---- text system (independent layer above background+media) ----
    def set_text(self, d):
        """Replace only the text keys present in d; background/media untouched."""
        if not isinstance(d, dict):
            return
        if "text" in d:
            self.text = copy.deepcopy(d["text"]) if isinstance(d["text"], dict) else None
        if "layers" in d:
            self.layers = copy.deepcopy(d["layers"]) if isinstance(d["layers"], list) else []
        if "countdown_secs" in d:
            self.countdown_secs = d["countdown_secs"]
        if "raffle" in d:
            self.raffle = copy.deepcopy(d["raffle"]) if isinstance(d["raffle"], dict) else None

    def clear_text(self):
        self.text = None
        self.layers = []
        self.countdown_secs = None
        self.raffle = None

    # ---- media system (independent layer) ----
    def set_media(self, d):
        """Replace only the media slots present in d (null clears that slot)."""
        if not isinstance(d, dict):
            return
        if "visual" in d:
            self.visual = copy.deepcopy(d["visual"]) if isinstance(d["visual"], dict) else None
        if "audio" in d:
            self.audio = copy.deepcopy(d["audio"]) if isinstance(d["audio"], dict) else None

    def clear_media(self):
        self.visual = None
        self.audio = None

    def clear_content(self):
        """Clear text+media+extras; the Receiver background always survives."""
        self.clear_text()
        self.clear_media()
        self.extras = {}

    # ---- legacy/full scene decomposition ----
    def apply_scene(self, sc, full=False):
        """Decompose a scene dict into the independent systems.

        full=True (studio/template/playlist scene): every system is replaced,
        and the scene background becomes the Receiver background via the
        background system. full=False (partial update): only keys present
        change, and bg/animated_bg are ignored unless bg_explicit is set --
        a text or media update can never move the background.
        """
        if not isinstance(sc, dict):
            return
        if full or sc.get("bg_explicit"):
            bg = background_from_scene(sc)
            if bg is not None:
                self.set_background(bg)
            elif full and "animated_bg" in sc and not sc.get("animated_bg"):
                # Full scene without animation over an animated receiver bg:
                # keep the receiver background (it is receiver-owned).
                pass
        if full:
            self.set_text({k: sc.get(k) for k in _TEXT_KEYS})
            self.set_media({"visual": sc.get("visual"), "audio": sc.get("audio")})
            self.extras = {k: copy.deepcopy(sc[k]) for k in _EXTRA_KEYS if sc.get(k)}
        else:
            self.set_text({k: sc[k] for k in _TEXT_KEYS if k in sc})
            self.set_media({k: sc[k] for k in ("visual", "audio") if k in sc})
            for k in _EXTRA_KEYS:
                if k in sc:
                    if sc[k]:
                        self.extras[k] = copy.deepcopy(sc[k])
                    else:
                        self.extras.pop(k, None)

    # ---- composition for rendering ----
    def compose(self):
        """Render scene built from the layers; background comes from the
        Receiver background system, never from a text/media command."""
        bg = self.background
        sc = {"bg": bg.get("color", "#FFFFFF") if bg["kind"] in ("color", "animated") else "#FFFFFF"}
        if bg["kind"] == "animated":
            sc["animated_bg"] = bg["animated"]
        if self.text:
            sc["text"] = copy.deepcopy(self.text)
        if self.layers:
            sc["layers"] = copy.deepcopy(self.layers)
        if self.visual:
            sc["visual"] = copy.deepcopy(self.visual)
        if self.audio:
            sc["audio"] = copy.deepcopy(self.audio)
        if self.countdown_secs:
            sc["countdown_secs"] = self.countdown_secs
        if self.raffle:
            sc["raffle"] = copy.deepcopy(self.raffle)
        for k, v in self.extras.items():
            sc[k] = copy.deepcopy(v)
        return sc

    def has_content(self):
        return bool(self.text or self.layers or self.visual or self.audio
                    or self.extras or self.countdown_secs or self.raffle)

    # ---- persistence / migration ----
    def to_dict(self):
        return {"background": self.background, "text": self.text, "layers": self.layers,
                "countdown_secs": self.countdown_secs, "raffle": self.raffle,
                "visual": self.visual, "audio": self.audio, "extras": self.extras}

    @classmethod
    def from_dict(cls, d):
        st = cls((d or {}).get("background"))
        if isinstance(d, dict):
            st.set_text({k: d[k] for k in _TEXT_KEYS if k in d})
            st.set_media({k: d[k] for k in ("visual", "audio") if k in d})
            if isinstance(d.get("extras"), dict):
                st.extras = copy.deepcopy(d["extras"])
        return st

    @classmethod
    def migrate(cls, base, fixed_bg):
        """Build state from a pre-1.0 store: fixed_bg setting + saved scene."""
        st = cls(fixed_bg)
        if isinstance(base, dict) and base.get("kind") == "scene":
            # Saved scene content becomes text/media layers; its bg only
            # fills in when the Receiver has no background of its own.
            sc = base.get("d") or {}
            if st.background["kind"] == "none":
                bg = background_from_scene(sc)
                if bg is not None:
                    st.set_background(bg)
            st.apply_scene(sc, full=True)
            if isinstance(fixed_bg, dict) and fixed_bg.get("kind") in ("color", "image"):
                st.set_background(fixed_bg)   # receiver's own bg wins over scene bg
        return st
