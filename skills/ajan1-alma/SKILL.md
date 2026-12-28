---
name: ajan1-alma
description: "PrimeBee (Grup G) Ajan 1 için JavaScript tabanlı açık web kaynaklarından (Google Trends Türkiye) Playwright tarayıcı otomasyonuyla robots.txt, bekleme süresi ve KVKK/kişisel veri kurallarına uyarak canlı piyasa/trend verisi toplar."
---

# Ajan 1 — Web Verisi Toplama (ajan1-alma)

## Amaç Cümlesi
Bu skill, PrimeBee (Grup G) çok ajanlı sisteminin ilk adımı olarak, herkese açık ve giriş/captcha gerektirmeyen JavaScript tabanlı web kaynaklarından (`https://trends.google.com/trending?geo=TR`) Playwright ile canlı piyasa ve arama trendi verilerini toplamaktır.

## Ne İşe Yarar?
- Toplama öncesinde hedef alan adının `robots.txt` dosyasını yeniden denemeli olarak kontrol eder (`robots_kontrol_et`).
- `trends.google.com/robots.txt` kurallarına uygun olarak (`/explore?` yerine izinli `/trending?geo=TR` ve `/trending?geo=TR&category=2` yollarını) headless tarayıcıyla açar; önce `.venv` ile kurulan Playwright Chromium, o açılamazsa sistem Chrome/Edge denenir (`_tarayici_baslat`).
- Sayfa gecikmesi, zaman aşımı (`--zaman-asimi`) ve boş tablo durumlarına karşı `--deneme` (varsayılan `2`) parametresiyle otomatik yeniden deneme yapar; kaynaklardan biri zaman aşımına uğrasa dahi diğer kaynaktan veri almaya devam eder.
- Ajan 2 veya Ajan 3'ten gelen red zarfını (`--red-girdi` veya `--red-gerekce`) okuyarak `bayat_veri`, `eksik_alan`, `bilinmeyen_kategori` ve `bilinmeyen_bolge` gerekçelerine göre toplama parametrelerini günceller.
- İstekler arasında `--bekleme` süresi (varsayılan `2.0 sn`) bırakarak rate-limit kuralına uyar.
- Her kayıt için kaynak adı (`Google Trends`) ve UTC zaman damgası (`uretim_zamani`) bilgisini yakalar.

