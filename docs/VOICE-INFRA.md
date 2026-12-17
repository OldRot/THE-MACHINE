# THE MACHINE — Ses Katmanı Altyapısı (indirme yok)

Bu turda **hiçbir şey indirilmedi**. Tüm kod stdlib ile yazıldı; ağır
bağımlılıklar (faster-whisper, pywinauto, sounddevice, openWakeWord)
yalnızca ilgili kod yolu çalışırken tembel yükleniyor ve yoksa net
hata + dry-run/fake geri düşüşü üretiyor.

## Dosyalar

| Dosya | Rol |
|---|---|
| `voice_core.py` | Çekirdek: TR normalizasyon, fuzzy komut eşleme, güven kapısı, self-noise kaydı, JSONL audit |
| `commands.json` | Sesli komut kalıpları (`{arg}` yakalama + `destructive` onay bayrağı) |
| `voice_config.json` | Backend/model/eşik ayarları (token buraya) |
| `machine_voice.py` | Ayrı süreç: STT zinciri + yüz kapısı + hands'e intent gönderme |
| `machine_hands.py` | Ayrı süreç (elevated): UIA executor, her eylemi **geri okuyarak doğrular** |
| `TheMachine-Voice-Baslat.cmd` | Demo başlatıcı (metin girişi) |
| `TheMachine-Hands-Baslat.cmd` | Hands başlatıcı (kendini yönetici yapar) |
| `tests/test_voice_infra.py` | stdlib unittest: eşleme, güven kapısı, onay akışı, self-noise |

## `machine_node.py` entegrasyonu (minimal dokunuş)

1. `AGENT_STATE` + `_agent_active()` + `_agent_pids()` yardımcıları.
2. `GET/POST /api/agent-state` — hands katmanı görev başında `active:true`
   gönderir; node face döngüsünü 30→~12 FPS'e çeker, JPEG'i her 3 karede
   bire indirir.
3. ETW worker: `data/agent_pids.json`'daki PID'ler `self` olarak işaretlenir
   ve ana olay akışına (kurallar tetiklenmesin diye) **eklenmez**.

## Zincir

```
mic ─> wake word ─> VAD ─> faster-whisper-turbo ─> güven kapısı
    ─> commands.json fuzzy ─> yüz kapısı (ADMIN?) ─> hands (UIA, doğrula)
    ─> audit (data/voice_audit.jsonl)
```

Kural: düşük STT güveni → eylem yok, tekrar iste. Destructive komut →
sesli onay ("evet/onayla/eminim") + 30 sn TTL. `shutdown/restart` hands
katmanından **bilerek engellenir**; gerçek kapatma ayrı bilinçli komutta.

## Şimdi dene (indirme yok)

`powershell
python -m unittest discover -s tests -v      # hepsi dry-run, risksiz
python machine_voice.py --demo               # metinle komut yaz
python machine_hands.py                      # 8799'da dinler (dry-run)
python tools/measure_baseline.py --minutes 5 # THE MACHINE calisirken 5 dk temel olcum
`

Canli mod (bu makinede faster-whisper/pywinauto/onnxruntime/numpy kurulu; sounddevice eksik):
`powershell
python machine_voice.py --wav kayit.wav      # mikrofon yok, wav uzerinden STT testi
python machine_voice.py --ptt                # sounddevice kuruluysa Enter-ile-konus
python machine_voice.py                      # sounddevice+VAD ile otomatik dinleme
`
NOT: faster-whisper modeli yerelde yoksa ilk yuklemede indirebilir; bilincli calistirin.

## Sonraki tur (indirmeli) — sadece o zaman

1. `pip install faster-whisper pywinauto sounddevice openwakeword`
2. `voice_config.json`: `"backend_hands": "uia"`, gerçek token
3. İlk ölçüm: projenin kendi telemetrisiyle 5 dk boşta CPU/RAM kaydı al,
   VRAM bütçesini (6 GB: ~1 GB OS/WebView2 rezervi) ona göre kesinleştir.
4. Canlı mikrofon döngüsünü `live_loop()` içindeki TODO noktasına doldur.

## Bilinen sınırlar

- `close_app` adapter'ı TODO (önce focus + WM_CLOSE + doğrulama yazılacak).
- FaceLandmarker CPU delegate ile çalışıyor; bu bilinçli (VRAM'i modele bırakmak için).
- Hands elevated çalışmalı; voice normal seviyede kalıp intent gönderir (UIPI).
