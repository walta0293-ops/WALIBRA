import http.client, json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import mediaserver, secure as X, secure_flow as SF
from protocol import encode


def pair(tmp):
    """Paired sender+receiver security objects sharing a session."""
    rid = "rid1234"
    recv = SF.ReceiverSecurity(os.path.join(tmp, "recv.json"), rid)
    send = SF.SenderSecurity(os.path.join(tmp, "send.json"))
    send.rid = rid
    kind, pl = recv.route(json.loads(encode("pair_begin", send.start_pairing())[8:]))
    assert kind == "pair_begin"
    ok, body, _sas = recv.begin(pl[1])
    assert ok
    send.on_pair_reply(body)
    assert recv.accept()
    status, _ = recv.confirm(send.confirm_body())
    assert status == "ok"
    # adopt session on sender via first secure ack
    env = recv.ack_envelope("x", {"ok": True}, secure=True)
    send.open_frame(json.loads(env[8:]))
    assert send.sess is not None
    return send, recv


class ResendReplay(unittest.TestCase):
    def test_rebuilt_resend_accepted_and_runs_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            send, recv = pair(tmp)
            mid, env = send.build("clear", {})
            kind, pl = recv.route(json.loads(env[8:]))
            self.assertEqual(kind, "dispatch")
            # identical envelope again -> dropped silently, not a failure nack
            kind2, _ = recv.route(json.loads(env[8:]))
            self.assertEqual(kind2, "drop")
            # rebuilt resend (same command id, fresh counter) -> accepted;
            # receiver seen-id set is what prevents running it twice
            mid2, env2 = send.build("clear", {}, mid=mid)
            self.assertEqual(mid2, mid)
            kind3, pl3 = recv.route(json.loads(env2[8:]))
            self.assertEqual(kind3, "dispatch")
            self.assertEqual(pl3[0]["id"], mid)


class MediaServerSecurity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.srv = mediaserver.start(0, "a" * 32, self.tmp.name,
                                     lambda: "[]", lambda uri: None)
        self.port = self.srv.server_address[1]

    def tearDown(self):
        self.srv.shutdown(); self.srv.server_close(); self.tmp.cleanup()

    def get(self, path):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", path)
        r = c.getresponse(); body = r.read(); c.close()
        return r.status, body

    def test_token_rotation(self):
        self.assertEqual(self.get("/space?t=" + "a" * 32)[0], 200)
        self.srv.set_token("b" * 32)
        self.assertEqual(self.get("/space?t=" + "a" * 32)[0], 403)
        self.assertEqual(self.get("/space?t=" + "b" * 32)[0], 200)

    def test_lockout_after_wrong_tries(self):
        for _ in range(mediaserver.LOCK_AFTER):
            self.assertEqual(self.get("/space?t=wrong")[0], 403)
        self.assertEqual(self.get("/space?t=" + "a" * 32)[0], 429)

    def test_upload_cap(self):
        old = mediaserver.MAX_UPLOAD
        mediaserver.MAX_UPLOAD = 10
        try:
            c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            c.request("POST", "/upload?t=%s&name=x.mp4&offset=0&size=11" % ("a" * 32),
                      body=b"01234567890")
            r = c.getresponse(); r.read(); c.close()
            self.assertEqual(r.status, 413)
        finally:
            mediaserver.MAX_UPLOAD = old


if __name__ == "__main__":
    unittest.main()
