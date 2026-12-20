import os, random, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import livekit as LK


class MediaCheck(unittest.TestCase):
    def test_supported(self):
        self.assertIsNone(LK.media_error("clip.mp4", "video"))
        self.assertIsNone(LK.media_error("photo.JPG", "image"))
        self.assertIsNone(LK.media_error("song.m4a", "audio"))

    def test_unsupported_explains_in_arabic(self):
        err = LK.media_error("clip.mkv", "video")
        self.assertIn("MP4", err)
        self.assertIn("غير مدعومة", err)

    def test_missing_extension(self):
        self.assertIn("بلا امتداد", LK.media_error("IMG_1234", "image"))

    def test_kind_for_name(self):
        self.assertEqual(LK.kind_for_name("a.mp3"), "audio")
        self.assertIsNone(LK.kind_for_name("a.xyz"))


class LiveScenes(unittest.TestCase):
    def test_ready_replies(self):
        for i in range(len(LK.READY_REPLIES)):
            sc = LK.reply_scene(i)
            self.assertTrue(sc["layers"])

    def test_scene_from_text_guesses_bg(self):
        self.assertEqual(LK.scene_from_text("وعدت وحيداً في الليل")["animated_bg"], "road")
        self.assertEqual(LK.scene_from_text("صوت المطر على النافذة")["animated_bg"], "rain")
        self.assertEqual(LK.scene_from_text("أي نص", "sea")["animated_bg"], "sea")
        sc = LK.scene_from_text("خاطرة قصيرة")
        texts = [l.get("text", "") for l in sc["layers"]]
        self.assertIn("إرث الحروف", texts)

    def test_quiz_and_scores(self):
        sc = LK.quiz_scene("ما عاصمة اليمن؟", "صنعاء\nعدن\nتعز", 45)
        self.assertEqual(sc["countdown_secs"], 45)
        self.assertIn("الإجابة", LK.quiz_answer_scene("س", "صنعاء")["layers"][0]["text"])
        rows = LK.parse_scores("أحمد = 3\nسارة 5\nخالد: 1")
        self.assertEqual(rows[0], ("سارة", 5))
        self.assertTrue(LK.scores_scene("أحمد = 3")["layers"])

    def test_raffle(self):
        names = LK.parse_names("أحمد\nسارة، خالد\nأحمد")
        self.assertEqual(names, ["أحمد", "سارة", "خالد"])
        winner = LK.pick_winner(names, random.Random(1))
        self.assertIn(winner, names)
        sc = LK.raffle_scene(names, winner)
        self.assertEqual(sc["raffle"]["winner"], winner)
        self.assertIsNone(LK.pick_winner([]))


if __name__ == "__main__":
    unittest.main()
