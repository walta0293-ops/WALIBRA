"""Typewriter key sounds for the letter-by-letter text effect (Android SoundPool via pyjnius; silent no-op elsewhere).
Never raises: a sound problem must not break text display."""
import os, random

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = {"k1": "key1.wav", "k2": "key2.wav", "k3": "key3.wav", "space": "space.wav", "ret": "return.wav"}
enabled = False          # only the Receiver turns it on (the Sender preview stays silent)
_pool = None
_ids = {}
_failed = False

def _init():
    global _pool, _failed
    if _pool is not None or _failed: return _pool
    try:
        from jnius import autoclass
        AA = autoclass("android.media.AudioAttributes$Builder")
        attrs = AA().setUsage(1).setContentType(4).build()                 # USAGE_MEDIA, CONTENT_TYPE_SONIFICATION
        SP = autoclass("android.media.SoundPool$Builder")
        _pool = SP().setMaxStreams(6).setAudioAttributes(attrs).build()
        for k, f in FILES.items():
            p = os.path.join(HERE, "sounds", f)
            if os.path.isfile(p): _ids[k] = _pool.load(p, 1)
    except Exception as e:
        _failed = True; _pool = None; print("typesound:", e)
    return _pool

def _play(key, rate=1.0, vol=0.9):
    if not enabled: return
    try:
        p = _init()
        if p is not None and key in _ids: p.play(_ids[key], vol, vol, 1, 0, rate)
    except Exception as e:
        print("typesound play:", e)

def key_for(ch, next_ch=None):
    """Sound for the character that has just been typed: space bar, normal key (3 variants, slightly random pitch),
    and the carriage-return bell when the line ends."""
    if next_ch == "\n" or next_ch is None and ch not in (" ",):
        _play("k" + str(random.randint(1, 3)), random.uniform(0.95, 1.08)); _play("ret", 1.0, 0.55); return
    if ch.isspace(): _play("space", random.uniform(0.95, 1.05)); return
    _play("k" + str(random.randint(1, 3)), random.uniform(0.92, 1.1))

def preload():
    _init()


def line_end(txt, k):
    """True when the k-th non-newline character of txt is the last one of its line."""
    seen = -1
    for j, c in enumerate(txt):
        if c == "\n": continue
        seen += 1
        if seen == k: return j + 1 >= len(txt) or txt[j + 1] == "\n"
    return False


def key(ch):
    """One key press sound for the character ch."""
    if str(ch).isspace(): _play("space", random.uniform(0.95, 1.05))
    else: _play("k" + str(random.randint(1, 3)), random.uniform(0.92, 1.1))

def bell():
    """Carriage return + bell (end of a row)."""
    _play("ret", 1.0, 0.6)
