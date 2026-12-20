"""0.9.3 regression tests: Wi-Fi/rinfo states, candidate probing, video
player choice, and text-only update redraw/ordering."""
import os
import unittest

import linkstate as LS
import transfer

ROOT = os.path.join(os.path.dirname(__file__), "..")


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


class RinfoStates(unittest.TestCase):
    def test_token_without_ip_is_kept_as_no_wifi(self):
        r = LS.parse_rinfo({"ip": "", "ips": "", "port": 8765, "token": "t" * 32})
        self.assertIsNotNone(r)
        self.assertFalse(r["wifi"])
        self.assertEqual(r["token"], "t" * 32)
        msg = LS.media_block_reason("paired", r)
        self.assertIn("نقطة الاتصال", msg)

    def test_ack_without_media_info_is_none(self):
        self.assertIsNone(LS.parse_rinfo({"ok": True, "result": "تم"}))
        self.assertIsNone(LS.parse_rinfo(None))

    def test_ip_list_parsed_and_deduped(self):
        r = LS.parse_rinfo({"ip": "192.168.43.1", "ips": "192.168.49.1,192.168.43.1,bad",
                            "token": "x"})
        self.assertTrue(r["wifi"])
        self.assertEqual(r["ip"], "192.168.43.1")
        self.assertEqual(r["ips"].count("192.168.43.1"), 1)
        self.assertIn("192.168.49.1", r["ips"])
        self.assertNotIn("bad", r["ips"])

    def test_pairing_states_have_distinct_arabic_reasons(self):
        open_msg = LS.media_block_reason("open", None)
        foreign_msg = LS.media_block_reason("foreign", None)
        self.assertIn("اقتران", open_msg)
        self.assertIn("مرسل آخر", foreign_msg)
        self.assertNotEqual(open_msg, foreign_msg)

    def test_usable_rinfo_has_no_block(self):
        r = LS.parse_rinfo({"ip": "192.168.43.1", "token": "x"})
        self.assertEqual(LS.media_block_reason("paired", r), "")

    def test_wifi_status_names_what_was_found(self):
        r = LS.parse_rinfo({"ip": "192.168.43.1", "ips": "192.168.43.1,192.168.49.1",
                            "token": "x"})
        text = LS.wifi_status_text("paired", r, probe_ok=True, rinfo_age=3)
        self.assertIn("192.168.43.1", text)
        self.assertIn("يعمل", text)
        self.assertIn("اقتران", LS.wifi_status_text("open", None))


class CandidateIps(unittest.TestCase):
    def test_advertised_first_then_gateway_fallback(self):
        out = LS.candidate_ips(["192.168.49.1"], ["192.168.43.55"])
        self.assertEqual(out[0], "192.168.49.1")
        self.assertIn("192.168.43.1", out)

    def test_own_address_never_probed(self):
        out = LS.candidate_ips([], ["192.168.43.1"])
        self.assertNotIn("192.168.43.1", out)

    def test_gateway_only_for_private(self):
        self.assertEqual(LS.gateway_of("10.0.0.7"), "10.0.0.1")
        self.assertEqual(LS.gateway_of("8.8.8.8"), "")


