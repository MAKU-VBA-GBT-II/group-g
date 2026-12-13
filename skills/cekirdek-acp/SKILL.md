---
name: cekirdek-acp
description: "PrimeBee (Grup G) Çekirdek ve Arayüz rolü için resmi Zed ACP v1 standardında 3 ajanlı zincir (Ajan 1 -> Ajan 2 -> Ajan 3), üst sınırlı geri gönderme döngüsü, izin onaylı web arayüzü ve birleşik oturum kaydı yönetir."
---

# Çekirdek ve Arayüz — Zed ACP v1 Orkestrasyonu ve İzin Yönetimi (cekirdek-acp)

## Amaç Cümlesi
Bu skill, PrimeBee (Grup G) çok ajanlı sisteminin çekirdeği olarak, `config.json` üzerinden seçilen Zed ACP v1 uyumlu bir aracı (`vibe-acp`, `npx -y @agentclientprotocol/claude-agent-acp`, `npx -y @agentclientprotocol/codex-acp`, `agy acp`, `gemini --acp`, `copilot --acp` veya `mock`) alt süreç olarak başlatmak, `Ajan 1 -> Ajan 2 -> Ajan 3` zincirini uçtan uca yürütmek, üst sınırlı (`max_red_turu`, varsayılan 2) geri gönderme döngüsünü işletmek, 4 bileşenli web arayüzü üzerinden izin/ilerleme yönetimi sunmak ve tüm araç izlerini `runs/<oturum-id>/session.jsonl` altında birleştirmektir.

## Ne İşe Yarar?
- **Zed ACP v1 İstemcisi (`src/cekirdek.py`):** `initialize` (`protocolVersion: 1`) -> `session/new` -> `session/prompt`, `session/request_permission`, `fs/read_text_file`, `fs/write_text_file` ve `session/update` akışını yönetir; etkileşimli terminal veya web arayüzü geri çağrısıyla (`izin_callback`) izin onayı alır.
- **3 Ajanlı Orkestratör (`src/orkestrator.py`):**
  - Tek kullanıcı görevini alır; Ajan 1 -> Ajan 2 -> Ajan 3 zincirini sırayla Zed ACP üzerinden çalıştırır.
  - Her adımın JSON çıktısını `docs/mesaj-bicimi.md` zarf sözleşmesine göre doğrular.
  - Ajan 2 veya Ajan 3 red zarfı döndürdüğünde gerekçeyi (ve Ajan 3 CPA ihlallerinde ilgili kanalları) aktararak hedef ajanı yeniden çalıştırır.
  - `max_red_turu` (varsayılan `2`) aşıldığında çökmeden kontrollü duruş (`ust_sinir_asildi`) üretir.
  - Tüm adımların olaylarını, araç çağrılarını, izin kararlarını ve ara çıktı yollarını `<REPO>` ile anonimleştirerek `runs/<oturum-id>/session.jsonl` ve `ozet.json` dosyalarına kaydeder.
- **4 Bileşenli Web Arayüzü (`src/arayuz.py`):**
  1. İş girişi ve `config.json` tabanlı Zed ACP araç seçimi
  2. Canlı ilerleme (`Ajan 1 -> Ajan 2 -> Ajan 3`, tur/red sayısı, canlı yanıt akışı)
  3. İzin onay ekranı (canlı `Onayla` / `Reddet` kontrolü)
  4. Son sonuç tablosu ve birleşik oturum kaydı (`runs/<oturum-id>/session.jsonl`) görünümü

## Konfigürasyon (`config.json` / `config.example.json`)
- `aktif_arac`: Varsayılan Zed ACP aracı (`claude`, `vibe`, `codex`, `antigravity`, `gemini`, `copilot`, `mock`)
- `max_red_turu`: Geri gönderme üst sınırı (varsayılan `2`)
- `runs_dizini`: Birleşik oturum kayıtlarının dizini (`runs`)
- `izin_politikasi`: Otomatik onaylanan ve kullanıcı onayı gerektiren araç listesi

## Kullanılan Dosyalar ve Kaynaklar
- `baslat.py` — Tek komutlu çapraz-OS başlatıcı (izole `.venv`, bağımlılık + Playwright Chromium kurulumu, `--sadece-kur`, arayüz açılışı)
- `config.json` & `config.example.json` — Anahtarsız, UTF-8 BOM'suz Zed ACP araçları, izin politikası ve üst sınır ayarları
- `requirements.txt` — Kök Python bağımlılık bildirimi
- `src/cekirdek.py` — Zed ACP v1 istemcisi, `.venv` `PATH` + `PYTHONUTF8=1` aktarımı, yol anonimleştirme ve izin yöneticisi
- `src/orkestrator.py` — 3 ajanlı zincir orkestratörü ve geri gönderme döngüsü
- `src/arayuz.py` — Harici bağımlılıksız 4 bileşenli web arayüzü
- `src/acp_mock_ajan.py` — Yerel Zed ACP v1 test ajanı
- `tests/test_cekirdek.py`, `tests/test_orkestrator.py`, `tests/test_capraz_os.py`, `tests/uctan_uca_sahte_acp.py` — Birim, çapraz-OS ve uçtan uca testler

## Nasıl Çalıştırılır?
* Tek komutla kurulum + 4 bileşenli web arayüzünü başlatmak için (Windows: `python`, macOS/Linux: `python3`):
  > `python baslat.py` *(yalnız kurulum/doğrulama için: `python baslat.py --sadece-kur`)*
* 3 ajanlı zinciri terminalden uçtan uca çalıştırmak için (`.venv` Python yorumlayıcısı ile — Windows: `.venv/Scripts/python.exe`, macOS/Linux: `.venv/bin/python`):
  > `"<.venv Python>" src/orkestrator.py --arac claude --kategori Moda --hedef-cpa-max 80`
* Tekil Zed ACP oturumu testi için (Hafta 1 uyumlu):
  > `"<.venv Python>" src/cekirdek.py --arac claude`
