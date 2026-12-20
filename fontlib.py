"""Fonts bundled inside the app (all verified to contain joined Arabic forms + Latin). Shared by Sender and Receiver
so a font name chosen on the Sender always exists on the Receiver."""
import os
HERE = os.path.dirname(os.path.abspath(__file__))
CATALOG = (("DejaVu Bold", "DejaVuSans-Bold.ttf"),
           ("DejaVu Condensed", "DejaVuSansCondensed.ttf"),
           ("DejaVu Condensed Bold", "DejaVuSansCondensed-Bold.ttf"),
           ("DejaVu Mono", "DejaVuSansMono.ttf"),
           ("DejaVu Mono Bold", "DejaVuSansMono-Bold.ttf"),
           # English (Latin) only: Arabic letters in these fonts show as boxes, so use them for English text layers
           ("EN Serif", "DejaVuSerif.ttf"),
           ("EN Serif Bold", "DejaVuSerif-Bold.ttf"),
           ("EN Serif Italic", "DejaVuSerif-Italic.ttf"),
           ("EN Sans Italic", "DejaVuSans-Oblique.ttf"),
           ("EN Arial", "LiberationSans-Regular.ttf"),
           ("EN Arial Bold", "LiberationSans-Bold.ttf"),
           ("EN Arial Narrow", "LiberationSansNarrow-Regular.ttf"),
           ("EN Times", "LiberationSerif-Regular.ttf"),
           ("EN Times Bold", "LiberationSerif-Bold.ttf"),
           ("EN Courier", "LiberationMono-Regular.ttf"),
           ("Amiri", "Amiri-Regular.ttf"),
           ("Noto Naskh", "NotoNaskhArabic-Regular.ttf"))

DEFAULT_FILE = "DejaVuSans.ttf"          # the built-in default font, not listed as a choice

def bundled():
    """Catalog fonts + ANY other .ttf/.otf you drop into the fonts/ folder (named after the file, without extension).
    Sender and Receiver both read the same folder, so the name always matches on the two phones."""
    out = {}
    fdir = os.path.join(HERE, "fonts")
    used = set()
    for name, f in CATALOG:
        p = os.path.join(fdir, f)
        if os.path.isfile(p): out[name] = p; used.add(f)
    try: names = sorted(os.listdir(fdir))
    except OSError: names = []
    for f in names:
        stem, ext = os.path.splitext(f)
        if ext.lower() not in (".ttf", ".otf") or f in used or f == DEFAULT_FILE: continue
        out.setdefault(stem, os.path.join(fdir, f))
    return out
