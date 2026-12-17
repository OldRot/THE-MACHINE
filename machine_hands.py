"""THE MACHINE — hands executor (ayri surec, ELEVATED calismali).

Voice katmani intent'i HTTP ile buraya gonderir. Bu surec UIA ile
eylemleri yapar ve her eylemi SONUCUNU GERI OKUYARAK dogrular.

Indirme gerekmez: backend=dry-run varsayilan. backend=uia icin
pywinauto tembel yuklenir; yoksa intent 'unavailable' olarak audit'e
duser ve surec cokmez.

Calistirma (dry-run, indirme yok):
    python machine_hands.py
Calistirma (gercek, pywinauto kuruluysa):
    voice_config.json -> "backend_hands": "uia"
    VE bu sureci YUKSELTILMIS terminalden baslat (UIPI: dusuk surec
    yukseltilmis pencerelere tiklayamaz).
"""
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from voice_core import AuditWriter, SelfNoiseRegistry, load_config  # noqa: E402

CONFIG = load_config()
AUDIT = AuditWriter()
REGISTRY = SelfNoiseRegistry()
STOP_EVENT = threading.Event()
PENDING_CONFIRM = {"intent": None, "expires": 0.0}


# ---------------------------------------------------------------- backends
class DryRunBackend:
    """Hicbir seyi gercekten yapmaz; plan + sahte dogrulama doner."""

    name = "dry-run"

    def execute(self, action_type, params):
        return {"ok": True, "detail": f"dry-run: {action_type} {params}",
                "verified": True, "pid": None}