## Perakende Modu (#118, varsayılan)
- Google Trends'te `category=2` (Güzellik ve Moda), `category=16` (Alışveriş) ve genel listeyi okur. Kategori numaraları canlı sayfa etiketiyle doğrulanmıştır; `category=18` Teknoloji'dir, Alışveriş değildir.
- Trendleri `src/ajan1_perakende.py` → `trendleri_suz` ile süzer: giyim–ayakkabı ürün tipine eşleşmeyenler (`kapsam_disi`), maç/spor gündemi (`spor_gundem`) ve lüks marka içerenler (`luks_marka`, ör. 'hermes çanta fiyatları') elenir.
- Ürünleri mağazalardan değil, `data/yerli-ureticiler.csv` listesindeki yerli üreticilerin kataloglarından okur (#135). Listede her üreticinin sitesi, üretici olduğunun kanıtı, `robots.txt` durumu ve katalog sayfaları vardır.
- Her katalog sayfasından önce o sitenin `robots.txt` dosyasını kontrol eder; filtreli ve sayfa numaralı (`?`) adresleri kullanmaz. Bot koruması gösteren site atlanır, koruma **aşılmaz**.
- Açılmayan site programı durdurmaz; diğer üreticilerle devam edilir ve eksik üretici nedeniyle birlikte `eksik_kaynaklar` alanına yazılır.
- Arama artışını SerpApi üzerinden alır (`src/ajan1_trend.py`, #136): bir sorguda en fazla 5 kelime, aynı gün aynı ürün tipi yeniden istenmez. Anahtar yalnız `SERPAPI_API_KEY` ortam değişkeninden okunur; komuta, koda ya da kayda **yazılmaz**. Anahtar yoksa ya da sorgu hakkı bittiyse sayı uydurulmaz, tarihi belli son kayıt kullanılır.
- Yeni üretici eklemek için CSV'ye satır eklemek yeterlidir; Ajan 3 de aynı dosyayı okur.

## Güvenlik, robots.txt ve KVKK Kuralları
1. **robots.txt Uyum Zorunluluğu:** `robots_kontrol_et` sonucu `can_fetch == False` dönen hiçbir URL'ye istek gönderilmez. Örneğin `facebook.com/robots.txt` üzerinde `User-agent: *` için `Disallow: /` bulunduğu için Meta Ad Library varsayılan canlı akışta taranmaz (`--meta-etkin` verilse dahi `robots.txt` engeliyle atlanır).
2. **Giriş / Captcha Yasağı:** Oturum açma duvarı veya captcha/doğrulama ekranı görüldüğünde tarama derhâl durdurulur ve standart `durum: "red"` zarfı üretilir.
3. **Kişisel Veri Yasağı:** Kullanıcı profili, yorum, telefon, e-posta veya T.C. kimlik numarası gibi hiçbir kişisel veri toplanmaz.
4. **Bekleme Süresi:** Ardışık sayfa geçişleri arasında en az `1.5 - 2.0` saniye beklenir.

## Reddetme Durumları
1. **robots.txt Engeli:** Hedef yol `robots.txt` tarafından yasaklanmışsa toplama işlemi başlatılmadan standart `durum: "red"` zarfı (`--cikti` yoluna) yazılır.
2. **Doğrulama / Erişim Engeli:** Captcha veya olağan dışı trafik uyarısı çıkarsa işlem durdurulur ve red zarfı teslim edilir.
3. **Kurulum Eksik (`kurulum_eksik`):** `playwright` paketi yoksa veya Chromium başlatılamazsa betik çökmeden, kurulum ipucunu (`baslat.py --sadece-kur` / `<PY> -m playwright install chromium`) içeren red zarfı yazar.
4. **Ağ Yok (`ag_hatasi`):** `robots.txt` okunamazsa veya sayfa `net::ERR_*` / DNS hatası verirse "internet bağlantısını kontrol edin" gerekçeli red zarfı üretilir (robots engeliyle karıştırılmaz).
5. **Boş Tablo / Timeout:** Tüm yeniden denemelere rağmen canlı trend satırları alınamazsa betik çökmeden `zaman_asimi` / `bos_veri` gerekçeli red zarfı üretir.

## Kullanılan Dosyalar ve Kaynaklar
- `src/ajan1_toplayici.py` — `robots_kontrol_et`, `red_zarfi_oku`, `red_plani_cikar`, `_tarayici_baslat`, `google_trends_cek`
- `docs/oneri.md` — Onaylı senaryo ve kaynak ilkeleri
- `docs/mesaj-bicimi.md` — Ortak veri sözleşmesi

## Çalıştırma Ortamı (Windows · macOS · Linux)
- Kurulum tek komuttur: depo kökünde `baslat.py --sadece-kur` → izole `.venv`, `requirements.txt` (`playwright` dâhil) ve Playwright Chromium kurulur.
- Aşağıdaki komutlardaki `<PY>` = `.venv` Python'u: Windows'ta `.venv\Scripts\python.exe`, macOS/Linux'ta `.venv/bin/python`. Çekirdek üzerinden (ACP) çalışırken ajan promptundaki komut, çekirdeği çalıştıran yorumlayıcıyla (`sys.executable`) kurulur; sabit `python`/`python3` varsayımı yoktur.
- Betik tüm yolları depo köküne göre `pathlib` ile çözer; komutlardaki `/` ayracı her üç OS'te de geçerlidir. Makineye özel mutlak yol kullanılmaz.

## Nasıl Çalıştırılır?
> Perakende modu (varsayılan, #118):
> `<PY> src/ajan1_toplayici.py --hedef-perakendeci A101 --fiyat-min 150 --fiyat-max 750 --urun-sayisi 3 --cikti data/ajan1-cikti.json`
> Eski genel trend modu: `--mod genel` ekleyin.
> `<PY> src/ajan1_toplayici.py --kategori Moda --hedef_bolge TR-Marmara --limit 4 --bekleme 2.0 --cikti data/ajan1-cikti.json`
> Red sonrası yeniden toplama:
> `<PY> src/ajan1_toplayici.py --kategori Moda --hedef_bolge TR-Marmara --limit 4 --red-girdi data/ajan2-red.json --cikti runs/ornek/ajan1-cikti.json`
