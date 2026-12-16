# THE MACHINE — Yol Haritası

> Local, Person of Interest–inspired observation node for your own computer.
> İlkeler: gerçek ölçüm (simülasyon yok) · localhost-only · kamera görüntüleri cihazdan çıkmaz ·
> yüz şablonu yerel ve git-dışı · her faz kanıtla (sayı + ekran görüntüsü + çalışan sistem) kapanır.

## Mevcut durum (v0.1.0)

- Sistem telemetrisi (psutil): süreçler, dinleyen portlar, bağlantılar, anomali skorlama, SQLite geçmişi.
- MediaPipe yüz algılama: 478 landmark, yaw/pitch/roll, bakış, ifade, blink; MJPEG kamera beslemesi.
- ADMIN yüz kapısı: ilk yüz kayıt (frontal medyan şablon, yaw-düzeltmeli oran imzası),
  diğerleri UNKNOWN; 5 sn oturum toleransı; gece yarısı sıfırlama töreni; God Mode (24s admin penceresi).
- Monochrome MPOV konsolu (exe, pywebview): canlı log, gerçek olay akışı, süreç aksiyon API'si (`/api/action`).
- GitHub repo + site kartı yayında; 4 dakikalık kendi kendini tetikleme zinciri aktif.

Bilinen sınırlar: telemetri user-mode (ETW/sürücü yok); yüz eşleşmesi landmark-oranına dayalı
ve pozlara kısmen duyarlı; exe 432 MB.

---

## Faz 1 — K0: ETW kernel sensörleri (admin) · hedef v0.2

İskelet hazır (`_etw_worker`, admin kapısı, `/api/state.etw`). Yapılacaklar:

1. **Yükseltilmiş başlatma yolu** — `machine_app.py`'ye "admin gerektiriyorsa UAC ile yeniden
   başlat" seçeneği; ya da ayrı `serve-admin` komutu. Admin yoksa mevcut zarif düşüş korunur.
2. **Oturum yönetimi sağlamlaştırma** — `THEMACHINE-K0` logman oturumu: restart'ta eski oturumu
   kapatma (var), çökme sonrası yetim oturum temizliği, tracerpt ölürse artan backoff ile yeniden başlatma.
3. **tracerpt ayrıştırması** — ProcessStart/Stop, ThreadStart/Stop, ImageLoad/Unload satırlarından
   pid/ppid/exe/dll yollarını alan bazında çıkarma (şu an başlık + satır özeti).
4. **Skorlamaya bağlama** — ETW olaylarını `score_events` hattına kaynak yap: şüpheli imaj yolu,
   ofis programından doğan süreç zinciri, beklenmedik DLL yükleri → ana olay akışına `etw_*` türleriyle.
5. **Doğrulama kriteri:** Yükseltilmiş çalıştırma → yeni süreç başlat → `/api/state.etw` içinde
   `available=true`, `count` artıyor, ProcessStart satırı alanlarıyla görünüyor. Adminsiz ABD'de
   reason mesajı + sistemin geri kalanı aksamadan çalışmaya devam.

Risk: tracerpt metin çıktısı sürümler arası değişken; Windows güncellemesinde format kayarsa
ayrıştırıcı kırılır — bu yüzden alan çıkarımı gevşek (regex) tutulacak, ham satır yedekte duracak.

## Faz 2 — Aksiyon katmanı (operasyon) · hedef v0.2

1. **Konsol düğmeleri:** pid'li log satırlarında [Askıya Al] [Sürdür] [Sonlandır] — yanlışlıkla
   öldürmeye karşı onay adımı.
2. **API genişletme:** `suspend/resume/terminate/kill` mevcut; öncelik ayarı ekle. Bağlantı kesme
   admin+WFP ister — dürüst kapsam: süreç aksiyonlarıyla sınırlı, gerekçe logda.
3. **Audit kaydı:** her aksiyon (kim/zaman/pid/aksiyon/sonuç) SQLite'a; geri alınabilir askılar listesi.
4. **Doğrulama:** test sürecini konsoldan askıya al → CPU 0; sürdür → devam; sonlandır → süreç yok;
   audit tablosunda üç kayıt.

## Faz 3 — Yüz tanıma v2 · hedef v0.3

