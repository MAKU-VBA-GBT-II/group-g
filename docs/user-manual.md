# Kullanım Kılavuzu (User Manual) — PrimeBee Mini Ürünü

**Ürün:** PrimeBee Dijital Pazarlama Simülasyonu ve Analitik Karar Destek Sistemi  
**Sürüm:** v2.0 (Final — Çok Ajanlı Şirket Programı; §2 kurulum güncellendi, §3–§5 Görev 2 modülleri)  
**Hazırlayan:** Tuana GÜRKAN (DQ)  
**Tarih:** 2026-11-02  
**İlgili Issue:** [#44 (G2-test)](https://github.com/MAKU-VBA-GBT-II/group-g/issues/44), [#99 (Final kurulum)](https://github.com/MAKU-VBA-GBT-II/group-g/issues/99)  

---

## 1. Giriş ve Genel Bakış

**PrimeBee Çok Ajanlı Şirket Programı (Final Sürümü)**; yerli perakendeciler (**A101, BİM, Şok, Migros**) için arama artışı gösteren giyim–ayakkabı ürünlerini yerli üreticilerin kendi kataloglarından (`data/yerli-ureticiler.csv`) ve Google Trends (SerpApi üzerinden) günlük verilerinden derleyen, fiyat bandına göre sıralayan ve bağımsız olarak denetleyen üç ajanlı (**Ajan 1 → Ajan 2 → Ajan 3**) bir karar destek sistemidir.

### Aktif Final Bileşenleri:
- **Tek Komutlu Başlatıcı ve Web Arayüzü (`baslat.py`, `src/arayuz.py`, `src/orkestrator.py`):** İzole `.venv` kurulumu, Zed ACP araç seçimi (`claude`, `codex`, `vibe`, `mock`), izin onay/red ekranı, canlı ilerleme ve ürün öneri sonuç tablosu.
- **Ajan 1 (`src/ajan1_toplayici.py`, `src/ajan1_trend.py`):** Yerli üretici katalogları ve SerpApi Google Trends (`SERPAPI_API_KEY`) veri toplama katmanı.
- **Ajan 2 (`src/ajan2_calistir.py`, `src/ajan2_isle.py`):** Fiyat bandı ve trend artışına göre ürün sıralama ve gerekçe üretimi.
- **Ajan 3 (`src/ajan3_calistir.py`, `src/ajan3_bagimsiz.py`):** Segment, katalog ve trend kanıtı bağımsız denetimi (ihlalde geri gönderme döngüsü).

> **Arşiv Notu:** Aşağıdaki §3–§5 bölümleri, dönem içi **Görev 2** kapsamında geliştirilen ve depoda geriye dönük kanıt olarak korunan simülasyon/analiz/grafik modüllerini (`src/simulasyon.py`, `src/analiz_g2.py`, `src/grafik_uret.py`) belgeler. Güncel 3 ajanlı ürün öneri akışı için §2'deki `python baslat.py` adımı yeterlidir.

---

## 2. Sistem Gereksinimleri ve Kurulum

### Gereksinimler
- **Python 3.10+** (Windows, macOS veya Linux) — başka hiçbir Python paketinin sistemde kurulu olması gerekmez
- **Node.js 18+** (Claude Code / Codex ACP adaptörleri `npx` ile çalışır)
- Yerel oturumu açık **en az 1 Zed ACP aracı**: Mistral Vibe (`vibe-acp`), Claude Code veya Codex

### Tek komutla kurulum ve başlatma
Repoyu klonlayın (veya `final` Release ZIP'ini indirip açın) ve depo kökünde:

```bash
python baslat.py        # Windows
python3 baslat.py       # macOS / Linux
```

`baslat.py` ilk çalıştırmada depo içinde izole bir **`.venv`** oluşturur (sistem Python'una dokunmaz), `requirements.txt` içindeki tüm bağımlılıkları (`pandas`, `matplotlib`, `playwright`) ve Playwright Chromium tarayıcısını **otomatik** kurar, ardından web arayüzünü açar (`http://127.0.0.1:8765`). Sonraki çalıştırmalarda kurulum atlanır. Yalnız kurulum/doğrulama için: `python baslat.py --sadece-kur`. Elle `pip install` gerekmez.

### Bu kılavuzdaki `python ...` komutları
§3'teki komutlar `.venv` içindeki Python ile çalıştırılır: Windows'ta `.venv\Scripts\python`, macOS/Linux'ta `.venv/bin/python` (veya `.venv`'i etkinleştirdikten sonra `python`). Ajanların ACP üzerinden çalıştırdığı komutlarda bu otomatiktir: Çekirdek, `.venv` yolunu alt sürecin `PATH` başına ekler.

---

## 3. Arşiv — Görev 2 Modülleri (Simülasyon, Analiz ve Görselleştirme)

### Adım 1: Sentetik Kampanya Verisi Üretimi
Varsayılan parametrelerle ($52 \text{ hafta} \times 5 \text{ kanal} = 260 \text{ satır}$) veri üretmek için:
```bash
python src/simulasyon.py
```
Çıktı `data/kampanya-simulasyon-g2.csv` dosyasına yazılır ve otomatik şema doğrulamasından geçirilir.

#### İleri Düzey Parametre Seçenekleri (CLI):
Simülasyonu farklı senaryolar için özelleştirebilirsiniz:
| Parametre | Açıklama | Varsayılan | Örnek Kullanım |
|---|---|---|---|
| `--tohum` | Tekrarlanabilirlik tohumu (seed) | `42` | `python src/simulasyon.py --tohum 123` |
| `--hafta_sayisi` | Simüle edilecek hafta adedi (1-104) | `52` | `python src/simulasyon.py --hafta_sayisi 26` |
| `--kampanya_sayisi`| Aktif kanal adedi (1-5) | `5` | `python src/simulasyon.py --kampanya_sayisi 3` |
| `--kanallar` | Simüle edilecek belirli kanallar; verilirse adet otomatik belirlenir | Sözlükteki ilk 5 kanal | `python src/simulasyon.py --kanallar "E-posta" SEO` |
| `--baslangic_tarihi`| Başlangıç Pazartesi günü | `2025-10-06` | `python src/simulasyon.py --baslangic_tarihi 2026-01-05` |
| `--cikti` | Hedef CSV dosya yolu | `data/kampanya-simulasyon-g2.csv` | `python src/simulasyon.py --cikti data/ozel.csv` |

`--kanallar` ile `--kampanya_sayisi` birlikte kullanıldığında adet seçilen kanal sayısıyla eşleşmelidir. Kanal adları sözlükteki sabit seçeneklerden olmalı ve tekrarlanmamalıdır.

---

### Adım 2: Veri Kalitesi Doğrulama ve Analiz Raporu Üretimi
Üretilen verinin kalitesini denetlemek ve 5 analitik metriği hesaplayıp raporlamak için:
```bash
python src/analiz_g2.py
```
Bu komut:
1. CSV dosyasındaki tüm kayıtları şema kurallarına (`docs/veri-sozlugu.md`) göre denetler.
2. M1 (Hacim), M2 (Verimlilik/Bileşik ROAS & CPC), M3 (Zaman Trendi), M4 (Kanal Kırılımı) ve M5 (Top-3 Kampanya) metriklerini hesaplar.
3. Bulguları ve eylem önerisini `docs/analiz-g2.md` dosyasına otomatik olarak yazar.

---

### Adım 3: Görselleştirme Seti Üretimi
Analiz raporundaki metrikleri görselleştirmek için:
```bash
python src/grafik_uret.py
```
Bu komut `visuals/` klasörü altına 3 adet yüksek çözünürlüklü (200 DPI) grafik üretir:
- `visuals/gelir-harcama-trendi.png`: 52 haftalık gelir ve bütçe zaman serisi trendi (M3).
- `visuals/kanal-roas-ctr.png`: Kanal bazlı birleşik ROAS ve CTR karşılaştırması (M4).
- `visuals/roas-dagilimi.png`: Kampanya-hafta ROAS dağılım histogramı, medyan ve ortalama çizgileri (M5 ile ilişkili).

---

## 4. Çıktıların Yorumlanması

- **Bileşik ROAS ($\Sigma Gelir / \Sigma Harcama$):** 1 TL reklam bütçesinin kaç TL brüt hasılat getirdiğini ölçer. Portföy genelinde 5,57x seviyesindedir.
- **Kanal Verimliliği:** E-posta (45,50x) ve SEO (23,26x) yüksek getirili düşük maliyetli kanallardır. Google Ads (4,21x) ise en büyük ciro hacmini sağlayan ana kanaldır.
- **Top-3 Kampanyalar:** Zirve haftalık getiriler `docs/analiz-g2.md` tablosunda sıralanmıştır; en verimli kampanya 160,67x ile E-posta kanalına aittir.

---

## 5. Sorun Giderme (Troubleshooting)

| Hata Mesajı | Olası Neden | Çözüm |
|---|---|---|
| `ValueError: baslangic_tarihi bir Pazartesi olmalıdır` | Verilen tarih Pazartesi gününe denk gelmiyor. | Başlangıç tarihini bir Pazartesi günü olacak şekilde ayarlayın (`YYYY-MM-DD`). |
| `ValueError: hafta_sayisi 1 ile 104 arasında olmalıdır` | 1'den küçük veya 104'ten büyük hafta değeri girilmiş. | `--hafta_sayisi` değerini 1 ile 104 arasında belirtin. |
| `FileNotFoundError: data/kampanya-simulasyon-g2.csv` | Veri dosyası henüz üretilmemiş. | Önce `python src/simulasyon.py` komutunu çalıştırarak veriyi üretin. |
| `ModuleNotFoundError: No module named 'pandas'` (veya `playwright`) | Komut sistem Python'u ile çalıştırılmış, `.venv` ile değil. | `python baslat.py --sadece-kur` çalıştırın ve komutu `.venv` Python'u ile verin (bkz. §2). |
| `.venv oluşturulamadı` (Ubuntu/Debian) | `python3-venv` paketi eksik. | `sudo apt install python3-venv` kurup `python3 baslat.py` komutunu tekrarlayın. |
| `ValueError: CSV sütunları şemayla uyuşmuyor` | CSV üzerinde manuel değişiklik yapılmış veya başlıklar silinmiş. | `python src/simulasyon.py` komutunu çalıştırarak veriyi yeniden üretin. |
