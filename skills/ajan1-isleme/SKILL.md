---
name: ajan1-isleme
description: "PrimeBee (Grup G) Ajan 1 için web'den toplanan ham katalog ürünü ve arama trendi verilerini temizler, kişisel veri (PII) denetiminden geçirir, ortak sözleşme alanlarına göre normalize eder ve sayısal metrikleri hazırlar."
---

# Ajan 1 — Web Verisi İşleme ve Normalizasyon (ajan1-isleme)

## Amaç Cümlesi
Bu skill, `ajan1-alma` aşamasında tarayıcıdan ham olarak toplanan katalog ürünü ve arama trendi kayıtlarını KVKK/GDPR kurallarına uygun şekilde kişisel veriden arındırmak, eksik/bozuk alanları ayıklamak ve `docs/mesaj-bicimi.md` sözleşmesindeki veri tiplerine dönüştürmektir.

## Ne İşe Yarar?
- Ürün adlarındaki olası e-posta, telefon numarası, T.C. kimlik numarası ve `@kullanıcı` ifadelerini maskeler (`pii_temizle`).
- Her kayda `kaynak` ve `uretim_zamani` (ISO 8601 UTC) yazar.

## Katalog Ürünü İşleme
- Ürün kartından ad, bağlantı ve güncel (en düşük) fiyat ayrıştırılır; fiyatta `TL`/`₺` zorunludur, kampanya ve kargo tutarları fiyat sayılmaz. Fiyat yoksa `fiyat_tl: null`, `fiyat_notu: fiyat yok` yazılır.
- Ürün tipi sabit listeden seçilmez, katalogdaki ürün adından (gerekirse bağlantısından) bulunur. Aynı ürünün renk kopyaları tek ürüne iner; lüks marka adı içerenler elenir.
- `--fiyat-min` / `--fiyat-max` bandındaki ürünler farklı üreticilere dağıtılarak seçilir; her kayda `uretici`, `urun_adi`, `urun_tipi`, `fiyat_tl`, `urun_url`, `trend_kanit`, `trend_gerekcesi` yazılır. Okunan bütün ürünler `katalog_urunleri` alanında kalır.
- Arama artışı sıfırdan büyükse `trend_kanit: canli_trend` ve gerekçede gerçek yüzde yazılır; artış yoksa ya da veri alınamadıysa ürün açıkça `trend_kanit: mevsimsel` olarak işaretlenir. Sabit puan verilmez (#136).

## Çıktı Kuralları
1. Tüm metin alanları UTF-8 temizlenmiş string olmalıdır.
2. `trend_artis_yuzdesi` sayı ya da `null` olur; veri yoksa sayı uydurulmaz.
3. Çıktıda reklam başlığı, reklam metni, reklam biçimi ve perakendeci alanı bulunmaz (#137, #138).
4. Çıktıya reklam maliyeti alanı eklenmez; Ajan 1 yalnız trend, ürün ve fiyat verisi teslim eder (#131).

## Reddetme Durumları
Bu skill aşağıdaki durumlarda kayıtları eler veya işlemi gerekçesiyle **REDDEDER**:
1. **Kişisel Veri İhlali:** Temizlenemeyen veya doğrudan gerçek kişi profil/yorum verisi barındıran içerikler çıktıya alınmaz.
2. **Ürün Olmayan Kart:** Adı ya da ürün tipi bulunamayan kartlar (menü bağlantıları vb.) elenir; geçerli ürün kalmazsa işlem reddedilir.
3. **Yetersiz Trend Verisi:** 35 günün biri eksikse ya da arama sayısı çok düşükse artış hesaplanmaz, `trend verisi yetersiz` yazılır.

## Kullanılan Dosyalar ve Kaynaklar
- `src/ajan1_toplayici.py` — `pii_temizle`, `red_plani_cikar`, `perakende_kayitlari_isle` · `src/ajan1_katalog.py` — `kartlari_coz`, `urunleri_sec` · `src/ajan1_trend.py` — `trend_bilgisi`, `kanit_yaz`
- `data/yerli-ureticiler.csv`, `data/trend-gunluk.csv` — Üretici listesi ve günlük arama sayıları
- `docs/mesaj-bicimi.md` — Hedef şema ve alan kuralları

## Çalıştırma Ortamı (Windows · macOS · Linux)
- Kurulum tek komuttur: depo kökünde `baslat.py --sadece-kur` → izole `.venv`, `requirements.txt` (`playwright` dâhil) ve Playwright Chromium kurulur.
- Aşağıdaki komutlardaki `<PY>` = `.venv` Python'u: Windows'ta `.venv\Scripts\python.exe`, macOS/Linux'ta `.venv/bin/python`. Çekirdek üzerinden (ACP) çalışırken ajan promptundaki komut, çekirdeği çalıştıran yorumlayıcıyla (`sys.executable`) kurulur; sabit `python`/`python3` varsayımı yoktur.
- Betik tüm yolları depo köküne göre `pathlib` ile çözer; komutlardaki `/` ayracı her üç OS'te de geçerlidir. Makineye özel mutlak yol kullanılmaz.

## Nasıl Çalıştırılır?
> Varsayılan akış:
> `<PY> src/ajan1_toplayici.py --fiyat-min 150 --fiyat-max 750 --urun-sayisi 3 --cikti data/ajan1-cikti.json`
> Eski genel trend modu: `--mod genel` ekleyin.
Python üzerinden işleme fonksiyonu doğrudan veya Zed ACP / Çekirdek üzerinden çağrılır:
> `<PY> src/ajan1_toplayici.py --kategori Moda --hedef_bolge TR-Marmara --limit 4 --cikti data/ajan1-cikti.json`
> Red gerekçesiyle yeniden işleme:
> `<PY> src/ajan1_toplayici.py --kategori Moda --hedef_bolge TR-Marmara --red-gerekce "Veri 48 saatten eski"`
