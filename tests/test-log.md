# Kampanya Veri Kalitesi Test Sonuç Günlüğü (test-log.md)

**Şirket:** PrimeBee - Grup G (Dijital Pazarlama)  
**Referans:** `tests/test-cases.md`, `docs/veri-sozlugu.md`  
**Sorumlu (Görev 2 DQ):** Tuana GÜRKAN  
**İlgili Issue:** [#44 (G2-test)](https://github.com/MAKU-VBA-GBT-II/group-g/issues/44)  

---

## Issue #121 — Yerli Perakendeci Akışı, Bağımsız Denetim ve Final Yeniden Testi — 2026-12-23

**Sorumlu:** Dilara Başer (Çekirdek & PM)  
**İlgili Issue'lar:** [#118](https://github.com/MAKU-VBA-GBT-II/group-g/issues/118), [#119](https://github.com/MAKU-VBA-GBT-II/group-g/issues/119), [#120](https://github.com/MAKU-VBA-GBT-II/group-g/issues/120), [#121](https://github.com/MAKU-VBA-GBT-II/group-g/issues/121)  
**Dal:** `feat/cekirdek-ajan3-hamveri-ve-final-test` (PR #123, #124, #125, #126, #127, #128 birleşimleri + Ajan 3 `--ajan1` / `--sirket` orkestratör bağlantısı)

| Kontrol | Beklenen Sonuç | Gerçekleşen Sonuç | Durum |
|---|---|---|---|
| Sıfırdan temiz klon & kurulum | Boş klasörde `python baslat.py --sadece-kur` `config.json`, `.venv/`, bağımlılıklar ve Playwright Chromium'u hatasız kurmalı. | Windows 11 · Python 3.13.7 ortamında sıfırdan boş klasöre klonlandı; `config.json` otomatik oluştu, `.venv`, `pandas 3.1.2`, `matplotlib 3.11.2`, `playwright 1.66.1` ve Chromium (v1260) hatasız kuruldu. | **Geçti** |
| Temiz klon birim testleri | Tüm birim testleri (Ajan 1 perakende, Ajan 2, Ajan 3 bağımsız denetim, Çekirdek/Arayüz güvenliği ve orkestratör) geçmeli. | `.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"` → **132/132 test OK** (`29.68 sn`). | **Geçti** |
| Temiz klon sahte ACP zinciri | Perakende modunda Ajan 1 → Ajan 2 → Ajan 3 (4/4 bağımsız denetim + geri gönderme + üst sınır) 4/4 geçmeli. | `.venv\Scripts\python.exe tests/uctan_uca_sahte_acp.py` → **4/4 senaryo OK** (`basarili_zincir`, `ajan3_red_ajan2_yeniden`, `ajan2_red_ajan1_yeniden`, `ust_sinir_kontrollu_durus`). | **Geçti** |
| Canlı 3 ajanlı Zed ACP (perakende akışı) | `Claude Code` (`claude-agent-acp`) ile `A101`, `150–1500 TL`, `hedef_cpa_max=80`, `kampanya_sayisi=3` gerçek akışı tamamlanmalı; Ajan 3 `--ajan1` + `--sirket` bağımsız denetimi çalışmalı. | `runs/run-20261222-211533-362c7e/` (`Claude Agent v0.119.2`, protokol `v1`, 205 JSONL olayı): Ajan 1 canlı FLO/Koton verisinden 3 yerli marka ürünü topladı (18 alakasız/spor/lüks trend elendi); Ajan 3 Tur 3'te `Google Ads` (`123.46 > 80.00 TL`) reddi verdi; Tur 4–5'te **Polaris Kışlık Bot** (`E-posta`, `11.01 TL`, benzerlik `0.68`) ve **Kinetix Polar Üst** (`SEO`, `29.76 TL`, benzerlik `0.66`) **4/4 bağımsız denetimle** (`cpa_tavani`, `segment_uyumu`, `ham_veri_sirket_csv`, `ham_veri_ajan1` = `gecti`) `onay` aldı. | **Geçti** |
| Oturum kaydı hijyen denetimi | `runs/run-20261222-211533-362c7e/` içinde BOM, API anahtarı veya kullanıcı/makine yolu bulunmamalı. | 8 dosyanın tamamında 0 BOM, 0 anahtar, 0 sabit kullanıcı yolu doğrulandı. | **Geçti** |

**Not:** Canlı oturumda Google Trends Türkiye'de o gün giyim/ayakkabı yükselişi bulunmadığından Ajan 1 kayıtları dürüstçe `trend_kanit: "mevsimsel"` olarak işaretlendi; Ajan 2 ve Ajan 3 de özetlerinde bu sınırlandırmayı açıkça raporladı.

---

## İnşa Haftası 3 — Ajan 3 Çapraz-OS Uyumluluğu — 2026-12-12

**Sorumlu:** Nuri Enes Seyhan
**İlgili Issue:** [#102](https://github.com/MAKU-VBA-GBT-II/group-g/issues/102)
**Dal:** `fix/ajan3-cross-os-ci`

| Kontrol | Beklenen Sonuç | Gerçekleşen Sonuç | Durum |
|---|---|---|---|
| Kök paket manifesti | Ajan 3 ve depo için kullanılan Python paketleri `requirements.txt` içinde olmalı. | `pandas`, `matplotlib`, `numpy`, `scikit-learn`, `statsmodels` kök manifestinde tanımlandı. | Geçti |
| .venv ve göreli yollar | Ajan 3 betikleri `.venv` Python'u, `encoding="utf-8"` ve depo kökü göreli yollarıyla çalışmalı. | Betikler `Path` ve UTF-8 kullanıyor; göreli girdiler/çıktılar depo köküne göre çözülüyor. | Geçti |
| GitHub Actions | `ubuntu-latest`, `macos-latest`, `windows-latest` üzerinde birim testleri geçmeli. | PR #106'daki 3-OS matrix kontrollerinin üçü de geçti. | Geçti |
| OS hijyeni | Ajan 3 betik ve skill'lerinde sabit kullanıcı yolu veya tek OS'e özgü komut bulunmamalı. | Ajan 3 dosyaları platform-bağımsız `Path` kullanıyor; skill örnekleri `.venv` yorumlayıcısı gösteriyor. | Geçti |
| Ajan 3 testleri | Kırmızı/onay, NaN/Infinity, geçersiz kod ve göreli CLI yolları kapsanmalı. | Windows üzerinde `.venv` Python'u ile odaklı 7 test ve tam 48 test geçti. | Geçti |

**Yerel kanıt:** 2026-12-12, Windows, `.venv` Python 3.14; odaklı Ajan 3 suite 7/7 geçti, tam suite 48/48 geçti.
**GitHub Actions güncellemesi:** PR #106 main'e birleştirildi; `ubuntu-latest`, `macos-latest`, `windows-latest` kontrollerinin üçü de geçti.
**Temiz klasör / canlı Zed ACP koşusu:** Temiz klon ve kurulum sonucu aşağıdaki Duyuru 14 kaydında belgelenmiştir; canlı ACP zinciri kimlik doğrulama nedeniyle tamamlanamamıştır.

---

## Duyuru 14 — Temiz Klasör / Gerçek Zed ACP Provası — 2026-12-13

**Sorumlu:** Nuri Enes Seyhan
**İlgili Issue:** [#102](https://github.com/MAKU-VBA-GBT-II/group-g/issues/102)
**Ayrı Kanıt Dalı:** `fix/ajan3-temiz-klasor-prova`

| Kontrol | Sonuç |
|---|---|
| OS / Python | Windows 11 / Python 3.14.0 |
| Temiz klon | `109ddd2` üzerinde sıfırdan yeni ve ayrı bir klasöre klonlandı. |
| Kurulum komutu | `python baslat.py --sadece-kur`; ilk çalıştırma `.venv`, bağımlılıklar ve Playwright Chromium'u kurdu. İkinci çalıştırma kurulumun güncel olduğunu doğrulayıp atladı. |
| Tam testler | `.venv/Scripts/python.exe -m unittest discover -s tests -p "test_*.py" -v` -> 74 test geçti. |
| Gerçek Claude Zed ACP | Claude adaptörü bağlandı (`Claude Agent v0.117.1`, protokol v1), ancak canlı oturum `Authentication required` döndüğü için uçtan uca zincir tamamlanmadı. Oturum kaydı: `runs/run-20261213-125437-b69d94/session.jsonl` (yerel temiz klon kaydı; auth hatası nedeniyle repoya eklenmedi). |
| Gerçek Codex Zed ACP | Codex adaptörü bağlandı (`Codex v2.14.1`, protokol v1), ancak yerel Codex oturumu bulunmadığı için 3 denemede `Authentication required` döndü. Oturum kaydı: `runs/run-20261213-125613-95fedd/session.jsonl` (yerel temiz klon kaydı; auth hatası nedeniyle repoya eklenmedi). |
| Kalan eksik | Gerçek bir Zed ACP zincirinin başarılı tamamlanması için Claude veya Codex hesabında yerel oturum açılması ve prova tekrarlanması gerekir. |

**Durum:** Temiz kurulum ve testler geçti; gerçek uçtan uca Zed ACP prova erişim kimlik doğrulaması nedeniyle eksik kaldı. Bu kayıt başarı olarak sunulmuyor.

### PR #106 main'e birleştikten sonra tekrar — 2026-12-14

| Kontrol | Sonuç |
|---|---|
| Güncel main | `41f2597` (`#106` merge commit'i), yeni `group-g-clean-102-main` klasörüne sıfırdan klonlandı. |
| Kurulum | `python baslat.py --sadece-kur` tamamlandı; Python 3.14.0, pandas 3.1.2 ve Playwright Chromium kuruldu. |
| Tam testler | `.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v` -> 75 test geçti. |
| Uygulama açılışı | `python baslat.py --tarayici-acma` ile arayüz başlatıldı; `http://127.0.0.1:8765` HTTP 200 döndürdü. |
| GitHub Copilot ACP | PR #108 henüz main'e birleştirilmedi; temiz klonda `copilot` komutu bulunmadığından gerçek Copilot ACP koşusu bu provada denenemedi. PR #108 main'e alındıktan sonra Copilot ile tekrar denenmeli. |
| Gerçek ACP | Claude/Codex komutları `npx` ile hazır, ancak Claude/Codex oturumları bulunmadığından başarılı gerçek ajan koşusu hâlâ bekliyor. |

## Hafta 6 Tam Test Koşumu — 2026-11-02 (Görev 2)

Görev 2 mini ürününün `main` dalındaki tüm bileşenleri (`data/kampanya-simulasyon-g2.csv`, `src/simulasyon.py`, `src/analiz_g2.py`, `src/grafik_uret.py`) üzerinde `tests/test-cases.md` dosyasındaki 8 kabul senaryosu bağımsız olarak koşulmuş ve doğrulanmıştır.

| No | Senaryo | Test Tarihi | Test Eden | Beklenen Sonuç | Gerçekleşen Sonuç | Durum | İlgili Issue / Not |
|---:|---|---|---|---|---|---|---|
| **TC-1** | Dosya Varlığı ve Erişilebilirlik | 2026-11-02 | Tuana Gürkan (DQ) | `data/kampanya-simulasyon-g2.csv` mevcut, okunabilir ve UTF-8 olmalı. | Dosya mevcut, 261 satır (1 başlık + 260 veri), UTF-8 kodlama hatasız okundu. | **Geçti** | PR #49 |
| **TC-2** | Varsayılan Boyut ve Satır Sayısı | 2026-11-02 | Tuana Gürkan (DQ) | Tam olarak 260 veri satırı ($52 \times 5$). | Başlık hariç tam 260 satır doğrulandı. Eksik/fazla satır yok. | **Geçti** | PR #49 |
| **TC-3** | Sütun Adları, Sırası ve Veri Tipleri | 2026-11-02 | Tuana Gürkan (DQ) | Şemadaki 8 sütun sırayla bulunmalı; boş hücre (NaN/NULL) olmamalı. | 8 sütun tam eşleşti (`kampanya_id`, `tarih`, `kanal`, `gosterim`, `tiklama`, `donusum`, `harcama_tl`, `gelir_tl`). Boş hücre sayısı 0. | **Geçti** | PR #49 |
| **TC-4** | Değer Aralıkları, Mantıksal Kurallar ve Biçim | 2026-11-02 | Tuana Gürkan (DQ) | $donusum \le tiklama \le gosterim$, harcama > 0, 2 ondalıklı para formatı ve Pazartesi tarihleri. | 260 satırın tamamında kural ihlali 0; tüm tutarlar tam 2 ondalıklı; tarihler 52 Pazartesi ile uyumlu. | **Geçti** | `src/analiz_g2.py` |
| **TC-5** | Kanal Kategori Değerleri ve Dağılım Eşitliği | 2026-11-02 | Tuana Gürkan (DQ) | 5 kanalın her biri için tam 52 kayıt bulunmalı. | Google Ads (52), Meta Ads (52), TikTok Ads (52), E-posta (52), SEO (52). Beklenmeyen kategori yok. | **Geçti** | PR #49 |
| **TC-6** | Parametre Davranışı (Dinamik Satır Üretimi) | 2026-11-02 | Tuana Gürkan (DQ) | Farklı parametrelerde satır sayısı dinamik üretilmeli (10x3=30 satır, 26x5=130 satır). | a) `--hafta_sayisi 10 --kampanya_sayisi 3` -> tam 30 satır üretildi.<br>b) `--hafta_sayisi 26 --kampanya_sayisi 5` -> tam 130 satır üretildi. | **Geçti** | `src/simulasyon.py` |
| **TC-7** | Sabit Tohum Determinizmi (Tekrarlanabilirlik) | 2026-11-02 | Tuana Gürkan (DQ) | Sabit `tohum=42` ile üretilen iki CSV dosyasının hash'leri birebir aynı olmalı. | İki bağımsız üretim sonucunda SHA-256 hash'i (`10459cdf5428...`) bayt seviyesinde tam eşleşti. | **Geçti** | `src/simulasyon.py` |
| **TC-8** | Hata Yönetimi ve Parametre Doğrulama (Sınır Testi) | 2026-11-02 | Tuana Gürkan (DQ) | Geçersiz parametrelerde (negatif tohum, 0 hafta, Pazartesi olmayan tarih) açıklayıcı ValueError verilmeli. | `--tohum -5` -> ValueError (tohum sıfır veya daha büyük olmalıdır)<br>`--hafta_sayisi 0` -> ValueError (hafta_sayisi 1 ile 104 arasında olmalıdır)<br>`--baslangic_tarihi 2025-10-07` -> ValueError (baslangic_tarihi bir Pazartesi olmalıdır). | **Geçti** | `src/simulasyon.py` |

---

## Issue #53 Kanal Seçimi Regresyon Koşumu — 2026-11-03 (BE)

| Kontrol | Girdi | Gerçekleşen Sonuç | Durum |
|---|---|---|---|
| Belirli kanalların seçimi | `--hafta_sayisi 2 --kanallar "E-posta" SEO` | 4 satır üretildi; yalnızca `E-posta` ve `SEO` çıktı, her hafta kanal sırası korundu. | **Geçti** |
| Eski adet parametresi | `--hafta_sayisi 2 --kampanya_sayisi 2` | 4 satır üretildi; eski kullanım ilk iki kanalı üretmeye devam etti. | **Geçti** |
| Kanal adedi uyumsuzluğu | `--kampanya_sayisi 1 --kanallar "E-posta" SEO` | Açıklayıcı `ValueError` ile reddedildi. | **Geçti** |
| Varsayılan veri geriye uyumluluğu | Varsayılan tohum ve parametrelerle iki üretim | 260 satır ve mevcut varsayılan CSV ile aynı SHA-256 üretildi. | **Geçti** |

İlgili hata kaydı: [#53](https://github.com/MAKU-VBA-GBT-II/group-g/issues/53). Testler `fix/channel-selection` dalındaki değişiklik üzerinde çalıştırılmıştır.

---

## Junior Ön İnceleme — 2026-11-03 (Görev 2)

| Kontrol | Girdi | Gerçekleşen Sonuç | Durum / Not |
|---|---|---|---|
| Teslim edilen CSV | `data/kampanya-simulasyon-g2.csv` | 260 veri satırı, sözlükle aynı 8 sütun; 5 kanalın her birinde 52 satır. Çalışma dosyasının git'teki içerikle aynı olduğu doğrulandı. | **Geçti** |
| Varsayılan simülasyon | `tohum=42`, `hafta_sayisi=52`, `kampanya_sayisi=5`, `baslangic_tarihi=2025-10-06` | Geçici çıktı dosyasında 260 satır üretildi ve betik içi doğrulamadan geçti. | **Geçti** |
| Alternatif parametreler | `tohum=7`, `hafta_sayisi=10`, `kampanya_sayisi=3`, `baslangic_tarihi=2026-11-02` | Geçici çıktı dosyasında 30 satır üretildi; başlangıç tarihi Pazartesi olarak kabul edildi. Üç kampanya sayısı ilk üç sabit kanalı üretti. | **Geçti; kanal seçimi kısıtı [#53](https://github.com/MAKU-VBA-GBT-II/group-g/issues/53) kapsamında açık.** |
| Tekrarlanabilirlik | Aynı alternatif parametrelerle iki üretim; ardından `tohum=123` | Aynı tohumlu dosyaların SHA-256 değerleri eşleşti; farklı tohumlu dosyanın hash'i farklı çıktı. | **Geçti** |

Deneme çıktıları sistem geçici dizininde tutuldu; depo içindeki varsayılan G2 CSV'sine yazılmadı.

---

## Hafta 6 Test Turunda Tespit Edilen Hatalar ve Açılan Issue'lar

Hafta 6 kapsamlı sistem testi sırasında tespit edilen işlevsel kısıt ve hata kayıtları:

1. **Hata 1 (Issue [#52](https://github.com/MAKU-VBA-GBT-II/group-g/issues/52)):** `fix(fe): src/grafik_uret.py CLI parametre desteği eksikliği ve sabit dosya yolu bağımlılığı`  
   - **Kategori:** `bug`  
   - **Atanan:** @Ozge-nur (FE)  
   - **Açıklama:** Simülasyon betiği esnek CLI argümanları alabilirken, görselleştirme betiğinin (`src/grafik_uret.py`) parametre desteği bulunmamaktadır; farklı veri yolları argüman olarak verilememektedir.
2. **Hata 2 (Issue [#53](https://github.com/MAKU-VBA-GBT-II/group-g/issues/53)):** `fix(be): src/simulasyon.py kampanya_sayisi < 5 durumunda sabit kanal seçimi kısıtı`  
   - **Kategori:** `bug`  
   - **Atanan:** @seyhannurienes-afk (BE)  
   - **Açıklama:** `kampanya_sayisi < 5` verildiğinde kanal seçimi Python sözlük sırasındaki ilk N kanalla sınırlıdır; kullanıcının özel kanal seçimi yapmasına izin verilmemektedir.

---

## Arşiv: Hafta 4 Tam Test Koşumu — 2026-10-24 (Görev 1)

| No | Senaryo | Test Tarihi | Test Eden | Beklenen Sonuç | Gerçekleşen Sonuç | Durum |
|---:|---|---|---|---|---|---|
| 1 | Dosya var mı? | 2026-10-24 | Nuri Enes Seyhan (DQ) | Dosya mevcut ve okunabilir olmalı. | `data/kampanya-performans.csv` mevcut; UTF-8 olarak açılıp okunabildi. | Geçti |
| 2 | Veri satırı sayısı | 2026-10-24 | Nuri Enes Seyhan (DQ) | En az 100 veri satırı; v3 sözlüğüne göre tam 260 veri satırı olmalı. | Başlık hariç 260 veri satırı bulundu. | Geçti |
| 3 | Sütun adları ve sırası | 2026-10-24 | Nuri Enes Seyhan (DQ) | Sözlükte belirtilen 8 sütun aynı ad ve sırada bulunmalı. | 8 sütun eşleşti: `kampanya_id`, `tarih`, `kanal`, `gosterim`, `tiklama`, `donusum`, `harcama_tl`, `gelir_tl`. | Geçti |
| 4 | Tipler, biçimler ve değer aralıkları | 2026-10-24 | Nuri Enes Seyhan (DQ) | Tüm kayıtlar v3 tip, biçim, tarih, kimlik ve değer aralıklarına uymalı; tıklama gösterimi, dönüşüm tıklamayı aşmamalı. | 260 kaydın tamamında benzersiz `K001`–`K260` kimlikleri, Pazartesi tarihleri (`2025-10-06`–`2026-09-28`), tam iki ondalıklı tutarlar, sayısal aralıklar ve tıklama/dönüşüm ilişkileri doğrulandı. | Geçti |
| 5 | Kanal kategori değerleri | 2026-10-24 | Nuri Enes Seyhan (DQ) | Yalnızca izin verilen 5 kanal bulunmalı; her kanalda 52 kayıt olmalı. | Google Ads (52), Meta Ads (52), TikTok Ads (52), E-posta (52), SEO (52); beklenmeyen/eksik kategori yok. | Geçti |

---

## Arşiv: Hafta 3 Test Sonuçları (Görev 1)

| Senaryo No | Senaryo | Test Tarihi | Test Eden | Beklenen Sonuç | Gerçekleşen Sonuç | Durum |
|---:|---|---|---|---|---|---|
| 2 | Veri satırı sayısı | 2026-10-18 | Nuri Enes Seyhan (DQ) | En az 100 veri satırı; v2 sözlüğüne göre hedef 260 veri satırı olmalı. | 260 veri satırı (başlıkla 261 satır). | Geçti |
| 5 | Kanal kategori değerleri | 2026-10-18 | Ceren Doğrul (Junior) | Yalnızca izin verilen 5 kanal bulunmalı; her kanalda 52 kayıt olmalı. | Google Ads (52), Meta Ads (52), TikTok Ads (52), E-posta (52), SEO (52); toplam 260 kayıt. | Geçti |


## İnşa Haftası 3 — Temiz Klasör Canlı Zed ACP Koşusu (agy acp) — 2026-12-14

**Sorumlu:** Özge Nur Doğu
**İlgili Issue:** [#102](https://github.com/MAKU-VBA-GBT-II/group-g/issues/102)
**Dal:** `test/ozge-temiz-klasor-prova`

Depo, mevcut çalışma klasöründen ayrı, sıfırdan yeni bir klasöre klonlandı ve yalnızca `README.md` adımları izlendi.

| Kontrol | Beklenen Sonuç | Gerçekleşen Sonuç | Durum |
|---|---|---|---|
| Sıfırdan klon | Güncel `main` yeni klasöre klonlanmalı. | Yeni klasöre klonlandı. | Geçti |
| Kurulum | `python baslat.py --sadece-kur` hatasız bitmeli. | Kurulum ve doğrulama başarılı. Claude Code (`npx`) ve Codex (`npx`) hazır, Mistral Vibe bu makinede kurulu değil. | Geçti |
| ACP aracı | `agy acp` ile bağlantı kurulmalı. | Antigravity ACP Server v1.5.21 (protokol v1) ile bağlantı kuruldu. | Geçti |
| Uçtan uca koşu | Ajan 1 → Ajan 2 → Ajan 3 zinciri gerçek ACP aracıyla çalışmalı. | 3 adımda tamamlandı (yaklaşık 8 dk), durum `onay`. | Geçti |
| Onaylanan öneriler | Simüle CPA, 80 TL tavanının altında olmalı. | 2 kampanya onaylandı: E-posta 11.01 TL, SEO 29.76 TL. | Geçti |
| Geri gönderme turu | Ajan 3 reddederse Ajan 2 yeniden üretmeli. | Bu koşuda red çıkmadı (`red_turu` 0), geri gönderme turu denenmedi. | Uygulanmadı |
| İzin yönetimi | Her ajan komutu kullanıcıya sorulmalı. | `--otomatik-onay` kullanılmadı. 3 ajan komutunun (Ajan 1, 2, 3) izni tek tek onaylandı. | Geçti |

**Koşu bilgileri:** Windows, `.venv` Python 3.13.7, `agy` 1.5.21, oturum `run-20261214-121408-a4fb35` (yerel temiz klon kaydı; repoya eklenmedi). Komut: `python src/orkestrator.py --arac antigravity --kategori Moda --hedef-bolge TR-Marmara --toplam-butce 10000 --hedef-cpa-max 80 --kampanya-sayisi 2 --limit 3`. Ajan 1 canlı trend bulamadığı için kategoriyi `Spor` olarak güncelledi, öneriler bu kategori üzerinden üretildi.
**Not:** Bu kayıtta birim test paketi çalıştırılmadı (75/75 sonucu PR #109 kaydında). Geri gönderme akışı, `docs/coklu-arac-testi.md` içindeki ve `runs/` altındaki önceki oturum kayıtlarında belgelidir.

---