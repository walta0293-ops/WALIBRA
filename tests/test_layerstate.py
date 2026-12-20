"""WALIBRA 1.0 layer architecture regression tests.

Symptoms from وليد's two-phone test of 0.9.2 that must be impossible by
construction: (4) texts only appear after changing the background,
(5) text cannot be replaced, (2) image replacement, and background
persistence across text/media commands.
"""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from layerstate import LayerState, normalize_background, background_from_scene


class BackgroundOwnership(unittest.TestCase):
    def test_text_command_never_touches_background(self):
        st = LayerState({"kind": "image", "name": "bg.jpg", "fit": "cover"})
        st.set_text({"text": {"msgs": ["أهلاً"], "color": "#FFFFFF"}})
        self.assertEqual(st.background, {"kind": "image", "name": "bg.jpg", "fit": "cover"})
        st.set_text({"layers": [{"id": "main", "kind": "text", "text": "جديد"}]})
        self.assertEqual(st.background["kind"], "image")

    def test_media_command_never_touches_background_or_text(self):
        st = LayerState({"kind": "color", "color": "#101418"})
        st.set_text({"text": {"msgs": ["نص"]}})
        st.set_media({"visual": {"kind": "video", "name": "v.mp4"}})
        self.assertEqual(st.background, {"kind": "color", "color": "#101418"})
        self.assertEqual(st.text["msgs"], ["نص"])
        self.assertEqual(st.visual["kind"], "video")

    def test_clear_content_keeps_background(self):
        st = LayerState({"kind": "animated", "animated": "sea", "color": "#16222B"})
        st.set_text({"text": {"msgs": ["نص"]}})
        st.set_media({"visual": {"kind": "image", "name": "a.jpg"}, "audio": {"kind": "audio", "name": "a.mp3"}})
        st.clear_content()
        self.assertFalse(st.has_content())
        self.assertEqual(st.background["animated"], "sea")
        self.assertEqual(st.compose()["animated_bg"], "sea")

    def test_partial_scene_bg_is_ignored(self):
        # A text/media update carrying a stray bg must not move the bg.
        st = LayerState({"kind": "color", "color": "#101418"})
        st.apply_scene({"bg": "#FF0000", "text": {"msgs": ["نص"]}}, full=False)
        self.assertEqual(st.background["color"], "#101418")
        self.assertEqual(st.compose()["bg"], "#101418")

    def test_explicit_bg_in_partial_scene_applies(self):
        st = LayerState({"kind": "color", "color": "#101418"})
        st.apply_scene({"bg": "#0D1017", "animated_bg": "road", "bg_explicit": True,
                        "layers": [{"id": "m", "kind": "text", "text": "خاطرة"}]}, full=False)
        self.assertEqual(st.background, {"kind": "animated", "animated": "road", "color": "#0D1017"})


class TextReplacement(unittest.TestCase):
    def test_successive_texts_replace_without_background_change(self):
        st = LayerState({"kind": "color", "color": "#000000"})
        st.set_text({"layers": [{"id": "main", "kind": "text", "text": "الأول"}]})
        self.assertEqual(st.compose()["layers"][0]["text"], "الأول")
        st.set_text({"layers": [{"id": "main", "kind": "text", "text": "الثاني"}]})
        self.assertEqual(st.compose()["layers"][0]["text"], "الثاني")
        st.set_text({"text": {"msgs": ["ثالث"]}})
        self.assertEqual(st.compose()["text"]["msgs"], ["ثالث"])
        self.assertEqual(st.background, {"kind": "color", "color": "#000000"})

    def test_clear_text_keeps_media_and_background(self):
        st = LayerState({"kind": "color", "color": "#111111"})
        st.set_media({"visual": {"kind": "image", "name": "a.jpg"}})
        st.set_text({"text": {"msgs": ["نص"]}})
        st.clear_text()
        self.assertIsNone(st.text)
        self.assertEqual(st.visual["name"], "a.jpg")
        self.assertEqual(st.background["color"], "#111111")


class MediaReplacement(unittest.TestCase):
    def test_second_image_replaces_first(self):
        st = LayerState()
        st.set_media({"visual": {"kind": "image", "name": "one.jpg"}})
        st.set_media({"visual": {"kind": "image", "name": "two.jpg"}})
        self.assertEqual(st.compose()["visual"]["name"], "two.jpg")

    def test_clear_media_returns_to_background_and_text(self):
        st = LayerState({"kind": "color", "color": "#101418"})
        st.set_text({"text": {"msgs": ["يبقى"]}})
        st.set_media({"visual": {"kind": "video", "name": "v.mp4"}})
        st.set_media({"visual": None})
        sc = st.compose()
        self.assertNotIn("visual", sc)
        self.assertEqual(sc["text"]["msgs"], ["يبقى"])
        self.assertEqual(sc["bg"], "#101418")

    def test_audio_slot_independent_of_visual(self):
        st = LayerState()
        st.set_media({"visual": {"kind": "image", "name": "a.jpg"}})
        st.set_media({"audio": {"kind": "audio", "name": "a.mp3"}})
        self.assertEqual(st.visual["name"], "a.jpg")
        self.assertEqual(st.audio["name"], "a.mp3")


class FullSceneAndMigration(unittest.TestCase):
    def test_full_scene_replaces_all_and_sets_background(self):
        st = LayerState({"kind": "color", "color": "#101418"})
        st.set_media({"visual": {"kind": "image", "name": "old.jpg"}})
        st.apply_scene({"bg": "#141021", "layers": [{"id": "m", "kind": "text", "text": "سؤال"}],
                        "countdown_secs": 30}, full=True)
        self.assertEqual(st.background, {"kind": "color", "color": "#141021"})
        self.assertIsNone(st.visual)          # full scene without visual clears it
        self.assertEqual(st.countdown_secs, 30)

    def test_migrate_fixed_bg_wins_over_scene_bg(self):
        base = {"kind": "scene", "d": {"bg": "#FF0000", "text": {"msgs": ["قديم"]},
                                       "visual": {"kind": "image", "name": "a.jpg"}}}
        st = LayerState.migrate(base, {"kind": "image", "name": "mine.jpg", "fit": "auto"})
        self.assertEqual(st.background["name"], "mine.jpg")
        self.assertEqual(st.text["msgs"], ["قديم"])
        self.assertEqual(st.visual["name"], "a.jpg")

    def test_round_trip_persistence(self):
        st = LayerState({"kind": "animated", "animated": "rain", "color": "#101826"})
        st.set_text({"layers": [{"id": "m", "kind": "text", "text": "مطر"}]})
        st.set_media({"audio": {"kind": "audio", "name": "rain.mp3"}})
        st2 = LayerState.from_dict(st.to_dict())
        self.assertEqual(st2.compose(), st.compose())

    def test_normalize_rejects_junk(self):
        self.assertEqual(normalize_background({"kind": "color", "color": "red"}), {"kind": "none"})
        self.assertEqual(normalize_background({"kind": "animated", "animated": "lava"}), {"kind": "none"})
        self.assertEqual(normalize_background(None), {"kind": "none"})
        self.assertIsNone(background_from_scene({"text": {"msgs": ["x"]}}))


if __name__ == "__main__":
    unittest.main()