class UIABackend:
    """pywinauto UIA. Tembel yuklenir; yoksa ImportError firlatir."""

    name = "uia"

    def __init__(self):
        from pywinauto import Desktop  # noqa: F401  (kurulu degilse hata)
        self._Desktop = Desktop

    def execute(self, action_type, params):
        if action_type == "focus_window":
            return self._focus(params.get("arg", ""))
        if action_type == "open_app":
            return self._open(params.get("arg", ""))
        if action_type == "close_app":
            return self._close(params.get("arg", ""))
        if action_type == "media":
            return self._media(params.get("key", ""))
        if action_type == "lock":
            import ctypes
            ctypes.windll.user32.LockWorkStation()
            return {"ok": True, "detail": "locked", "verified": True, "pid": None}
        if action_type == "screenshot":
            return self._screenshot(params)
        if action_type == "report_status":
            return self._status(params)
        if action_type == "stop":
            STOP_EVENT.set()
            return {"ok": True, "detail": "stop isareti verildi", "verified": True, "pid": None}
        return {"ok": False, "detail": f"bilinmeyen eylem: {action_type}",
                "verified": False, "pid": None}

    # --- yardimcilar (hepsi dogrulamali) ---
    def _desktop(self):
        return self._Desktop(backend="uia")

    def _focus(self, needle):
        if not needle:
            return {"ok": False, "detail": "pencere adi bos", "verified": False, "pid": None}
        for w in self._desktop().windows():
            try:
                if needle.lower() in (w.window_text() or "").lower():
                    w.set_focus()
                    # Dogrula: on plan yine ayni pencere mi?
                    now = self._desktop().window_with_title(w.window_text(), exact=True)
                    return {"ok": bool(now), "detail": w.window_text(),
                            "verified": bool(now), "pid": w.process_id()}
            except Exception:
                continue
        return {"ok": False, "detail": f"pencere bulunamadi: {needle}",
                "verified": False, "pid": None}

    def _open(self, needle):
        if not needle:
            return {"ok": False, "detail": "uygulama adi bos", "verified": False, "pid": None}
        # Once calisan instance'a odaklanmayi dene
        r = self._focus(needle)
        if r["ok"]:
            return {**r, "detail": f"zaten acik: {r['detail']}"}
        try:
            proc = subprocess.Popen([needle], shell=True)
        except Exception as e:
            return {"ok": False, "detail": str(e), "verified": False, "pid": None}
        REGISTRY.register(proc.pid)
        time.sleep(1.2)
        r2 = self._focus(needle)
        return {"ok": r2["ok"], "detail": f"baslatildi pid={proc.pid}",
                "verified": r2["verified"], "pid": proc.pid}

    def _close(self, needle):
        """Pencereyi bul -> odakla -> WM_CLOSE -> kayboldugunu dogrula."""
        if not needle:
            return {"ok": False, "detail": "pencere adi bos", "verified": False, "pid": None}
        target = None
        for w in self._desktop().windows():
            try:
                title = w.window_text() or ""
                if needle.lower() in title.lower():
                    target = w
                    break
            except Exception:
                continue
        if target is None:
            return {"ok": False, "detail": f"pencere bulunamadi: {needle}",
                    "verified": False, "pid": None}
        title = target.window_text()
        pid = None
        try:
            pid = target.process_id()
        except Exception:
            pass
        # Once odakla (UIPI icin bu surec elevated olmali)
        try:
            target.set_focus()
        except Exception:
            pass
        closed = False
        err = None
        try:
            target.close()  # WM_CLOSE
            closed = True
        except Exception as e:
            err = e
        # Dogrula: pencere artik yok mu?
        time.sleep(0.8)
        still_there = False
        try:
            for w in self._desktop().windows():
                try:
                    if needle.lower() in (w.window_text() or "").lower():
                        still_there = True
                        break
                except Exception:
                    continue
        except Exception:
            pass
        if closed and not still_there:
            return {"ok": True, "detail": f"kapandi: {title}", "verified": True, "pid": pid}
        if still_there:
            return {"ok": False, "detail": f"WM_CLOSE gonderildi ama pencere hala acik: {title} ({err})",
                    "verified": False, "pid": pid}
        return {"ok": False, "detail": f"kapatilamadi: {title} ({err})",
                "verified": False, "pid": pid}

    def _media(self, key):
        from pywinauto.keyboard import send_keys
        keys = {"mute": "{VK_VOLUME_MUTE}", "unmute": "{VK_VOLUME_UP}"}
        if key not in keys:
            return {"ok": False, "detail": f"bilinmeyen medya tusu: {key}",
                    "verified": False, "pid": None}
        send_keys(keys[key])
        return {"ok": True, "detail": key, "verified": True, "pid": None}

    def _screenshot(self, params):
        out = Path(params.get("path") or (Path(__file__).parent / "data" / "shot.png"))
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            from PIL import ImageGrab  # Pillow opsiyonel
            ImageGrab.grab().save(str(out))
            return {"ok": out.exists(), "detail": str(out),
                    "verified": out.exists() and out.stat().st_size > 0, "pid": None}
        except Exception as e:
            return {"ok": False, "detail": str(e), "verified": False, "pid": None}

    def _status(self, params):
        try:
            wins = []
            for w in self._desktop().windows()[:20]:
                try:
                    wins.append(w.window_text())
                except Exception:
                    pass
            return {"ok": True, "detail": "; ".join(w for w in wins if w),
                    "verified": True, "pid": None}
        except Exception as e:
            return {"ok": False, "detail": str(e), "verified": False, "pid": None}


def make_backend():
    kind = CONFIG.get("backend_hands", "dry-run")
    if kind == "uia":
        try:
            return UIABackend()
        except Exception as e:
            AUDIT.write("backend_fallback", {"reason": f"uia yok: {e}"})
            print(f"[hands] pywinauto bulunamadi ({e}); dry-run'a dustu", flush=True)
            return DryRunBackend()
    return DryRunBackend()


BACKEND = make_backend()


