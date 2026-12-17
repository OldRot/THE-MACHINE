"""Voice altyapisi testleri — sadece stdlib, indirme yok, gercek eylem yok.

Calistir:  python -m unittest discover -s tests -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from voice_core import (CommandBook, SelfNoiseRegistry, gate_intent,
                        normalize_tr)
import machine_hands as hands
import machine_voice as voice


class TestNormalize(unittest.TestCase):
    def test_turkish(self):
        self.assertEqual(normalize_tr("KAPAT!  Şunu"), "kapat sunu")
        self.assertEqual(normalize_tr("Ekranı Kilitle"), "ekrani kilitle")


class TestCommandBook(unittest.TestCase):
    def setUp(self):
        self.book = CommandBook()

    def test_exact(self):
        m = self.book.match("sesi kapat")
        self.assertIsNotNone(m)
        self.assertEqual(m["cmd"]["id"], "mute")

    def test_arg_capture(self):
        m = self.book.match("chrome penceresine odaklan")
        self.assertIsNotNone(m)
        self.assertEqual(m["arg"], "chrome")

    def test_no_match(self):
        self.assertIsNone(self.book.match("alakasiz bir cumle xyz"))


class TestGate(unittest.TestCase):
    def setUp(self):
        self.book = CommandBook()

    def test_low_stt_blocked(self):
        m = self.book.match("sesi kapat")
        intent, reason = gate_intent(m, "sesi kapat", 0.3, min_stt=0.55)
        self.assertIsNone(intent)
        self.assertIn("low_stt", reason)

    def test_ok_and_params_merged(self):
        m = self.book.match("sesi kapat")
        intent, _ = gate_intent(m, "sesi kapat", 0.9)
        self.assertIsNotNone(intent)
        self.assertEqual(intent.action["params"].get("key"), "mute")


class TestHandsDryRun(unittest.TestCase):
    def setUp(self):
        hands.BACKEND = hands.DryRunBackend()
        hands.PENDING_CONFIRM["intent"] = None

    def test_simple_intent(self):
        r = hands.execute_intent(
            {"command_id": "mute", "transcript": "sesi kapat",
             "action": {"type": "media", "params": {"key": "mute"}}})
        self.assertTrue(r["ok"])
        self.assertTrue(r["verified"])

    def test_destructive_needs_confirm(self):
        it = {"command_id": "shutdown", "transcript": "bilgisayari kapat",
              "action": {"type": "shutdown", "destructive": True, "params": {}}}
        r = hands.execute_intent(it)
        self.assertEqual(r["result"], "needs_confirm")
        r2 = hands.execute_intent(it, confirmed_phrase="evet")
        # Onaylansa bile shutdown hands katmanindan bilerek engellenir.
        self.assertEqual(r2["result"], "failed")
        self.assertIn("engellendi", r2["detail"])

    def test_pending_confirmation_flow(self):
        it = {"command_id": "x", "transcript": "sesi kapat",
              "action": {"type": "media", "destructive": True,
                         "params": {"key": "mute"}}}
        r = hands.execute_intent(it)
        self.assertEqual(r["result"], "needs_confirm")
        r2 = hands.take_pending_confirmation("evet")
        self.assertTrue(r2["ok"])

    def test_close_app_destructive_then_dry_run(self):
        # close_app destructive: once onay ister, onaylaninca backend'e gider.
        hands.PENDING_CONFIRM["intent"] = None
        it = {"command_id": "close-app", "transcript": "notepad kapat",
              "action": {"type": "close_app", "destructive": True, "params": {"arg": "notepad"}}}
        r = hands.execute_intent(it)
        self.assertEqual(r["result"], "needs_confirm")
        r2 = hands.execute_intent(it, confirmed_phrase="evet")
        self.assertTrue(r2["ok"])  # dry-run backend
        self.assertTrue(r2["verified"])


class TestPipeline(unittest.TestCase):
    def test_text_to_intent(self):
        pipe = voice.VoicePipeline(config={**voice.CONFIG, "face_gate": "off"})
        intent = pipe.process_text("sesi kapat")
        self.assertIsNotNone(intent)
        self.assertEqual(intent.command_id, "mute")

    def test_rejected_when_low_confidence(self):
        pipe = voice.VoicePipeline(config={**voice.CONFIG, "face_gate": "off"})
        self.assertIsNone(pipe.process_text("sesi kapat", stt_confidence=0.1))


class TestSelfNoise(unittest.TestCase):
    def test_registry(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            reg = SelfNoiseRegistry(Path(d) / "pids.json")
            reg.register(4242)
            self.assertTrue(reg.is_mine(4242))
            self.assertFalse(reg.is_mine(9999))
            reg2 = SelfNoiseRegistry(Path(d) / "pids.json")
            self.assertTrue(reg2.is_mine(4242))
            reg2.discard(4242)
            self.assertFalse(reg2.is_mine(4242))


if __name__ == "__main__":
    unittest.main()
