"""Verified step-by-step guidance (pure Python, no Kivy).

وليد's rule: «كلما انفذ خطوة يقول تم» -- a step says «تم ✔» ONLY after
actual verification (network state detected, receiver reachable, BLE
paired, display acknowledged), never because a button was pressed.
If verification fails the step shows the Arabic reason and what to do
next instead of «تم».

Each step: {"n", "title", "done" (bool), "hint" (reason/next action
when not done)}.  The current step is the first one not done.
"""

AR_DIGITS = "٠١٢٣٤٥٦٧٨٩"


def _step(n, title, done, hint=""):
    return {"n": n, "title": title, "done": bool(done), "hint": "" if done else hint}


def sender_steps(f):
    """Facts: wifi_on_network (own Wi-Fi IP or SSID seen), ble_ready,
    paired, probe_ok (True/False/None), display_ok (last content acked
    displayed), link_state."""
    link = f.get("link_state") or "unknown"
    if link == "open":
        pair_hint = "اضغط «اقتران آمن (تشفير)» ووافق على الرمز في الهاتفين"
    elif link == "foreign":
        pair_hint = "جهاز العرض مقترن بمرسل آخر — ألغِ اقترانه من هاتفه ثم اقترن من جديد"
    else:
        pair_hint = "انتظر اكتمال الاقتران الآمن بعد الاتصال"
    if f.get("probe_ok") is False:
        wifi_hint = ("عنوان المستقبل معروف لكنه لا يرد — تأكد أن هذا الهاتف "
                     "متصل بنقطة اتصال المستقبل أو بنفس شبكة الواي فاي")
    elif not f.get("paired"):
        wifi_hint = "يُتحقق من الواي فاي تلقائياً بعد اكتمال الاقتران"
    else:
        wifi_hint = ("شغّل نقطة الاتصال في هاتف المستقبل واشبك هذا الهاتف عليها "
                     "من «فتح إعدادات الواي فاي»")
    return [
        _step(1, "الاتصال بشبكة واي فاي (نقطة المستقبل أو نفس الشبكة)",
              f.get("wifi_on_network"),
              "اضغط «فتح إعدادات الواي فاي» واختر نقطة اتصال هاتف المستقبل، ثم ارجع للتطبيق"),
        _step(2, "الاتصال بالمستقبل عبر البلوتوث", f.get("ble_ready"),
              "شغّل المستقبل في الهاتف الآخر ثم اضغط «بحث واتصال» هنا"),
        _step(3, "إتمام الاقتران الآمن", f.get("paired"), pair_hint),
        _step(4, "التحقق أن واي فاي المستقبل يرد (لرفع الصور والفيديو)",
              f.get("probe_ok") is True, wifi_hint),
        _step(5, "تجربة عرض (نص أو صورة) تظهر على شاشة المستقبل",
              f.get("display_ok"),
              "أرسل نصاً أو صورة تجريبية، وستظهر «تم» هنا فقط بعد تأكيد المستقبل عرضها"),
    ]


def receiver_steps(f):
    """Facts: hotspot_or_ip (own candidate IP exists), ble_advertising
    (advertising or connected), sender_paired (secure session/hello),
    display_ok (content shown)."""
    return [
        _step(1, "تشغيل نقطة الاتصال (أو الاتصال بنفس شبكة الواي فاي)",
              f.get("hotspot_or_ip"),
              "اضغط «فتح إعدادات نقطة الاتصال» وشغّلها، ثم ارجع للتطبيق"),
        _step(2, "تشغيل استقبال الاتصال في هذا الهاتف",
              f.get("ble_advertising"),
              "اضغط «تشغيل الاتصال» وانتظر حتى يصبح جاهزاً"),
        _step(3, "اتصال المرسل وإتمام الاقتران الآمن",
              f.get("sender_paired"),
              "في هاتف المرسل: اشبك على نقطة اتصال هذا الهاتف، ثم «بحث واتصال» ووافق على رمز الاقتران"),
        _step(4, "وصول أول محتوى وعرضه على هذه الشاشة",
              f.get("display_ok"),
              "أرسل نصاً أو صورة من المرسل، وستظهر «تم» هنا فقط بعد عرضها فعلياً"),
    ]


def current_step(steps):
    for s in steps:
        if not s["done"]:
            return s
    return None


def format_steps(steps):
    """Large readable Arabic lines; completed = «تم ✔», current one
    highlighted with its reason/next action, later ones plain."""
    cur = current_step(steps)
    lines = []
    for s in steps:
        num = AR_DIGITS[s["n"]] if s["n"] < 10 else str(s["n"])
        if s["done"]:
            lines.append("%s) %s — تم ✔" % (num, s["title"]))
        elif cur is s:
            lines.append("%s) ◀ الآن: %s" % (num, s["title"]))
            if s["hint"]:
                lines.append("     " + s["hint"])
        else:
            lines.append("%s) %s" % (num, s["title"]))
    if cur is None:
        lines.append("كل الخطوات تمت ✔ — جاهز للبث")
    return "\n".join(lines)


def ack_ok(d):
    """True only when the Receiver acknowledged actual success: ok flag
    set and no media/display error riding along."""
    if not isinstance(d, dict) or not d.get("ok"):
        return False
    if str(d.get("media_error") or "").strip():
        return False
    return True


def action_result_text(label, d):
    """«تم ✔» only on verified receiver acknowledgement; otherwise the
    Arabic failure reason.  Used for every sender action."""
    if ack_ok(d):
        return "تم ✔: " + label
    reason = ""
    if isinstance(d, dict):
        reason = str(d.get("media_error") or d.get("result") or "").strip()
    if not reason:
        reason = "لم يؤكد جهاز العرض التنفيذ — تأكد من الاتصال ثم أعد المحاولة"
    return "لم يتم: %s — %s" % (label, reason)
