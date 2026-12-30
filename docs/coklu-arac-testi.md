# Çoklu Zed ACP Aracı Doğrulama ve Karşılaştırma Raporu

**Şirket:** PrimeBee — Grup G (Dijital Pazarlama)  
**Kapsam:** [Duyuru 14 §1](https://github.com/MAKU-VBA-GBT-II/ders/blob/main/Duyuru-14_2026-12-10.md) — Aynı uçtan uca işin en az 2 farklı Zed ACP aracıyla (en az biri final demo araçlarından biri olmak üzere) baştan sona doğrulanması  
**İlgili Issue:** [#99](https://github.com/MAKU-VBA-GBT-II/group-g/issues/99)  
**Test Ortamı:** Windows 11 · Python 3.13.7 (`.venv` via `baslat.py`) · `PYTHONUTF8=1`

---

## 1. Test Edilen Zed ACP Araçları

| # | `config.json` Anahtarı | Araç / Sunucu Bilgisi (`initialize`) | Resmî Zed ACP Komutu | Demo Aracı mı? |
|---:|---|---|---|---|
| 1 | `antigravity` | `Antigravity ACP Server` (`v1.5.21`, protokol `v1`) | `agy acp` | Hayır (Grup geliştirme aracı) |
| 2 | `claude` | `@agentclientprotocol/claude-agent-acp` / `Claude Agent` (`v0.117.1`, protokol `v1`) | `npx -y @agentclientprotocol/claude-agent-acp` | **Evet (Duyuru 14 zorunlu 3 demo aracından biri)** |

> `config.json` ve `config.example.json` dosyalarında üç resmî demo aracı (`vibe-acp`, `npx -y @agentclientprotocol/claude-agent-acp`, `npx -y @agentclientprotocol/codex-acp`) UTF-8 BOM'suz ve anahtarsız olarak hazır tanımlıdır; kod veya JSON düzenlemeden arayüzden ya da `--arac` parametresiyle seçilebilir.

---

## 2. Arşiv (8–13 Aralık 2026): Aynı İş Parametreleriyle İki Araç Karşılaştırması

> **Not:** Aşağıdaki tablo, Duyuru 14 kapsamında 8–13 Aralık 2026 tarihlerinde `antigravity` ve `claude` araçlarının birebir aynı eski senaryo üzerinde karşılaştırıldığı **arşiv kaydıdır**. Final sürümde CPA/bütçe ve reklam kanalı akışı kaldırılıp yerli üretici kataloğu + SerpApi Google Trends ürün öneri akışına geçilmiş (#131, #135, #136, #137, #138), yeni akış `claude-agent-acp` ile [`runs/run-20261229-201449-a65be1/`](../runs/run-20261229-201449-a65be1/) (ve 28 Aralık [`runs/run-20261228-171000-8ec93f/`](../runs/run-20261228-171000-8ec93f/)) koşularında canlı doğrulanmıştır (yerli üretici katalogları + SerpApi Google Trends, 3/3 bağımsız denetim `gecti`).

Her iki araçla da (arşiv senaryosunda) **birebir aynı iki uçtan uca senaryo** çalıştırılmıştır:
- **Ortak iş tanımı:** `"Moda kategorisi için güncel rakip/trend verilerini topla, maksimum 80 TL CPA hedefiyle yeni kampanya önerileri oluştur ve denetle."` (`kategori=Moda`, `hedef_bolge=TR-Marmara`, `toplam_butce=10000.00 TL`, `hedef_cpa_max=80.00 TL`, `limit=3`).
- **Senaryo A (Doğrudan Onay — `kampanya_sayisi=2`):** `Ajan 1 → Ajan 2 → Ajan 3 [ONAY]`, 0 red.
- **Senaryo B (Geri Gönderme Döngüsü — `kampanya_sayisi=3`):** `Ajan 1 → Ajan 2 → Ajan 3 [RED: Google Ads 123.46 TL > 80.00 TL] → Ajan 2 [Google Ads hariç] → Ajan 3 [ONAY]`, `red_turu: 1/2`.

### Senaryo A — Başarılı Uçtan Uca Zincir (`kampanya_sayisi=2`, 0 red)

| Metrik | Araç 1: `antigravity` (`agy acp`) | Araç 2: `claude` (`claude-agent-acp`) |
|---|---|---|
| **Oturum kaydı** | [`runs/run-20261208-090956-8e4201/session.jsonl`](../runs/run-20261208-090956-8e4201/session.jsonl) | [`runs/run-20261213-121908-c7bdd9/session.jsonl`](../runs/run-20261213-121908-c7bdd9/session.jsonl) |
| **Özet / Son Çıktı** | [`ozet.json`](../runs/run-20261208-090956-8e4201/ozet.json) · [`son-cikti.json`](../runs/run-20261208-090956-8e4201/son-cikti.json) | [`ozet.json`](../runs/run-20261213-121908-c7bdd9/ozet.json) · [`son-cikti.json`](../runs/run-20261213-121908-c7bdd9/son-cikti.json) |
| **Nihai durum** | `onay` (`2/2` kampanya) | `onay` (`2/2` kampanya) |
| **Adım / Red turu** | `3 adım` / `0 red` | `3 adım` / `0 red` |
| **Toplam süre** | `129.4 sn` (~2 dk 9 sn) | `78.7 sn` (~1 dk 19 sn) |
| **Toplam JSONL olayı / Araç çağrısı (`tool_call`)** | `157 olay` / `17 tool_call` | `133 olay` / `6 tool_call` |
| **Onaylanan kampanyalar** | `CMP-OPT-01` (E-posta, `11.01 TL`), `CMP-OPT-02` (SEO, `29.76 TL`) | `CMP-OPT-01` (E-posta, `11.01 TL`), `CMP-OPT-02` (SEO, `29.76 TL`) |

### Senaryo B — Geri Gönderme Döngüsü (`kampanya_sayisi=3`, `red_turu: 1/2`)

| Metrik | Araç 1: `antigravity` (`agy acp`) | Araç 2: `claude` (`claude-agent-acp`) |
|---|---|---|
| **Oturum kaydı** | [`runs/run-20261208-091234-7f19e1/session.jsonl`](../runs/run-20261208-091234-7f19e1/session.jsonl) | [`runs/run-20261213-122027-957d98/session.jsonl`](../runs/run-20261213-122027-957d98/session.jsonl) |
| **Red zarfı / Özet / Son Çıktı** | [`tur3-ajan3-red.json`](../runs/run-20261208-091234-7f19e1/tur3-ajan3-red.json) · [`ozet.json`](../runs/run-20261208-091234-7f19e1/ozet.json) | [`tur3-ajan3-red.json`](../runs/run-20261213-122027-957d98/tur3-ajan3-red.json) · [`ozet.json`](../runs/run-20261213-122027-957d98/ozet.json) |
| **Nihai durum** | `onay` (`2/2` kampanya) | `onay` (`2/2` kampanya) |
| **Adım / Red turu** | `5 adım` / `1 red` (`Google Ads` `123.46 > 80.00`) | `5 adım` / `1 red` (`Google Ads` `123.46 > 80.00`) |
| **Toplam süre** | `240.6 sn` (~4 dk 1 sn) | `111.9 sn` (~1 dk 52 sn) |
| **Toplam JSONL olayı / Araç çağrısı (`tool_call`)** | `253 olay` / `27 tool_call` | `209 olay` / `9 tool_call` |
| **Hariç tutulan kanal → Nihai sonuç** | `Google Ads` → `E-posta (11.01 TL)` + `SEO (29.76 TL)` | `Google Ads` → `E-posta (11.01 TL)` + `SEO (29.76 TL)` |

---

## 3. Gözlemlenen Farklar ve Yakalanıp Düzeltilen Sorunlar

1. **Süre ve araç çağrısı farkı:**
   - `claude-agent-acp` her iki senaryoda da yaklaşık **1.6x – 2.1x daha hızlı** tamamlandı (`78.7 sn` vs `129.4 sn`; `111.9 sn` vs `240.6 sn`) ve daha az ek araç çağrısı (`6–9 tool_call`) ile doğrudan verilen `.venv` Python komutunu çalıştırdı.
   - `antigravity` (`agy acp`), komutu çalıştırmadan önce skill ve veri dosyalarını daha ayrıntılı okuduğu için daha fazla `tool_call` (`17–27`) üretti.
   - İki araçta da nihai sözleşme çıktıları (`son-cikti.json`, `tur3-ajan3-red.json`) ve CPA hesaplamaları birebir aynı sonuçlara (`E-posta: 11.01 TL`, `SEO: 29.76 TL`, `Google Ads red: 123.46 TL`) yakınsadı; yalnızca canlı Google Trends terimleri tarihe göre değişti (`8 Aralık: kasimpasa-sk / aek`, `13 Aralık: kocaelispor / elazigspor`).
2. **Çapraz-araç testinde yakalanan ve düzeltilen gerçek hata (MSYS2 / Git Bash yol sızıntısı):**
   - `claude-agent-acp`, Windows üzerinde kabuk komutlarını Git Bash / MSYS2 üzerinden çalıştırdığı için araç çağrısı yüküne (`rawInput.command` ve `title`) depo yolunu `/c/Users/...` biçiminde yazdı.
   - İlk denemenin temizlik taramasında bu MSYS2 yol biçiminin `src/cekirdek.py` içindeki anonimleştirme filtresinden kaçtığı tespit edildi.
   - **Çözüm:** `src/cekirdek.py` içindeki `_kok_varyantlari` ve `_MUTLAK_KULLANICI_DIZINI_DESENLERI` yapıları MSYS2 (`/c/...`) ve WSL (`/mnt/c/...`) sürücü yollarını `<REPO>` / `<USER_HOME>` olarak maskeleyecek şekilde güncellendi, `tests/test_cekirdek.py` içine regresyon testi eklendi (`test_msys2_ve_wsl_surucu_yollari_anonimize_edilir`) ve Claude Code oturumları sıfırdan yeniden çalıştırılarak temiz loglar üretildi (loglara elle müdahale edilmedi).
3. **Orkestratör Python yorumlayıcı tutarlılığı:**
   - `src/orkestrator.py` içindeki Ajan 1, Ajan 2 ve Ajan 3 prompt komutlarının tamamı sabit `"python"` yerine `.venv` yorumlayıcısını (`sys.executable`) kullanacak şekilde eşitlendi; Windows'ta `shlex.split` uyumu için `src/acp_mock_ajan.py` güncellendi ve `tests/test_capraz_os.py` içine regresyon testi eklendi.
4. **Sözleşme ve içerik gözlemi (Claude Code özetlerinden):**
   - Claude Code ajanları, `Moda` kategorisinde o an canlı Google Trends verisi bulunmadığında `src/ajan1_toplayici.py`'nin yedek olarak `Spor` kategorisine geçtiğini ve `CMP-OPT-02` TF-IDF benzerlik skorunun `0.00` çıktığını Türkçe özetlerinde açıkça raporladı. Zincir sözleşmeye uygun biçimde `onay` ile tamamlandı; bu gözlem demo sırasında canlı anlatım için de not edildi.

---

## 4. Tekrar Çalıştırma Komutları (Güncel Akış)

```bash
# 1. Tek komutlu kurulum doğrulaması (macOS/Linux: python3 baslat.py --sadece-kur)
python baslat.py --sadece-kur

# 2. Web arayüzünü başlatma (önerilen)
python baslat.py

# 3. Komut satırından Claude Code (Zed ACP) ile güncel 3 ajanlı ürün öneri zinciri
#    (Windows: .venv/Scripts/python.exe · macOS/Linux: .venv/bin/python)
"<.venv Python>" src/orkestrator.py --arac claude --kategori Moda --hedef-bolge TR-Marmara --fiyat-min 150 --fiyat-max 1500 --oneri-sayisi 3 --otomatik-onay

# 4. API anahtarı / abonelik olmadan yerel sahte ACP ile hızlı doğrulama
"<.venv Python>" tests/uctan_uca_sahte_acp.py
```
