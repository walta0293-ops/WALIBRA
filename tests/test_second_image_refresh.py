"""Second sent image must replace the first on the Receiver.

Regression guards for the stale-image report (sender gallery):
- main scene / fixed-bg Image widgets use nocache=True, so a replaced
  file at the same path never shows the old cached texture;
- the big-image preview copy is keyed by size+mtime, not basename only,
  so a same-named new photo cannot reuse the old preview;
- apply_scene preparation is generation-guarded, so a slow earlier
  scene cannot land after a newer one and overwrite it.
"""
import os
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def receiver_src():
    with open(os.path.join(HERE, "receiver_app.py"), encoding="utf-8") as f:
        return f.read()


class SecondImageRefreshTest(unittest.TestCase):
    def test_scene_image_nocache(self):
        s = receiver_src()
        assert "Image(source=vpath" in s and "nocache=True" in s.split("Image(source=vpath")[1][:220]


    def test_fixed_bg_image_nocache(self):
        s = receiver_src()
        assert s.count("nocache=True") >= 3


    def test_preview_keyed_by_file_version(self):
        s = receiver_src()
        assert "preview_%s_%d_%d.jpg" in s
        assert "os.path.getsize(p)" in s and "os.path.getmtime(p)" in s


    def test_scene_prepare_generation_guard(self):
        # 1.0: generation guard is per layer system (channel), so a text
        # update can never supersede a media/background preparation.
        s = receiver_src()
        assert "def prepare(self, content, done, guard=False, on_superseded=None, channel=" in s
        assert "guard=True" in s
        assert "_gens" in s
        for ch in ('channel="text"', 'channel="media"', 'channel="background"'):
            assert ch in s

    def test_large_image_downscaled_before_upload(self):
        with open(os.path.join(HERE, "sender_app.py"), encoding="utf-8") as f:
            s = f.read()
        assert "def upload_file(self, path, kind=None)" in s
        assert "makeThumb(path, out, 1920)" in s
        assert 'self.upload_file(m["path"], m.get("kind"))' in s

    def test_upload_chunk_is_4mb(self):
        with open(os.path.join(HERE, "transfer.py"), encoding="utf-8") as f:
            s = f.read()
        assert "chunk=4194304" in s

    def test_transition_control_and_crossfade(self):
        recv = receiver_src()
        assert "export_as_image" in recv and "transition_between" in recv
        assert "transition_ms" in recv
        with open(os.path.join(HERE, "sender_app.py"), encoding="utf-8") as f:
            send = f.read()
        assert "انتقال الصور" in send
        assert '"mode": mode, "ms": ms' in send

    def test_media_errors_are_surfaced(self):
        recv = receiver_src()
        assert "check_media_error" in recv and "lastMediaError" in recv
        with open(os.path.join(HERE, "java/org/bleremote/MediaHelper.java"), encoding="utf-8") as f:
            java = f.read()
        assert "public static String lastMediaError" in java
        assert java.count("lastMediaError") >= 5

if __name__ == "__main__":
    unittest.main()