1. **Çok-pozlu şablon:** frontal (mevcut) + sol/sağ üç çeyrek poz şablonları; eşleşme = en küçük mesafe.
2. **Eşik kalibrasyonu:** dist histogramı `/api/face` debug alanına; sabit 0.15 yerine ölçüme dayalı ayar.
3. **Canlılık (liveness):** fotoğraf baskısına karşı blink + mikro baş hareketi şartı (blendshape hazır).
4. **UNKNOWN olayı:** zaman/dist/yaw kaydı — görüntü saklanmadan (gizlilik ilkesi korunur).
5. **Doğrulama:** Rot farklı açılarda 10/10 ADMIN; ekrandan fotoğraf UNKNOWN/kilit; ikinci kişi UNKNOWN.

## Faz 4 — Relevance motoru v2 · hedef v0.3

1. **`rules.json`** — düzenlenebilir kurallar: saat aralığı × rol × olay türü × tekrar sayısı → sınıf.
2. **Korelasyon penceresi:** son 60 sn anomali + yüz durumu → dosya sınıfı otomatik
   (PRESENT → RELEVANT → FLAGGED yükseltmeleri loglanır).
3. **Gece vardiyası:** 00:00–06:00 arası UNKNOWN yüz = RELEVANT alarm.
4. **Doğrulama:** her kural için tetikleme senaryosu + log satırı kanıtı.

## Faz 5 — K1: Kernel sürücü (KMDF) · hedef v0.5

> **Karar noktası:** Test-signing Secure Boot/HVCI ayarlarını değiştirir — cihazın genel güvenlik
> seviyesini düşürür. Bu faz ROT ONAYI olmadan başlamaz.

1. **Önkoşullar:** Visual Studio 2022 + WDK kurulumu; test-signing modu; geliştirme makinesi yedeği.
2. **İskelet:** KMDF sürücü + device interface + IOCTL olay kuyruğu (ring buffer).
3. **Callback'ler:** process/thread/image-load notify rutinleri → kuyruğa olay → node okur.
4. **Öz koruma:** `ObRegisterCallbacks` ile kendi sürecine handle kısıtlama.
5. **İmzalama yolu:** dev test-signing; dağıtım için EV/attestation notu.
6. **Doğrulama:** sürücü yüklü → kernel olayları node'a akar; WinDbg/DbgView çapraz kontrol;
   sürücü hatasında BSOD olmadan kullanıcı moduna düşüş (fail-safe disabling).
7. **Riskler:** BSOD, antivirüs çakışması, imzasız sürücü dağıtım yasağı (cihazda test-signing şart).

## Faz 6 — K2: Tam hâkimiyet genişletmesi · hedef v0.9

1. **Minifilter:** dosya oluşturma/silme olayları (şüpheli dizinler öncelikli).
2. **WFP callout:** ağ bağlantı kararları (izin/red logu; kesme yalnızca admin + açık onayla).
3. Her bileşen ayrı sürüm + ayrı doğrulama ile; çekirdek bütünlüğü bozulmadan.

## Faz 7 — Ürünleştirme · hedef v1.0

1. Exe boyutu: 432 MB → hedef <200 MB (mediapipe toplama trimi, gereksiz dosyalar).
2. İkon, kurulum kolaylığı, ilk açılışta model indirme sihirbazı.
3. Sürüm disiplini: her faz = minor sürüm + GitHub release + site kartı güncellemesi.
4. v1.0 kriterleri: K0+K1 canlı telemetri, aksiyon katmanı, çok-pozlu yüz tanıma, relevance v2.

---

## Sıralama ve bağımlılıklar

```
Faz 1 (ETW) ──► Faz 2 (aksiyon) ──► Faz 7 (ürün)
Faz 3 (yüz v2) ──► Faz 4 (relevance v2) ──► Faz 7
Faz 5 (sürücü) ──► Faz 6 (K2) ──► Faz 7
```

Tahmini efor (oturum): Faz 1 ~1, Faz 2 ~1, Faz 3 ~1–2, Faz 4 ~1, Faz 5 ~3–5, Faz 6 ~2–3, Faz 7 ~1.
Her faz: kod + canlı doğrulama + repo push + site notu ile kapanır; kanıtsız faz "bitti" sayılmaz.
