---
name: ajan1-isleme
description: "PrimeBee (Grup G) Ajan 1 için web'den toplanan ham reklam ve arama trendi verilerini temizler, kişisel veri (PII) denetiminden geçirir, ortak sözleşme alanlarına göre normalize eder ve sayısal metrikleri hazırlar."
---

# Ajan 1 — Web Verisi İşleme ve Normalizasyon (ajan1-isleme)

## Amaç Cümlesi
Bu skill, `ajan1-alma` aşamasında tarayıcıdan ham olarak toplanan açık reklam ve arama trendi kayıtlarını KVKK/GDPR kurallarına uygun şekilde kişisel veriden arındırmak, eksik/bozuk alanları ayıklamak ve `docs/mesaj-bicimi.md` sözleşmesindeki veri tiplerine dönüştürmektir.

## Ne İşe Yarar?
- Ham reklam metinleri ve başlıkları üzerindeki olası e-posta, telefon numarası, T.C. kimlik numarası ve `@kullanıcı` ifadelerini maskeler (`pii_temizle`).
- Reklam formatını DOM kanıtlarına göre `Video`, `Gorsel` veya `Metin` kategorilerine normalize eder.
- Google Trends arama hacim ifadelerini (ör. `500 B+`, `100 B+`) `0–100` arası tam sayı `trend_puani` ve tireli kısa `trend_kelime` biçimine dönüştürür.
- Şirketin sentetik kampanya verisinden (`data/kampanya-simulasyon-g3.csv`) hedef kategori için medyan `rakip_cpa_tl` referans değerini hesaplayarak `tahmini_rakip_cpa_tl` alanını tam 2 ondalık basamakla üretir.
- Her kayıt için benzersiz `reklam_id` (`RAD-YYYYMM-NNN`), `kaynak` ve `uretim_zamani` (ISO 8601 UTC) alanlarını eşleştirir.

## Perakende Modu İşleme (#118)
- Ürün kartından ad + güncel (en düşük) fiyat ayrıştırılır; fiyat satırında `TL`/`₺` zorunludur (beden numaraları fiyat sayılmaz).
- Yerli marka, ürün adının başındaki marka adından (FLO: `KinetixPolar ...`) ya da tek markalı siteden (koton.com → Koton) bulunur; yabancı ya da tanınmayan markalar ve lüks marka içeren ürünler elenir.
- `--fiyat-min` / `--fiyat-max` bandına giren ürünler içinden en çok bant içi ürünü olan yerli marka seçilir; çıktıya `yerli_marka`, `urun_tipi`, `aktuel_fiyat_bandi_tl`, `ornek_urunler`, `trend_kanit`, `trend_gerekcesi` yazılır.
- Canlı trend yoksa ürün tipi mevsime göre seçilir ve açıkça `trend_kanit: mevsimsel`, `kaynak: Marka Sitesi` olarak işaretlenir.

## Çıktı Kuralları
1. Tüm metin alanları UTF-8 temizlenmiş string olmalıdır; CTA düğme metinleri (`Shop Now`, `Daha Fazla Bilgi` vb.) ve sıfır genişlikli boşluklar (`\u200b`) gövde metninden ayıklanır.
2. `reklam_formati` yalnızca `Metin`, `Gorsel` veya `Video` değerlerinden biri olabilir.
3. `trend_puani` $0 \le \text{trend\_puani} \le 100$ aralığında `int` olmalıdır.
4. `tahmini_rakip_cpa_tl` sıfırdan büyük, tam 2 ondalıklı `float` olmalıdır.

## Reddetme Durumları
Bu skill aşağıdaki durumlarda kayıtları eler veya işlemi gerekçesiyle **REDDEDER**:
1. **Kişisel Veri İhlali:** Temizlenemeyen veya doğrudan gerçek kişi profil/yorum verisi barındıran içerikler çıktıya alınmaz.
2. **Boş Başlık veya Metin:** Başlık ya da gövde metni ayrıştırılamayan reklam kartları elenir; geçerli kayıt sayısı 0 kalırsa işlem reddedilir.
3. **Geçersiz Sayısal Değer:** `trend_puani` aralık dışıysa veya `tahmini_rakip_cpa_tl <= 0` ise işlem durdurulur.

## Kullanılan Dosyalar ve Kaynaklar
- `src/ajan1_toplayici.py` — `pii_temizle`, `sirket_referanslari_oku`, `red_plani_cikar`, `_meta_kart_ayristir`, `hacim_puana_cevir`, `referans_cpa_hesapla`, `kayitlari_isle` fonksiyonları
- `data/kampanya-simulasyon-g3.csv` — Kategori/bölge doğrulaması ve sentetik rakip CPA medyan referansı
- `docs/mesaj-bicimi.md` — Hedef şema ve alan kuralları

## Çalıştırma Ortamı (Windows · macOS · Linux)
- Kurulum tek komuttur: depo kökünde `baslat.py --sadece-kur` → izole `.venv`, `requirements.txt` (`playwright` dâhil) ve Playwright Chromium kurulur.
- Aşağıdaki komutlardaki `<PY>` = `.venv` Python'u: Windows'ta `.venv\Scripts\python.exe`, macOS/Linux'ta `.venv/bin/python`. Çekirdek üzerinden (ACP) çalışırken ajan promptundaki komut, çekirdeği çalıştıran yorumlayıcıyla (`sys.executable`) kurulur; sabit `python`/`python3` varsayımı yoktur.
- Betik tüm yolları depo köküne göre `pathlib` ile çözer; komutlardaki `/` ayracı her üç OS'te de geçerlidir. Makineye özel mutlak yol kullanılmaz.

## Nasıl Çalıştırılır?
> Perakende modu (varsayılan, #118):
> `<PY> src/ajan1_toplayici.py --hedef-perakendeci A101 --fiyat-min 150 --fiyat-max 750 --urun-sayisi 3 --cikti data/ajan1-cikti.json`
> Eski genel trend modu: `--mod genel` ekleyin.
Python üzerinden işleme fonksiyonu doğrudan veya Zed ACP / Çekirdek üzerinden çağrılır:
> `<PY> src/ajan1_toplayici.py --kategori Moda --hedef_bolge TR-Marmara --limit 4 --cikti data/ajan1-cikti.json`
> Red gerekçesiyle yeniden işleme:
> `<PY> src/ajan1_toplayici.py --kategori Moda --hedef_bolge TR-Marmara --red-gerekce "Veri 48 saatten eski"`
