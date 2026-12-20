"""TikTok-live helpers (pure Python, no Kivy): quick replies, quiz, raffle,
scene-from-one-text, animated-background scenes, and media-format checks.

Only the six additions the user selected live here; nothing else.
Scenes use the existing scene format (bg + layers) plus two optional keys the
Receiver understands: "animated_bg" (sea|rain|road), "countdown_secs", "raffle".
"""
import os, random, re

# ---------------------------------------------------------------- media formats
# Extensions Android's MediaPlayer / Kivy Image reliably handle on common phones.
SUPPORTED = {
    "image": {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"},
    "video": {".mp4", ".m4v", ".3gp", ".webm"},
    "audio": {".mp3", ".m4a", ".aac", ".ogg", ".oga", ".wav", ".flac", ".opus", ".amr"},
}
KIND_AR = {"image": "الصورة", "video": "الفيديو", "audio": "الصوت"}
PREFERRED_AR = {"image": "JPG أو PNG", "video": "MP4", "audio": "MP3 أو M4A"}

def ext_of(name):
    return os.path.splitext(str(name or ""))[1].lower()

def kind_for_name(name):
    e = ext_of(name)
    for kind, exts in SUPPORTED.items():
        if e in exts:
            return kind
    return None

def media_error(name, kind):
    """Arabic, actionable error if `name` cannot be shown as `kind`, else None.
    A missing extension is also an error: Android players guess by extension,
    which is exactly why some picked files silently never appeared."""
    if kind not in SUPPORTED:
        return "نوع وسائط غير معروف"
    e = ext_of(name)
    if not e:
        return ("الملف بلا امتداد فلا يعرف جهاز العرض نوعه. اختر ملف %s بصيغة %s"
                % (KIND_AR[kind], PREFERRED_AR[kind]))
    if e not in SUPPORTED[kind]:
        return ("صيغة %s (%s) غير مدعومة على جهاز العرض. حوّل الملف إلى %s ثم أعد الإرسال"
                % (KIND_AR[kind], e.lstrip(".").upper(), PREFERRED_AR[kind]))
    return None

# ---------------------------------------------------------------- scene building
BRAND = "إرث الحروف"
ANIMATED_BGS = ("sea", "rain", "road")
BG_AR = {"sea": "بحر", "rain": "مطر ليلي", "road": "طريق وقمر"}

def _layer(**kw):
    base = {"kind": "text", "align": "center", "color": "#FFFFFF", "anim_in": "fade"}
    base.update(kw)
    return base

def _brand_ticker():
    return {"id": "brand", "kind": "ticker", "x": 0, "y": 0.015, "w": 1, "h": 0.055,
            "items": [BRAND, "خواطر تلامس الروح"], "size": 0.038, "color": "#E8C18D",
            "bg": "#000000", "bg_opacity": 0.45, "mode": "continuous", "dir": "rtl", "speed": 3}

def card_scene(title, body="", bg="#101418", accent="#E8C18D", animated_bg=None):
    layers = [_layer(id="main", text=title, x=0.06, y=0.52, w=0.88, h=0.3, size=0.085,
                     color=accent, anim_in="zoom_in")]
    if body:
        layers.append(_layer(id="sub", text=body, x=0.08, y=0.3, w=0.84, h=0.2, size=0.05))
    layers.append(_brand_ticker())
    sc = {"bg": bg, "layers": layers}
    if animated_bg in ANIMATED_BGS:
        sc["animated_bg"] = animated_bg
    return sc

# (2) quick ready replies ------------------------------------------------------
READY_REPLIES = [
    ("ترحيب", "أهلاً وسهلاً بكم", "نوّرتم البث، أهلاً بكل من انضم إلينا"),
    ("شكر هدية", "شكراً على الهدية", "جزاك الله خيراً، دعمك يسعدنا"),
    ("تابع الحساب", "تابع الحساب", "ليصلك كل جديد من إرث الحروف"),
    ("استراحة", "استراحة قصيرة", "نعود إليكم بعد قليل بإذن الله"),
    ("سؤال للجمهور", "سؤال لكم", "اكتبوا إجاباتكم في التعليقات"),
    ("دعاء", "تقبل الله منا ومنكم", "وجعل أيامكم نوراً وطمأنينة"),
    ("وداع", "إلى اللقاء", "شكراً لحضوركم، نراكم في البث القادم"),
    ("انتظار", "نبدأ بعد قليل", "جهّزوا قلوبكم لخاطرة الليلة"),
]

def reply_scene(index):
    _label, title, body = READY_REPLIES[int(index) % len(READY_REPLIES)]
    return card_scene(title, body)

# (7) scene from a single text + (8) animated backgrounds ----------------------
_THEMES = [
    (("بحر", "موج", "شاطئ", "سفينة"), "sea", "#16222B"),
    (("مطر", "غيم", "شتاء", "برد"), "rain", "#101826"),
    (("طريق", "رحيل", "سفر", "قمر", "ليل", "وحدة", "وحيد", "حزن", "ذكريات"), "road", "#0D1017"),
    (("أمل", "فجر", "نور", "صباح", "فرح"), "sea", "#1B2430"),
]

def guess_animated_bg(text):
    t = str(text or "")
    for words, bg, _color in _THEMES:
        if any(w in t for w in words):
            return bg
    return "road"

def scene_from_text(text, animated_bg=None):
    """One text in -> a complete Erth Alhuroof live scene out."""
    clean = "\n".join(l.strip() for l in str(text or "").splitlines() if l.strip())
    if not clean:
        clean = "اكتب خاطرتك هنا"
    bg = animated_bg if animated_bg in ANIMATED_BGS else guess_animated_bg(clean)
    color = next((c for _w, b, c in _THEMES if b == bg), "#0D1017")
    n = len(clean)
    size = 0.095 if n <= 60 else 0.075 if n <= 140 else 0.058 if n <= 300 else 0.045
    layers = [
        _layer(id="main", text=clean, x=0.07, y=0.3, w=0.86, h=0.46, size=size,
               color="#F5EBD7", bg="#000000", bg_opacity=0.35, anim_in="typewriter", dur=3.0),
        _layer(id="sig", text=BRAND, x=0.25, y=0.16, w=0.5, h=0.09, size=0.05,
               color="#E8C18D", anim_in="fade", delay=2.5),
        _brand_ticker(),
    ]
    return {"bg": color, "animated_bg": bg, "layers": layers}

# (3) quiz ---------------------------------------------------------------------
def parse_lines(text, limit=20):
    return [l.strip() for l in str(text or "").splitlines() if l.strip()][:limit]

def quiz_scene(question, choices, seconds=30):
    choices = parse_lines("\n".join(choices) if isinstance(choices, (list, tuple)) else choices, 6)
    body = "\n".join("%d) %s" % (i + 1, c) for i, c in enumerate(choices))
    sc = card_scene(str(question or "سؤال").strip(), body, bg="#141021", accent="#FFD54F")
    try:
        secs = max(5, min(600, int(seconds)))
    except (TypeError, ValueError):
        secs = 30
    sc["countdown_secs"] = secs
    return sc

def quiz_answer_scene(question, answer):
    return card_scene("الإجابة الصحيحة", "%s\n%s" % (str(question or "").strip(), str(answer or "").strip()),
                      bg="#0E2417", accent="#7CFFB2")

def parse_scores(text):
    """'name = 3' or 'name 3' per line -> [(name, points)] best first."""
    out = []
    for line in parse_lines(text, 30):
        m = re.match(r"^(.*?)[\s=:：-]+(\d+)\s*$", line)
        if m and m.group(1).strip():
            out.append((m.group(1).strip()[:40], int(m.group(2))))
        elif line:
            out.append((line[:40], 0))
    out.sort(key=lambda x: -x[1])
    return out

def scores_scene(text):
    rows = parse_scores(text)
    body = "\n".join("%d. %s — %d" % (i + 1, n, p) for i, (n, p) in enumerate(rows[:8])) or "لا نقاط بعد"
    return card_scene("لوحة النقاط", body, bg="#1A1408", accent="#FFD54F")

# (4) raffle -------------------------------------------------------------------
def parse_names(text):
    names = []
    for chunk in re.split(r"[\n,،;]+", str(text or "")):
        n = chunk.strip()[:40]
        if n and n not in names:
            names.append(n)
    return names[:200]

def pick_winner(names, rng=None):
    names = [n for n in (names or []) if str(n).strip()]
    if not names:
        return None
    return (rng or random).choice(names)

def raffle_scene(names, winner):
    """Receiver cycles the names, then lands on `winner` (chosen on the Sender)."""
    sc = card_scene("القرعة", "", bg="#160F1E", accent="#E8C18D")
    sc["raffle"] = {"names": list(names)[:50], "winner": winner}
    return sc
