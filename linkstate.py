"""Sender link/Wi-Fi state logic (pure Python, no Kivy).

Why this exists (0.9.3): BLE "hello" can succeed while media still cannot
move, for three different reasons that used to look identical in the UI
(«متصل ✔» + «واي فاي: غير معروف بعد» forever):

1. Pairing is missing on one side (app reinstalled / data cleared / roles
   swapped). The plain hello ack deliberately carries no IP/token, and the
   secure hello that carries them is only sent when the Sender holds a
   session -- so rinfo never arrives and nothing told the user to pair.
2. Pairing is fine but the Receiver has no Wi-Fi IPv4 address (hotspot off,
   Wi-Fi off, only mobile data). The secure hello ack then carries ip=""
   which the Sender used to discard silently, token and all.
3. The Receiver advertised addresses, but none is reachable from the
   Sender (different subnet, stale hotspot address, wrong interface).

This module keeps those states apart, builds the full candidate list
(advertised addresses first, then gateway fallbacks), and produces the
Arabic explanation the user actually needs.
"""

# Well-known hotspot / Wi-Fi Direct gateway addresses, tried (unauthenticated
# probe only) when the Receiver advertised nothing usable.
COMMON_GATEWAYS = ("192.168.43.1", "192.168.49.1", "172.20.10.1", "192.168.137.1")


def _clean_ips(values):
    out = []
    for v in values or []:
        ip = str(v or "").strip()
        if ip and ip not in out and _looks_ipv4(ip):
            out.append(ip)
    return out


def _looks_ipv4(ip):
    parts = ip.split(".")
    if len(parts) != 4:
        return False
    try:
        return all(0 <= int(p) <= 255 for p in parts)
    except ValueError:
        return False


def parse_rinfo(d, old=None):
    """Build rinfo from a TRUSTED ack body, or None if it carries no media
    info at all. An ack with a token but an empty ip is kept: it proves
    pairing works and the Receiver simply has no Wi-Fi address yet, which
    is a different problem (and message) from 'not paired'."""
    if not isinstance(d, dict):
        return None
    if "token" not in d and "ip" not in d and "ips" not in d:
        return None
    ips = _clean_ips(str(d.get("ips") or "").split(","))
    ip = str(d.get("ip") or "").strip()
    if ip and ip not in ips:
        ips.insert(0, ip)
    if not ip and ips:
        ip = ips[0]
    token = str(d.get("token") or (old or {}).get("token", ""))
    try:
        port = int(d.get("port") or (old or {}).get("port", 8765))
    except (TypeError, ValueError):
        port = 8765
    return {"ip": ip, "ips": ips, "port": port, "token": token,
            "wifi": bool(ips)}


def gateway_of(ip):
    """x.y.z.1 for a private IPv4 address, else ''."""
    ip = str(ip or "").strip()
    if not _looks_ipv4(ip):
        return ""
    a, b, c, _d = ip.split(".")
    if a == "10" or (a == "172" and 16 <= int(b) <= 31) or (a == "192" and b == "168"):
        return "%s.%s.%s.1" % (a, b, c)
    return ""


def candidate_ips(advertised, own_ips=()):
    """Every address worth probing, best first: what the Receiver
    advertised, then the gateway of each of the Sender's own Wi-Fi
    subnets (the Receiver is the hotspot host in the common setup), then
    the well-known hotspot gateways. The Sender's own addresses are
    removed -- probing itself can never reach the Receiver."""
    own = _clean_ips(own_ips)
    out = _clean_ips(advertised)
    for ip in own:
        gw = gateway_of(ip)
        if gw and gw not in out and gw not in own:
            out.append(gw)
    for gw in COMMON_GATEWAYS:
        if gw not in out and gw not in own:
            out.append(gw)
    return [ip for ip in out if ip not in own]


def media_block_reason(link_state, rinfo, ready=True):
    """Arabic reason media cannot be sent right now, or '' if it can.
    link_state: 'unknown' | 'open' (receiver unpaired) | 'foreign'
    (receiver paired to another sender) | 'paired'."""
    if not ready:
        return "غير متصل بجهاز العرض عبر البلوتوث بعد — اضغط «بحث واتصال» وانتظر الاتصال"
    if link_state == "open":
        return ("البلوتوث متصل لكن الاقتران الآمن غير مكتمل، ولذلك لا تصل الصور والفيديو. "
                "من «إدارة الأجهزة» اضغط «اقتران آمن (تشفير)» ووافق على الرمز في الهاتفين، "
                "وسيُرسل المحتوى تلقائياً بعد الاقتران")
    if link_state == "foreign":
        return ("جهاز العرض مقترن بمرسل آخر (ربما بعد إعادة تثبيت التطبيق أو تبديل الأدوار)، "
                "ولذلك لا تصل الصور والفيديو. ألغِ الاقتران من هاتف المستقبل أو امسح بيانات "
                "التطبيق فيه، ثم اقترن من جديد من «إدارة الأجهزة»")
    if rinfo is None:
        return ("البلوتوث متصل وجارٍ جلب عنوان الواي فاي من جهاز العرض… "
                "إن طال الانتظار فتأكد أن الاقتران مكتمل في الهاتفين")
    if not rinfo.get("wifi"):
        return ("الاقتران سليم لكن جهاز العرض بلا عنوان واي فاي: شغّل نقطة الاتصال في هاتف "
                "المستقبل واشبك هذا الهاتف عليها، أو اشبك الهاتفين على نفس شبكة الواي فاي. "
                "سيُرسل المحتوى تلقائياً فور ظهور العنوان")
    if not rinfo.get("token"):
        return "عنوان الواي فاي معروف لكن رمز الرفع مفقود — أعد الاقتران من «إدارة الأجهزة»"
    return ""


def wifi_status_text(link_state, rinfo, probe_ok=None, rinfo_age=None):
    """One-line Arabic diagnostic for the device-management screen."""
    if link_state == "open":
        return "واي فاي: بانتظار الاقتران الآمن — اضغط «اقتران آمن (تشفير)» بالأسفل"
    if link_state == "foreign":
        return "واي فاي: جهاز العرض مقترن بمرسل آخر — ألغِ اقترانه ثم اقترن من جديد"
    if rinfo is None:
        return "واي فاي: جارٍ جلب العنوان من جهاز العرض…"
    if not rinfo.get("wifi"):
        return ("واي فاي: جهاز العرض بلا عنوان واي فاي — شغّل نقطة الاتصال فيه "
                "واشبك هذا الهاتف عليها")
    ips = ", ".join(rinfo.get("ips") or [rinfo.get("ip", "")])
    text = "واي فاي جهاز العرض: " + ips
    if probe_ok is True:
        text += "  |  الرفع: يعمل ✔"
    elif probe_ok is False:
        text += "  |  الرفع: لا يرد — تأكد أن الهاتفين على نفس الشبكة/نقطة الاتصال"
    if rinfo_age is not None:
        text += "  |  آخر تحديث: منذ %d ث" % max(0, int(rinfo_age))
    return text
