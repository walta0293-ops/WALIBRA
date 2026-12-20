import re, unittest
import paperlogic as PL

class PaperLogic(unittest.TestCase):
    def test_styles_complete(self):
        self.assertEqual(set(PL.STYLES), set(PL.STYLE_ORDER))
        for k, s in PL.STYLES.items():
            for f in ("name", "bg", "paper", "ink"):
                self.assertTrue(s[f], (k, f))
            for f in ("bg", "paper", "ink"):
                self.assertRegex(s[f], r"^#[0-9A-Fa-f]{6}$")
        self.assertGreaterEqual(len(PL.STYLES), 8)

    def test_clean_cfg(self):
        c = PL.clean_cfg({"text": "x" * 50000, "style": "nope", "speed": 99, "size": "abc", "lamp": "zzz", "sound": 0})
        self.assertEqual(len(c["text"]), PL.MAX_TEXT); self.assertEqual(c["style"], "lamp")
        self.assertEqual(c["speed"], 10); self.assertEqual(c["size"], 3.4); self.assertEqual(c["lamp"], "auto"); self.assertFalse(c["sound"])
        self.assertEqual(PL.clean_cfg(None)["text"], ""); self.assertIs(PL.clean_cfg({"lamp": False})["lamp"], False)

    def test_wrap_keeps_reading_order(self):
        rows = PL.wrap_logical("السلام عليكم ورحمة الله وبركاته اما بعد", 90, lambda s: len(s) * 10)
        self.assertEqual(" ".join(rows), "السلام عليكم ورحمة الله وبركاته اما بعد")
        self.assertTrue(rows[0].startswith("السلام"))
        self.assertEqual(PL.wrap_logical("a\n\nb", 100, len), ["a", "", "b"])

    def test_direction(self):
        self.assertTrue(PL.is_rtl("مرحبا hello")); self.assertFalse(PL.is_rtl("hello مرحبا")); self.assertFalse(PL.is_rtl("123"))

    def test_typist_types_every_char_in_order(self):
        rows = ["ab", "", "cde"]; t = PL.Typist(rows); out = ""; ev = []
        while not t.done:
            e = t.step(); ev.append(e)
            if e == "char": out += t.last_char()
        self.assertEqual(out, "abcde"); self.assertEqual(ev.count("line"), 2); self.assertEqual(t.step(), "done")

    def test_typist_seek_restart_all(self):
        t = PL.Typist(["abc", "de"]); t.seek(5)
        self.assertEqual((t.li, t.col), (1, 1))
        t.reveal_all(); self.assertTrue(t.done); self.assertEqual((t.li, t.col), (1, 2))
        t.restart(); self.assertFalse(t.done); self.assertEqual((t.li, t.col), (0, 0))

    def test_cps_range(self):
        self.assertLess(PL.cps(1), PL.cps(10)); self.assertEqual(PL.cps(99), PL.cps(10))

    def test_sender_and_receiver_wiring(self):
        s = open("sender_app.py", encoding="utf-8").read(); r = open("receiver_app.py", encoding="utf-8").read()
        self.assertIn('"paper", "ورقة الآلة الكاتبة", PaperStudio(self)', s)
        self.assertRegex(s, r'"design_hub", "designer", "paper"')
        self.assertIn('t == "paper_ctl"', r); self.assertIn("paper_scene", r)

if __name__ == "__main__": unittest.main()