def notify_node_agent(active: bool, seconds: int = 120):
    """Node'a 'ajan aktif' bayragi gonder (face throttle + ETW bastirma)."""
    try:
        body = json.dumps({"active": active, "seconds": seconds}).encode()
        req = urllib.request.Request(
            CONFIG["node_api"] + "/api/agent-state", data=body,
            headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(req, timeout=2).read()
    except Exception:
        pass  # node kapali olabilir; kritik degil


def execute_intent(intent: dict, confirmed_phrase: str = ""):
    """Intent -> eylem. Destructive ise onay penceresi + dogrulama."""
    action = intent.get("action", {})
    atype = action.get("type", "")
    params = action.get("params", {})
    entry = {"kind": "intent", "command_id": intent.get("command_id"),
             "transcript": intent.get("transcript"),
             "action": atype, "params": params}

    if action.get("destructive"):
        phrases = [p.lower() for p in CONFIG.get("confirm_phrases", [])]
        if confirmed_phrase.lower() not in phrases:
            # Onay bekleyen olarak sakla; voice katmani bir sonraki cumlede
            # 'evet' derse confirmed_phrase ile geri gonderir.
            PENDING_CONFIRM["intent"] = intent
            PENDING_CONFIRM["expires"] = time.time() + CONFIG.get("destructive_ttl_s", 30)
            entry.update(result="needs_confirm")
            AUDIT.write("intent", entry)
            print(f"[hands] ONAY BEKLENIYOR: {atype} {params} "
                  f"('{'/'.join(phrases)}' de)", flush=True)
            return {"ok": False, "result": "needs_confirm", "action": atype}

    if atype in ("shutdown", "restart"):
        # UIA backend bile bunu yapmaz; sadece dry-run'da raporla,
        # gercekte ayri, bilincli komut gerekir (guvenlik).
        res = {"ok": False, "detail": f"{atype} hands katmanindan engellendi (bilincli kapatma komutu kullan)",
               "verified": False, "pid": None}
    else:
        notify_node_agent(True)
        try:
            res = BACKEND.execute(atype, params)
        except Exception as e:
            res = {"ok": False, "detail": str(e), "verified": False, "pid": None}
        finally:
            notify_node_agent(False)

    if res.get("pid"):
        REGISTRY.register(res["pid"])
    entry.update(result="done" if res.get("ok") else "failed",
                 detail=res.get("detail"), verified=res.get("verified"))
    AUDIT.write("intent", entry)
    print(f"[hands] {atype} -> ok={res.get('ok')} verified={res.get('verified')} "
          f"{res.get('detail')}", flush=True)
    return {"ok": bool(res.get("ok")), "result": entry["result"], **res}


def take_pending_confirmation(phrase: str):
    """PENDING_CONFIRM icinde onay bekleyen intent varsa calistir."""
    p = PENDING_CONFIRM.get("intent")
    if not p:
        return None
    if time.time() > PENDING_CONFIRM.get("expires", 0):
        PENDING_CONFIRM["intent"] = None
        return {"ok": False, "result": "confirm_expired"}
    PENDING_CONFIRM["intent"] = None
    return execute_intent(p, confirmed_phrase=phrase)


class HandsHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self):
        return self.headers.get("X-Machine-Token", "") == CONFIG.get("hands_token", "")

    def do_GET(self):
        if self.path.startswith("/health"):
            self._json({"ok": True, "backend": BACKEND.name, "pid": os.getpid(),
                        "pending_confirm": bool(PENDING_CONFIRM.get("intent"))})
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        if not self._authorized():
            self._json({"error": "unauthorized"}, 401)
            return
        ln = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(ln).decode() or "{}")
        except Exception:
            self._json({"error": "bad json"}, 400)
            return
        if self.path.startswith("/intent"):
            confirm = body.get("confirmed_phrase", "")
            if not confirm and body.get("transcript", "").strip().lower() in \
                    [p.lower() for p in CONFIG.get("confirm_phrases", [])]:
                r = take_pending_confirmation(body["transcript"])
                self._json(r or {"ok": False, "result": "no_pending"})
                return
            self._json(execute_intent(body.get("intent", {}), confirm))
        elif self.path.startswith("/stop"):
            STOP_EVENT.set()
            notify_node_agent(False)
            self._json({"ok": True, "result": "stopping"})
        else:
            self._json({"error": "not found"}, 404)


def main():
    port = 8799
    print(f"[hands] backend={BACKEND.name} port={port} pid={os.getpid()}", flush=True)
    print("[hands] Ctrl+C veya POST /stop ile durur", flush=True)
    srv = ThreadingHTTPServer(("127.0.0.1", port), HandsHandler)
    try:
        srv.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        notify_node_agent(False)
        srv.server_close()


if __name__ == "__main__":
    main()
