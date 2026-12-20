import os, shutil, tempfile, unittest
import fontlib

class FontLib(unittest.TestCase):
    def test_dropped_font_is_listed(self):
        old = fontlib.HERE; d = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(d, "fonts"))
            for f in ("MyFont.ttf", "Other.OTF", "notes.txt", "DejaVuSans.ttf", "DejaVuSerif.ttf"):
                open(os.path.join(d, "fonts", f), "wb").write(b"x")
            fontlib.HERE = d
            b = fontlib.bundled()
            self.assertIn("MyFont", b); self.assertIn("Other", b)
            self.assertIn("EN Serif", b)
            self.assertNotIn("notes", b); self.assertNotIn("DejaVuSans", b); self.assertNotIn("DejaVuSerif", b)
        finally:
            fontlib.HERE = old; shutil.rmtree(d)

if __name__ == "__main__": unittest.main()
