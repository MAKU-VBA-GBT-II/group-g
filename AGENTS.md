# AGENTS.md — PrimeBee (Grup G) skill envanteri

Bu dosya, PrimeBee ekibinin skill envanteridir: hangi skill nerede, kime ait ve ne işe yarar. Her üye kendi skill’ini eklediğinde veya devraldığında bu tabloya bir satır ekler ya da günceller.

## Depo bağlamı

- **Şirket:** PrimeBee — Grup G · **Sektör:** Dijital pazarlama
- **Teknoloji:** Python · pandas · matplotlib (görselleştirme: PNG)
- **Dönem planı:** [MAKU-VBA-GBT-II/ders](https://github.com/MAKU-VBA-GBT-II/ders)
- **Klasörler:** `src/` kod · `data/` veri · `visuals/` grafikler · `docs/` sözlük ve analiz · `tests/` test senaryoları ve kayıtları · `reports/` sprint raporları · `skills/` ajan skill'leri

## Görev 2 Rol Dağılımı ve Rotasyon (Dönem Planı §1.3)

| Üye | Görev 1 Rolü | Görev 2 Rolü | Sorumluluk Alanı |
|---|---|---|---|
| **Dilara Başer** | PM (Lider) | **PM (Lider - sabit)** | Sprint koordinasyonu, pano hijyeni, sprint raporu, release |
| **Nuri Enes Seyhan** | DQ | **BE (Backend / Simülasyon)** | Parametreli dijital pazarlama kampanya simülasyonu, veri üretimi, PR |
| **Tuana Gürkan** | FE | **DQ (Veri Kalitesi & Analiz)** | Veri şeması (`docs/veri-sozlugu.md`), test senaryoları, PR inceleme, metrik analizi |
| **Özge Nur Doğu** | BE | **FE (Frontend / Görselleştirici)** | Grafik taslakları, 3'lü görselleştirme seti (zaman serisi, kırılım, dağılım) |
| **Ceren Doğrul** | Junior | **Junior (Kontrol & Ön İnceleme)** | Şema kontrolü, simülasyon parametre denemeleri, test ön incelemesi |

## Görev 3 Rol Dağılımı — Çok Ajanlı Şirket Programı (Duyuru 10–11)

| Üye | Yeni Görev Rolü | ACP Aracı / Abonelik | Sorumluluk Alanı |
|---|---|---|---|
| **Dilara Başer** | **Çekirdek ve Arayüz (PM / Lider)** | Gemini Pro (Google Antigravity CLI — `agy acp`) | ACP alt süreç bağlantısı, izin/ilerleme yönetimi, oturum logları, sprint koordinasyonu |
| **Ceren Doğrul** | **Çekirdek ve Arayüz Desteği (Junior)** | GitHub Copilot (Zed ACP) | Çekirdek log doğrulaması ve arayüz testleri |
| **Tuana Gürkan** | **Ajan 1 (Web Veri Toplama)** | Gemini Plus (Google Antigravity CLI — `agy acp`) | Tarayıcı tabanlı canlı web verisi toplama, PII temizliği, sözleşmeye uygun JSON teslimi |
| **Özge Nur Doğu** | **Ajan 2 (Birleştirme & Analiz)** | Google Antigravity CLI (`agy acp`) | Katalog ürünlerini arama artışına göre sıralama, ürüne özel gerekçe yazma ve ürün değiştirme (red mekanizması) |
| **Nuri Enes Seyhan** | **Ajan 3 (Denetim & Son Çıktı)** | GitHub Copilot CLI (`copilot --acp`) | Katalog, fiyat bandı ve trend kanıtı denetimi, onay/red döngüsü ve nihai çıktı raporu |

## Skill envanteri

| Skill | Yol | Sahibi (rol) | Ne işe yarar | Nasıl kullanılır |
|---|---|---|---|---|
| cekirdek-acp | [`skills/cekirdek-acp/SKILL.md`](skills/cekirdek-acp/SKILL.md) | Dilara Başer (Çekirdek & PM) | `config.json` ile Zed ACP alt süreç bağlantısı kurar, `Ajan 1 -> Ajan 2 -> Ajan 3` zincirini üst sınırlı red döngüsüyle orkestre eder, 4 bileşenli web arayüzü ve `runs/` birleşik oturum kaydı sağlar (#70, #85). | Ajana: "cekirdek-acp skill'ini kullanarak 3 ajanlı ACP zincirini çalıştır" · Elle: `python baslat.py` (kurulum + arayüz) veya `.venv` Python ile `src/orkestrator.py` |
| ajan1-alma | [`skills/ajan1-alma/SKILL.md`](skills/ajan1-alma/SKILL.md) | Tuana Gürkan (Ajan 1) | Giyim–ayakkabı ürün tiplerinin arama artışını SerpApi üzerinden Google Trends'ten (#136), ürün, fiyat ve bağlantıları `data/yerli-ureticiler.csv` listesindeki yerli üreticilerin kataloglarından toplar (#135); spor ve lüks marka trendlerini eler (#118); `.venv` Chromium'u 3 OS'te headless açar, kurulum/ağ eksiğinde `kurulum_eksik` / `ag_hatasi` red zarfıyla kontrollü durur (#71, #100). | Ajana: "ajan1-alma skill'ini kullanarak canlı web verisi topla" · Elle: `.venv` Python ile `src/ajan1_toplayici.py --fiyat-min 150 --fiyat-max 750` (Windows `.venv\Scripts\python.exe`, macOS/Linux `.venv/bin/python`) |
| ajan1-isleme | [`skills/ajan1-isleme/SKILL.md`](skills/ajan1-isleme/SKILL.md) | Tuana Gürkan (Ajan 1) | Toplanan ham web verisini PII temizliğinden geçirir, formatları ve trend/fiyat alanlarını normalize eder; yollar `pathlib` ile depo köküne göre çözülür (#71, #100). | Ajana: "ajan1-isleme skill'ini kullanarak web verisini temizle ve normalize et" |
| ajan1-teslim | [`skills/ajan1-teslim/SKILL.md`](skills/ajan1-teslim/SKILL.md) | Tuana Gürkan (Ajan 1) | Çıktıyı `docs/mesaj-bicimi.md` zarf şemasına göre doğrular ve `data/ajan1-cikti.json` dosyasına yazar; hatada red zarfı döner; çıktı UTF-8, iç içe klasörleri her OS'te oluşturur (#71, #100). | Ajana: "ajan1-teslim skill'ini kullanarak Ajan 1 çıktısını doğrula ve teslim et" |
| pm-rapor | [`skills/pm-rapor/SKILL.md`](skills/pm-rapor/SKILL.md) | Dilara Başer (PM) | Haftalık sprint raporunu (`reports/report-wXX.md`) GitHub'daki Issue, yorum, PR ve commit izlerinden derler. | Ajana: "pm-rapor skill'ini kullanarak sprint raporu yaz" |
| dq-sozluk | [`skills/dq-sozluk/SKILL.md`](skills/dq-sozluk/SKILL.md) | Tuana Gürkan (DQ, Görev 2) | Görev 2 veri sözlüğünü (`docs/veri-sozlugu.md`) üretir: alanlar, tipler, kurallar, parametreler ve 5 metrik formülü (#40). | Ajana: "dq-sozluk skill'ini kullanarak docs/veri-sozlugu.md yaz" |
| be-simulasyon | [`skills/be-simulasyon/SKILL.md`](skills/be-simulasyon/SKILL.md) | Nuri Enes Seyhan (BE, Görev 2) | Görev 2 kampanya verisini (`data/`) şemaya birebir, parametreli ve sabit tohumlu simülasyonla üretir (#41). | Ajana: "be-simulasyon skill'ini kullanarak kampanya verisi üret" · Elle: `python src/simulasyon.py` |
| fe-gorsel | [`skills/fe-gorsel/SKILL.md`](skills/fe-gorsel/SKILL.md) | Tuana Gürkan (FE, Görev 1) · Özge Nur Doğu (FE, Görev 2) | Simülasyon verisinden 3 PNG grafik üretir (zaman serisi + kanal kırılımı + dağılım); taslak koddan önce eklenir (#42). | Ajana: "fe-gorsel skill'ini kullanarak 3 grafiği üret" · Elle: `python src/grafik_uret.py` |
| ajan2-alma | [`skills/ajan2-alma/SKILL.md`](skills/ajan2-alma/SKILL.md) | Özge Nur Doğu (Ajan 2) | Ajan 1'in ürün katalogu mesajını doğrular; eksik ürün alanı, bayat tarih ya da geçersiz değer varsa gerekçeli red zarfı üretir (#131, #135). | Ajana: "ajan2-alma skill'ini kullanarak data/ajan1-cikti.json dosyasını doğrula" · Elle: `python src/ajan2_calistir.py --girdi data/ajan1-cikti.json` |
| ajan2-isleme | [`skills/ajan2-isleme/SKILL.md`](skills/ajan2-isleme/SKILL.md) | Özge Nur Doğu (Ajan 2) | Katalog ürünlerini son 7 günlük arama artışına göre sıralar, fiyat bandına uymayan ve trend kanıtı olmayan ürünleri eler, gerçek yüzdeyle gerekçe yazar; Ajan 3 bir ürünü reddederse yerine başkasını seçer (#131, #136, #138). | Ajana: "ajan2-isleme skill'ini kullanarak ürün önerilerini sırala" · Elle: `python src/ajan2_calistir.py` (`--oneri_sayisi`, `--min_artis`, `--haric_urunler`) |
| ajan2-teslim | [`skills/ajan2-teslim/SKILL.md`](skills/ajan2-teslim/SKILL.md) | Özge Nur Doğu (Ajan 2) | Ürün önerilerini mesaj-bicimi.md §3 zarfına uygun JSON olarak (`onerilen_urunler`, `urun_url` kimliği) Ajan 3'e teslim eder. | Ajana: "ajan2-teslim skill'ini kullanarak data/ajan2-uretilen.json dosyasını üret" · Elle: `python src/ajan2_calistir.py` |
| ajan3-alma | [`skills/ajan3-alma/SKILL.md`](skills/ajan3-alma/SKILL.md) | Nuri Enes Seyhan (Ajan 3) | Ajan 2 ürün önerisi zarfını yapı, tarih ve tekillik kurallarına göre denetler, ham veri dosyalarını okur (#73, #138); `.venv` ve depo kökü göreli yollarıyla çapraz-OS uyumludur (#102). | Ajana: "ajan3-alma skill'ini kullanarak Ajan 2 çıktısını doğrula" |
| ajan3-isleme | [`skills/ajan3-isleme/SKILL.md`](skills/ajan3-isleme/SKILL.md) | Nuri Enes Seyhan (Ajan 3) | Ürünü, üreticiyi, fiyatı ve trend artışını ham veriyle karşılaştırır, onay/red kararını üretir (#131, #135, #136); Windows/macOS/Linux'ta platform-bağımsız çalışır (#102). | Ajana: "ajan3-isleme skill'ini kullanarak ürün önerilerini denetle" |
| ajan3-teslim | [`skills/ajan3-teslim/SKILL.md`](skills/ajan3-teslim/SKILL.md) | Nuri Enes Seyhan (Ajan 3) | Nihai onay raporunu ve gerekçeli kırmızı red zarfını UTF-8 JSON olarak depo köküne göre `data/` altına teslim eder (#73, #102). | Ajana: "ajan3-teslim skill'ini kullanarak onay/red çıktısını üret" · Elle: `.venv` içindeki Python yorumlayıcısıyla `src/ajan3_calistir.py` |
| dq-analiz | [`skills/dq-analiz/SKILL.md`](skills/dq-analiz/SKILL.md) | Nuri Enes Seyhan (DQ, Görev 1) · Tuana Gürkan (DQ, Görev 2) | Nihai veri üzerinden 5 metriği hesaplar; bulgulara 3 gözlem + 1 eylem önerisi yazar (`docs/analiz-g2.md`) (#43). | Ajana: "dq-analiz skill'ini kullanarak metrikleri hesapla ve bulguları yaz" |
| dq-test | [`skills/dq-test/SKILL.md`](skills/dq-test/SKILL.md) | Nuri Enes Seyhan (DQ, Görev 1) · Tuana Gürkan (DQ, Görev 2) | Görev 2 için test senaryolarını (`tests/test-cases.md`) yazar, BE PR'ını inceler ve test günlüğünü doldurur (#44). | Ajana: "dq-test skill'ini kullanarak test senaryolarını hazırla ve PR'ı incele" |
| junior-kontrol | [`skills/junior-kontrol/SKILL.md`](skills/junior-kontrol/SKILL.md) | Ceren Doğrul (Junior) | Veri sözlüğü şemasını inceler, simülasyon parametrelerini test eder, gözlem ve bulguları raporlar (#45). | Ajana: "junior-kontrol skill'ini kullanarak veri ve parametreleri test et" |
| be-veri (Arşiv) | [`skills/be-veri/SKILL.md`](skills/be-veri/SKILL.md) | Özge Nur Doğu (BE, Görev 1) | Görev 1 haftalık kampanya performans verisini sabit tohumla üreten arşiv skill'i. | Görev 1 referansı |

## Devir teslim zinciri (Görev 2)

DQ şema/sözlük (`#40`) → BE parametreli simülasyon (`#41`) & FE taslaklar (`#42`) & Junior kontrol (`#45`) → DQ BE PR inceleme/onay (`#44`) → DQ analiz (`#43`) & FE nihai grafikler (`#42`) → DQ test koşumu (`#44`) & PM sprint kapanış hijyeni / raporu.
Her adım ilgili Issue'ya commit hash'li kanıt yorumu ile biter.

> **Kural:** Roller görevden göreve döner (plan §1.3); skill'ler rolle birlikte el değiştirir. Yeni sahibi skill'i günceller ve bu tablodaki "Sahibi" sütununu değiştirir.

## Ajanlar için çalışma kuralları

1. "GitHub'da yoksa, yapılmamıştır": her iş bir Issue'ya bağlıdır; bitince Issue'ya kanıt yorumu (commit hash + dosya) yazılır.
2. Gerçek kişi verisi asla depoya girmez; tüm veriler simülasyon ürünüdür.
3. Veri üretimi sabit tohumla tekrarlanabilir olmalıdır.
4. Hafta 5'ten itibaren `main`'e yalnızca PR ile girilir; kod/veri PR'ları DQ onayı olmadan merge edilmez.
5. Bir adım bitince devir teslim yorumu yazılır; bu yorum bir sonraki kişinin başlama iznidir.
6. FE, `G2-gorsel` Issue'suna 3 grafik taslağını eklemeden grafik üretmeye başlamaz.
