"""THE MACHINE — voice katmani (ayri surec, NORMAL oncelikte calismali).

Zincir: mikrofon -> wake word -> VAD -> STT -> guven kapisi -> hands API.
Indirme gerekmez: faster-whisper / sounddevice / openwakeword kurulu
degilse `--demo` modu metin girisiyle ucundan uca calisir (test icin).

Kullanim:
    python machine_voice.py --demo          # metin yaz, intent uretilsin
    python machine_voice.py                 # gercek mikrofon zinciri (opsiyonel bagimliliklar)

face_gate: her intent'ten once node API'den /api/face okur.
  warn   -> ADMIN degilse sadece audit'e yaz, yine de gonder
  strict -> ADMIN degilse gonderme
  off    -> sorma
"""
import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from voice_core import (AuditWriter, CommandBook, gate_intent, load_config)  # noqa: E402

CONFIG = load_config()
AUDIT = AuditWriter()
BOOK = CommandBook()


# ------------------------------------------------------------------ STT
class FakeSTT:
    """Test/demo: transkripti dogrudan alir, guven hep yuksek."""

    name = "fake"

    def transcribe_text(self, text):
        return text.strip(), 0.99


class FasterWhisperSTT:
    """Tembel yukleme. Kurulum icin bkz. docs/VOICE-INFRA.md (simdi indirme yok)."""

    name = "faster-whisper"

    def __init__(self):
        from faster_whisper import WhisperModel  # noqa: F401

        self._model_cls = WhisperModel
        self._model = None

    def _load(self):
        if self._model is None:
            self._model = self._model_cls(
                CONFIG.get("whisper_model", "large-v3-turbo"),
                device=CONFIG.get("whisper_device", "cuda"),
                compute_type=CONFIG.get("whisper_compute", "int8_float16"),
            )

    def transcribe_audio(self, samples, sample_rate=16000):
        """samples: float32 numpy dizi (sounddevice yolunda)."""
        self._load()
        segments, info = self._model.transcribe(
            samples, language="tr", vad_filter=True,
            initial_prompt="THE MACHINE, sesli komutlar: pencere, uygulama, kapat, aç, kilitle.",
        )
        segs = list(segments)
        text = " ".join(s.text.strip() for s in segs).strip()
        conf = 0.0
        if segs:
            conf = max(0.0, min(1.0, 0.5 + sum(s.avg_logprob for s in segs) / (2 * len(segs))))
        return text, conf


def make_stt():
    if CONFIG.get("backend_stt") == "fake":
        return FakeSTT()
    try:
        return FasterWhisperSTT()
    except Exception as e:
        print(f"[voice] faster-whisper yok ({e}); FakeSTT'ye dustu (--demo ayni yol)", flush=True)
        return FakeSTT()


# ------------------------------------------------------------------ yuz kapisi
def face_role():
    """Node API'den /api/face; erisilemezse None."""
    try:
        with urllib.request.urlopen(CONFIG["node_api"] + "/api/face", timeout=1.5) as r:
            data = json.loads(r.read())
        faces = data.get("faces") or []
        if faces:
            return faces[0].get("role")
        return None
    except Exception:
        return None


def face_gate_ok(mode=None):
    mode = mode or CONFIG.get("face_gate", "warn")
    if mode == "off":
        return True, "off"
    role = face_role()
    if role == "ADMIN":
        return True, "admin"
    if mode == "strict":
        return False, f"strict_block role={role}"
    return True, f"warn role={role}"


# ------------------------------------------------------------------ pipeline
class VoicePipeline:
    """Metin -> intent -> hands API. Testler bunu dogrudan kullanir."""

    def __init__(self, book=None, config=None):
        self.book = book or BOOK
        self.config = config or CONFIG

    def process_text(self, text, stt_confidence=0.99):
        match = self.book.match(text, min_score=self.config.get("min_match_score", 0.72))
        intent, reason = gate_intent(
            match, text, stt_confidence,
            min_stt=self.config.get("min_stt_confidence", 0.55))
        if intent is None:
            AUDIT.write("rejected", {"transcript": text, "reason": reason,
                                     "stt_confidence": stt_confidence})
            print(f"[voice] RED ({reason}): {text!r}", flush=True)
            return None
        ok, why = face_gate_ok(self.config.get("face_gate"))
        AUDIT.write("gate", {"command_id": intent.command_id, "face": why})
        if not ok:
            print(f"[voice] YUZ KAPISI BLOKE ({why}): {intent.command_id}", flush=True)
            return None
        return intent

    def send_to_hands(self, intent):
        body = json.dumps({"intent": intent.to_dict(),
                           "transcript": intent.transcript}).encode()
        req = urllib.request.Request(
            self.config["hands_api"] + "/intent", data=body,
            headers={"Content-Type": "application/json",
                     "X-Machine-Token": self.config.get("hands_token", "")},
            method="POST")
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())


def demo_loop(pipe: VoicePipeline):
    print("[voice] DEMO modu: komut yaz (orn. 'chrome penceresine odaklan'), "
          "cikmak icin bos satir + Ctrl+C", flush=True)
    print("[voice] eller ayri surecte calismiyorsa intent sadece audit'e duser", flush=True)
    while True:
        try:
            line = input("komut> ").strip()
        except EOFError:
            break
        if not line:
            continue
        intent = pipe.process_text(line)
        if intent is None:
            continue
        print(f"[voice] intent: {intent.command_id} score={intent.score:.2f} "
              f"action={intent.action}", flush=True)
        try:
            res = pipe.send_to_hands(intent)
            print(f"[voice] hands yaniti: {res}", flush=True)
        except Exception as e:
            print(f"[voice] hands'a ulasilamadi ({e}); intent audit'te", flush=True)
            AUDIT.write("intent_undelivered", intent.to_dict())


def live_loop(pipe: VoicePipeline):
    """Gercek mikrofon zinciri. sounddevice/openwakeword yoksa net hata."""
    try:
        import sounddevice as sd  # noqa: F401
        import numpy as np
    except Exception as e:
        print(f"[voice] Canli mod icin bagimlilik eksik: {e}", flush=True)
        print("[voice] Simdilik: python machine_voice.py --demo", flush=True)
        return
    print("[voice] Canli mod iskeleti hazir; wake-word/VAD dongusu "
          "bagimliliklar kurulunca doldurulacak (docs/VOICE-INFRA.md)", flush=True)
    # TODO(install-sonrasi): openWakeWord -> Silero VAD -> buffer -> STT


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="metin girisiyle calistir")
    args = ap.parse_args()
    pipe = VoicePipeline()
    print(f"[voice] komut sayisi={len(pipe.book.commands)} "
          f"face_gate={CONFIG.get('face_gate')} stt={make_stt().name}", flush=True)
    if args.demo:
        demo_loop(pipe)
    else:
        live_loop(pipe)


if __name__ == "__main__":
    main()
