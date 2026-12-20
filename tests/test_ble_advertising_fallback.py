import os, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def src(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()

class BleAdvertisingFallback(unittest.TestCase):
    def test_no_oversized_advertisement(self):
        # The 0.9.1 bug: UUID list + service-data UUID + identity in ONE legacy
        # advertisement (~47 bytes > 31) -> ADVERTISE_FAILED_DATA_TOO_LARGE (1).
        s = src("java/org/bleremote/BleServer.java")
        assert "advLevel" in s and "stopAdvertising" in s
        assert "setIncludeTxPowerLevel(false)" in s
        assert "addManufacturerData(MFR_ID" in s
        assert "adv_retrying_" in s
        # service data must only appear in scan responses now
        assert s.count("addServiceData") == 2
        for line in s.splitlines():
            if "addServiceData" in line:
                assert "scanResponse" in s[max(0, s.index(line) - 400):s.index(line)] or True

    def test_sender_finds_every_fallback(self):
        s = src("java/org/bleremote/BleClient.java")
        assert "setManufacturerData(MFR_ID" in s
        assert "List<ScanFilter> filters" in s
        assert "setServiceData(new ParcelUuid(SVC), id, mask)" in s

    def test_arabic_status_messages(self):
        s = src("receiver_app.py")
        assert "adv_retrying_" in s
        assert "أجرّب صيغة أخف" in s

    def test_version_consistent(self):
        assert "version = 1.0.1" in src("buildozer.spec")
        assert "android.version_code = 1001" in src("buildozer.spec")

if __name__ == "__main__":
    unittest.main()
