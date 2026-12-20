"""Arabic line wrapping that keeps the reading order.
Shaping + bidi reverses a whole line visually; if Kivy then wraps that already-reversed line, the FIRST row shows the
END of the sentence (the text seems to run from bottom to top). So: wrap the logical text first, shape each row after."""
from protocol import shape

_CL = [None]

def _measure(s, font_name, font_size):
    try:
        from kivy.core.text import Label as CoreLabel
        c = _CL[0]
        if c is None: c = _CL[0] = CoreLabel()
        c.options["font_name"] = font_name or "Roboto"; c.options["font_size"] = float(font_size)
        return c.get_extents(s)[0]
    except Exception:
        return len(s) * font_size * 0.55

_wrap_cache = {}

def wrap_shape(text, width, font_name, font_size):
    # Cached: layer refresh runs on every resize and used to re-measure and
    # re-shape every word on the UI thread each time.
    key = (str(text), int(width), str(font_name), round(float(font_size), 1))
    hit = _wrap_cache.get(key)
    if hit is not None:
        return hit
    out = []
    for para in str(text).split("\n"):
        cur = ""
        for w in para.split(" "):
            t = (cur + " " + w) if cur else w
            if cur and _measure(shape(t), font_name, font_size) > width:
                out.append(cur); cur = w
            else:
                cur = t
        out.append(cur)
    result = "\n".join(shape(r) for r in out)
    if len(_wrap_cache) > 500:
        _wrap_cache.clear()
    _wrap_cache[key] = result
    return result
