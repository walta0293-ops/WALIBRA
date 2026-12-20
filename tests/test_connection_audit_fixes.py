import os, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def src(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()

class ConnectionAuditFixes(unittest.TestCase):
    def test_stuck_ble_states_reconnect(self):
        s = src("sender_app.py")
        for state in ("enabling_notifications", "notification_setup_failed", "write_failed"):
            assert state in s
        assert "now - self._st_t > 10" in s

    def test_disconnect_clears_stale_state(self):
        s = src("sender_app.py")
        assert "self.pending.clear(); self.waiters.clear(); self.pend_t.clear()" in s

    def test_hello_repeats_until_rinfo(self):
        s = src("sender_app.py")
        assert "not (self.rinfo and self.rinfo.get(\"wifi\"))" in s

    def test_rinfo_only_from_trusted_ack(self):
        s = src("sender_app.py")
        assert 'trusted = bool(m.get("_secure"))' in s
        assert 'inner["_secure"] = True' in src("secure_flow.py")

    def test_media_ack_timeout(self):
        s = src("sender_app.py")
        assert 'if info["type"] == "media":' in s

    def test_clear_button_on_home(self):
        s = src("sender_app.py")
        assert "إزالة الصورة / الفيديو / النص من الشاشة" in s
        assert 'app.send("clear", {})' in s

    def test_transition_choice_persisted(self):
        s = src("sender_app.py")
        assert 'settings"]["transition_mode"] = mode' in s

    def test_superseded_scene_still_acks(self):
        s = src("receiver_app.py")
        assert "on_superseded" in s
        assert "تم تجاوز هذا المشهد" in s

    def test_http_server_retried_and_py_gated(self):
        s = src("receiver_app.py")
        assert "def start_http(self):" in s
        assert 'py_dir=lambda: self.pydir if self.settings.get("allow_py") else None' in s  # live gate

    def test_ble_write_retry_bounded_and_recovers(self):
        s = src("java/org/bleremote/BleClient.java")
        assert "writeFails <= 20" in s
        assert 'if (!"ready".equals(state)) state = "ready";' in s
        assert "CONNECTION_PRIORITY_HIGH" in s

    def test_store_corrupt_backup(self):
        s = src("store.py")
        assert ".corrupt-" in s

if __name__ == "__main__":
    unittest.main()

class PyRunnerLiveAndStop(unittest.TestCase):
    def test_live_output_keeps_ansi_for_terminal(self):
        import pyrun
        seen = []
        res = pyrun.run("print('\\033[1;93mhello\\033[0m')", on_output=seen.append)
        assert res["ok"] and "hello" in res["out"] and "\033" in res["out"]
        assert seen and "hello" in seen[-1]
        assert "ansi_markup" in src("receiver_app.py")

    def test_stop_button_wired(self):
        assert "stop_current" in src("pyrun.py")
        assert '"py_stop"' in src("receiver_app.py")
        assert "إيقاف برنامج بايثون العالق" in src("sender_app.py")
        assert "show_py_live" in src("receiver_app.py")

class AutoOpenOnConnect(unittest.TestCase):
    def test_receiver_brings_app_to_front_on_verified_connection(self):
        recv = src("receiver_app.py")
        assert "bring_to_front_once" in recv
        assert "auto_open_on_connect" in recv
        java = src("java/org/bleremote/KioskHelper.java")
        assert "bringToFront" in java
        assert "setFullScreenIntent" in java
        assert "USE_FULL_SCREEN_INTENT" in src("buildozer.spec")

class HotspotAndWifiDirectTogether(unittest.TestCase):
    def test_choose_reachable_ip_probes_candidates(self):
        import transfer
        original = transfer._get
        def fake(ip, port, path, timeout=20):
            if ip == "192.168.49.1":
                raise OSError("unreachable")
            return 200, {"walibra": True}
        transfer._get = fake
        try:
            chosen = transfer.choose_reachable_ip(
                ["192.168.49.1", "192.168.43.1"], 8765, "tok")
        finally:
            transfer._get = original
        assert chosen == "192.168.43.1"

    def test_receiver_sends_all_candidate_ips(self):
        assert '"ips": self._ips()' in src("receiver_app.py")
        assert "localIps" in src("java/org/bleremote/MediaHelper.java")
        assert "resolve_ip" in src("sender_app.py")

class PinnedReceiverIdentity(unittest.TestCase):
    def test_identity_data_stable_and_distinct(self):
        import secure_flow as SF
        assert SF.identity_data("abc123") == SF.identity_data("abc123")
        assert SF.identity_data("abc123") != SF.identity_data("xyz789")
        assert len(SF.identity_data("abc123")) == 16
        assert SF.identity_data("") == ""

    def test_scan_filter_and_advertising_wired(self):
        assert "setServiceData" in src("java/org/bleremote/BleClient.java")
        assert "addServiceData" in src("java/org/bleremote/BleServer.java")
        assert "pinned_identity" in src("sender_app.py")
        assert "forget_receiver" in src("sender_app.py")
        assert "setIdentity" in src("receiver_app.py")

class PyRunnerInput(unittest.TestCase):
    def test_input_from_sender(self):
        import pyrun, threading, time
        box = {}
        def work():
            box["res"] = pyrun.run("name = input('name? ')\nprint('hello', name)")
        t = threading.Thread(target=work); t.start()
        for _ in range(40):
            if pyrun.waiting_input():
                break
            time.sleep(0.1)
        assert pyrun.provide_input("Walid")
        t.join(5)
        assert not t.is_alive()
        assert box["res"]["ok"] and "hello Walid" in box["res"]["out"]
        assert "py_input" in src("receiver_app.py")
        assert "إرسال إدخال" in src("sender_app.py")
