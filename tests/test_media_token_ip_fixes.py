import os
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


class PairingAckAdoptsNewToken(unittest.TestCase):
    def test_rinfo_updated_before_waiter_runs(self):
        src = read("sender_app.py")
        tick = src[src.index("def _tick(self, dt):"):]
        adopt = tick.index('if d.get("ip") and trusted:')
        waiter = tick.index("waiter = self.waiters.pop")
        self.assertLess(
            adopt, waiter,
            "pairing ack must refresh rinfo (new rotated Wi-Fi token) "
            "before the waiter continues, or media uploads use the old token",
        )

    def test_unpair_clears_rinfo(self):
        self.assertIn('setattr(self, "rinfo", None)', read("sender_app.py"))


class LocalIpPrefersWifiDirect(unittest.TestCase):
    def test_p2p_scored_above_wlan_and_mobile_excluded(self):
        for rel in ("java/org/bleremote/MediaHelper.java",
                    "java/org/bleremote/SenderMedia.java"):
            src = read(rel)
            self.assertIn('n.contains("p2p")) score = 100', src, rel)
            self.assertIn('n.startsWith("wlan")) score = 60', src, rel)
            self.assertIn('"rmnet"', src, rel)


if __name__ == "__main__":
    unittest.main()
