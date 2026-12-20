import os, time, unittest
import stickman as SM

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

class CharacterTest(unittest.TestCase):
    def test_stickman_moves_jumps_speaks(self):
        s = SM.Stickman(); now = time.time()
        s.command({"action": "right"}, now)
        for i in range(20):
            s.step(0.05, now + i * 0.05)
        assert s.visible and s.x > 0.6
        s.command({"action": "jump"}, now); s.step(0.1, now)
        assert s.y > 0.12
        s.command({"action": "say", "text": "أهلاً"}, now)
        assert s.speech == "أهلاً"
        assert set(s.joints()) >= {"head", "hip", "hand_l", "foot_r"}

    def test_car_drives_and_honks(self):
        c = SM.Car(); now = time.time()
        c.command({"action": "right"}, now)
        for _ in range(20):
            c.step(0.05, now)
        assert c.visible and c.x > 0.6 and c.wheel != 0
        c.command({"action": "jump"}, now)
        assert c.speech == "بيب بيب!"
        c.command({"action": "hide"}, now)
        assert not c.visible and c.speed == 0

    def test_wired_sender_receiver(self):
        with open(os.path.join(HERE, "sender_app.py"), encoding="utf-8") as f:
            send = f.read()
        with open(os.path.join(HERE, "receiver_app.py"), encoding="utf-8") as f:
            recv = f.read()
        assert "CharacterPage" in send and "ستيك مان / سيارة" in send
        assert "CharacterView" in recv and '"character"' in recv

if __name__ == "__main__":
    unittest.main()
