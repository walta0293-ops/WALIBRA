import os, time, unittest
import ideas as ID

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

class IdeasTest(unittest.TestCase):
    def test_create_show_move_speak(self):
        a = ID.IdeaActor(); now = time.time()
        a.command({"action": "show", "idea": {"name": "نجمة", "symbol": "★",
                   "text": "أهلاً", "motion": "bounce", "color": "#FFD54F"}}, now)
        assert a.visible and a.idea["name"] == "نجمة"
        a.command({"action": "right"}, now)
        for _ in range(20):
            a.step(0.05, now)
        assert a.x > 0.6
        a.command({"action": "say", "text": "مرحباً بالجميع"}, now)
        assert a.speech == "مرحباً بالجميع"
        dx, dy, scale, angle = a.transform()
        assert dy >= 0 and scale == 1.0

    def test_clean_idea_rejects_bad_values(self):
        idea = ID.clean_idea({"motion": "fly", "color": "red", "size": 99})
        assert idea["motion"] == "bounce" and idea["color"] in ID.COLORS
        assert idea["size"] <= 2.5

    def test_wired(self):
        with open(os.path.join(HERE, "sender_app.py"), encoding="utf-8") as f:
            send = f.read()
        with open(os.path.join(HERE, "receiver_app.py"), encoding="utf-8") as f:
            recv = f.read()
        assert "IdeaStudio" in send and "استوديو الأفكار" in send
        assert "IdeaView" in recv and '"idea"' in recv

if __name__ == "__main__":
    unittest.main()

class CodePlayerTest(unittest.TestCase):
    def test_control_pad_and_examples(self):
        with open(os.path.join(HERE, "sender_app.py"), encoding="utf-8") as f:
            send = f.read()
        assert "مشغّل كود بايثون" in send
        assert "أزرار التحكم بالبرنامج" in send
        assert "ستيك مان يتحرك" in send and "سيارة تتحرك" in send

class AutoBackgroundTest(unittest.TestCase):
    def test_auto_fit_and_resize(self):
        with open(os.path.join(HERE, "receiver_app.py"), encoding="utf-8") as f:
            recv = f.read()
        with open(os.path.join(HERE, "sender_app.py"), encoding="utf-8") as f:
            send = f.read()
        assert "def resolve_fit" in recv and "on_resize" in recv
        assert "تلقائي يملأ الشاشة" in send

class ChosenImprovementsTest(unittest.TestCase):
    def test_codec_repair_volume_log(self):
        with open(os.path.join(HERE, "sender_app.py"), encoding="utf-8") as f:
            send = f.read()
        with open(os.path.join(HERE, "java/org/bleremote/SenderMedia.java"), encoding="utf-8") as f:
            java = f.read()
        assert "probeCodec" in java and "probeCodec" in send
        assert "repair_connection" in send and "إصلاح الاتصال بضغطة واحدة" in send
        assert "_on_volume_key" in send and "أزرار الصوت للتنقل" in send
        assert "log_error" in send and "مسح سجل الأخطاء" in send

class SmoothUseTest(unittest.TestCase):
    def test_shape_cache_and_background_save(self):
        with open(os.path.join(HERE, "protocol.py"), encoding="utf-8") as f:
            proto = f.read()
        with open(os.path.join(HERE, "store.py"), encoding="utf-8") as f:
            store = f.read()
        assert "_shape_cache" in proto
        assert "threading.Timer" in store
