import os
import unittest

import steps as ST

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


class SenderStepsTest(unittest.TestCase):
    def test_nothing_done_no_false_tam(self):
        steps = ST.sender_steps({})
        text = ST.format_steps(steps)
        self.assertNotIn("تم ✔", text)
        self.assertEqual(ST.current_step(steps)["n"], 1)
        self.assertIn("فتح إعدادات الواي فاي", text)

    def test_verified_steps_say_tam(self):
        steps = ST.sender_steps({"wifi_on_network": True, "ble_ready": True,
                                 "paired": True, "probe_ok": True,
                                 "display_ok": True, "link_state": "paired"})
        self.assertIsNone(ST.current_step(steps))
        self.assertEqual(ST.format_steps(steps).count("تم ✔"), 5)
        self.assertIn("كل الخطوات تمت ✔", ST.format_steps(steps))

    def test_probe_failure_shows_reason_not_tam(self):
        steps = ST.sender_steps({"wifi_on_network": True, "ble_ready": True,
                                 "paired": True, "probe_ok": False,
                                 "link_state": "paired"})
        cur = ST.current_step(steps)
        self.assertEqual(cur["n"], 4)
        self.assertIn("لا يرد", cur["hint"])

    def test_open_pairing_hint(self):
        steps = ST.sender_steps({"wifi_on_network": True, "ble_ready": True,
                                 "link_state": "open"})
        self.assertIn("اقتران آمن", ST.current_step(steps)["hint"])


class ReceiverStepsTest(unittest.TestCase):
    def test_receiver_flow(self):
        steps = ST.receiver_steps({"hotspot_or_ip": True})
        self.assertEqual(ST.current_step(steps)["n"], 2)
        text = ST.format_steps(steps)
        self.assertEqual(text.count("تم ✔"), 1)
        steps = ST.receiver_steps({"hotspot_or_ip": True, "ble_advertising": True,
                                   "sender_paired": True, "display_ok": True})
        self.assertIsNone(ST.current_step(steps))


class ActionResultTest(unittest.TestCase):
    def test_tam_only_on_ack(self):
        self.assertEqual(ST.action_result_text("عرض النص", {"ok": True}),
                         "تم ✔: عرض النص")
        self.assertTrue(ST.action_result_text("عرض النص", {"ok": False}).startswith("لم يتم"))
        self.assertTrue(ST.action_result_text("عرض الفيديو",
                                              {"ok": True, "media_error": "decode"}).startswith("لم يتم"))
        self.assertIn("decode", ST.action_result_text("عرض الفيديو",
                                                      {"ok": True, "media_error": "decode"}))
        self.assertTrue(ST.action_result_text("عرض النص", None).startswith("لم يتم"))


class WifiWiringTest(unittest.TestCase):
    def test_java_helper(self):
        src = read("java", "org", "bleremote", "WifiHelper.java")
        for needle in ("Settings.Panel.ACTION_WIFI", "ACTION_INTERNET_CONNECTIVITY",
                       "ACTION_WIFI_SETTINGS", "TETHER_SETTINGS",
                       "WifiNetworkSpecifier", "requestNetwork", "wifiInfo"):
            self.assertIn(needle, src)

    def test_sender_buttons_and_resume(self):
        src = read("sender_app.py")
        self.assertIn("فتح إعدادات الواي فاي", src)
        self.assertIn("open_wifi_settings", src)
        self.assertIn("sender_steps", src)
        self.assertIn("def on_resume", src)

    def test_receiver_buttons(self):
        src = read("receiver_app.py")
        self.assertIn("فتح إعدادات نقطة الاتصال", src)
        self.assertIn("فتح إعدادات الواي فاي", src)
        self.assertIn("receiver_steps", src)


if __name__ == "__main__":
    unittest.main()