class ProbeAndUpload(unittest.TestCase):
    def test_probe_identifies_receiver_without_token(self):
        seen = {}
        original = transfer._get
        def fake(ip, port, path, timeout=20):
            seen["path"] = path
            return 403, {"error": "token"}
        transfer._get = fake
        try:
            self.assertTrue(transfer.probe_receiver("192.168.43.1", 8765))
        finally:
            transfer._get = original
        self.assertNotIn("t=", seen["path"])   # token never sent to a guessed address

    def test_choose_reachable_returns_empty_when_none_answer(self):
        original = transfer._get
        transfer._get = lambda *a, **k: (_ for _ in ()).throw(OSError("down"))
        try:
            self.assertEqual(transfer.choose_reachable_ip(["192.168.43.1"], 8765, "tok"), "")
        finally:
            transfer._get = original

    def test_multi_upload_tries_next_candidate(self):
        original = transfer.upload_resumable
        calls = []
        def fake(ip, port, token, path, progress=None, retries=3):
            calls.append(ip)
            if ip == "192.168.49.1":
                raise RuntimeError("unreachable")
            return "clip.mp4"
        transfer.upload_resumable = fake
        orig_probe = transfer.probe_receiver
        transfer.probe_receiver = lambda ip, port, timeout=2.0: True
        try:
            chosen, name = transfer.upload_resumable_multi(
                ["192.168.49.1", "192.168.43.1"], 8765, "tok", __file__)
        finally:
            transfer.upload_resumable = original
            transfer.probe_receiver = orig_probe
        self.assertEqual((chosen, name), ("192.168.43.1", "clip.mp4"))
        self.assertEqual(calls, ["192.168.49.1", "192.168.43.1"])


class VideoPlayerChoice(unittest.TestCase):
    def test_texture_view_not_surface_player(self):
        for rel in ("java/org/bleremote/MediaHelper.java",
                    "java/org/bleremote/ZoneVideo.java"):
            src = read(rel)
            self.assertIn("TextureView", src, rel)
            self.assertNotIn("new VideoView", src, rel)
            self.assertIn("lastMediaError", src, rel)

    def test_media_error_reported_to_sender(self):
        self.assertIn('"media_error": self._media_error()', read("receiver_app.py"))
        self.assertIn("_check_media_result", read("sender_app.py"))


class TextOnlyUpdateRedraw(unittest.TestCase):
    def test_layers_brought_to_front_and_redrawn(self):
        src = read("receiver_app.py")
        show = src[src.index("def show_layers"):src.index("def zones_scene")]
        self.assertIn("remove_widget(self.lv)", show)
        self.assertIn("add_widget(self.lv)", show)
        self.assertIn("set_layers(layers)", show)
        self.assertIn("_force_redraw", show)
        self.assertLess(show.index("add_widget(self.lv)"), show.index("set_layers(layers)"))

    def test_snapshot_removal_failsafe(self):
        src = read("receiver_app.py")
        self.assertIn("Clock.schedule_once(drop_snapshot, duration + 0.6)", src)
        self.assertIn('not getattr(self, "has_video", False)', src)

    def test_successive_text_updates_rebuild_layers(self):
        src = read("layers_view.py")
        set_layers = src[src.index("def set_layers"):src.index("def control")]
        self.assertIn("clear_widgets()", set_layers)
        self.assertIn("self.rt = {}", set_layers)
        # wrap again after layout so replacement text is not clipped/invisible
        self.assertIn("Clock.schedule_once(lambda dt: refresh(), 0.25)", src)

    def test_update_layers_hides_connection_panel(self):
        src = read("receiver_app.py")
        upd = src[src.index("def update_layers"):src.index("def play_audio_media")]
        self.assertIn("_show_connection_panel(False)", upd)


class SenderLinkWiring(unittest.TestCase):
    def test_rinfo_adopted_before_waiter_and_only_from_secure_ack(self):
        src = read("sender_app.py")
        tick = src[src.index("def _tick(self, dt):"):]
        adopt = tick.index("new_rinfo = LS.parse_rinfo")
        waiter = tick.index("waiter = self.waiters.pop")
        self.assertLess(adopt, waiter)
        self.assertIn('m.get("_secure")', tick[:waiter])

    def test_media_queued_and_flushed(self):
        src = read("sender_app.py")
        self.assertIn("self._pending_media = (scenes, done, fail)", src)
        self.assertIn("_flush_pending_media", src)

    def test_version_bumped(self):
        spec = read("buildozer.spec")
        self.assertIn("version = 1.0.0", spec)
        self.assertIn("android.version_code = 1000", spec)


if __name__ == "__main__":
    unittest.main()
