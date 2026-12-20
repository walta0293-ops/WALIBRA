import os, re, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESERVED = ("name", "manager", "size", "pos", "width", "height", "x", "y", "parent", "children", "canvas",
            "top", "right", "center_x", "center_y", "opacity", "disabled", "pos_hint", "size_hint")

class ScreenAttrs(unittest.TestCase):
    def test_pages_do_not_overwrite_kivy_screen_properties(self):
        """`self.name = TextInput(...)` inside a Screen crashed the app at start: Screen.name must stay a str."""
        s = open(os.path.join(HERE, "sender_app.py"), encoding="utf-8").read()
        for m in re.finditer(r"^class (\w+)\((?:Page|Screen)\):", s, re.M):
            rest = s[m.end():]; nxt = re.search(r"^class ", rest, re.M)
            body = rest[:nxt.start()] if nxt else rest
            for a in RESERVED:
                self.assertIsNone(re.search(r"self\.%s\s*=[^=]" % a, body), "%s assigns self.%s" % (m.group(1), a))

    def test_paperview_does_not_overwrite_widget_properties(self):
        s = open(os.path.join(HERE, "paperview.py"), encoding="utf-8").read()
        for a in RESERVED:
            self.assertIsNone(re.search(r"self\.%s\s*=[^=]" % a, s), "PaperView assigns self." + a)

if __name__ == "__main__":
    unittest.main()
