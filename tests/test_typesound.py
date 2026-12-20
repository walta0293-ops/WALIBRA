import os, wave, unittest
import typesound

class TypeSound(unittest.TestCase):
    def test_files_exist_and_are_valid_wav(self):
        for f in typesound.FILES.values():
            p = os.path.join(typesound.HERE, "sounds", f)
            self.assertTrue(os.path.isfile(p), f)
            with wave.open(p) as w:
                self.assertGreater(w.getnframes(), 500)

    def test_silent_noop_without_android(self):
        typesound.enabled = True
        for ch, nx in (("a", "x"), (" ", "x"), ("b", "\n")):
            typesound.key_for(ch, nx)                       # must never raise on desktop
        typesound.enabled = False

    def test_line_end(self):
        t = "ab\ncd"
        self.assertEqual([typesound.line_end(t, i) for i in range(4)], [False, True, False, True])

if __name__ == "__main__": unittest.main()
