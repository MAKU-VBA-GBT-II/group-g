---
name: ajan1-alma
description: "PrimeBee (Grup G) Ajan 1 için JavaScript tabanlı açık web kaynaklarından (Google Trends Türkiye) Playwright tarayıcı otomasyonuyla robots.txt, bekleme süresi ve KVKK/kişisel veri kurallarına uyarak canlı piyasa/trend verisi toplar."
---

# Ajan 1 — Web Verisi Toplama (ajan1-alma)

## Amaç Cümlesi
Bu skill, PrimeBee (Grup G) çok ajanlı sisteminin ilk adımı olarak, herkese açık ve giriş/captcha gerektirmeyen JavaScript tabanlı web kaynaklarından (`https://trends.google.com/trending?geo=TR`) Playwright ile canlı piyasa ve arama trendi verilerini toplamaktır.

## Ne İşe Yarar?
- Toplama öncesinde hedef alan adının `robots.txt` dosyasını otomatik kontrol eder (`robots_kontrol_et`).
- `trends.google.com/robots.txt` kurallarına uygun olarak (`/explore?` yerine izinli `/trending?geo=TR` ve `/trending?geo=TR&category=18` yollarını) headless Chrome/Chromium tarayıcısıyla açar.
- Dinamik JavaScript ile render edilen trend tablolarından başlık, arama hacmi, artış yüzdesi ve ilişkili aramaları alır.
- İstekler arasında `--bekleme` süresi (varsayılan `2.0 sn`) bırakarak rate-limit kuralına uyar.
- Her kayıt için kaynak adı (`Google Trends`) ve UTC zaman damgası (`uretim_zamani`) bilgisini yakalar.

## Güvenlik, robots.txt ve KVKK Kuralları
1. **robots.txt Uyum Zorunluluğu:** `robots_kontrol_et` sonucu `can_fetch == False` dönen hiçbir URL'ye istek gönderilmez. Örneğin `facebook.com/robots.txt` üzerinde `User-agent: *` için `Disallow: /` bulunduğu için Meta Ad Library varsayılan canlı akışta taranmaz (`--meta-etkin` verilse dahi `robots.txt` engeliyle durdurulur).
2. **Giriş / Captcha Yasağı:** Oturum açma duvarı veya captcha/doğrulama ekranı görüldüğünde tarama derhâl durdurulur ve gerekçe raporlanır.
3. **Kişisel Veri Yasağı:** Kullanıcı profili, yorum, telefon, e-posta veya T.C. kimlik numarası gibi hiçbir kişisel veri toplanmaz.
4. **Bekleme Süresi:** Ardışık sayfa geçişleri arasında en az `1.5 - 2.0` saniye beklenir.

## Reddetme Durumları
1. **robots.txt Engeli:** Hedef yol `robots.txt` tarafından yasaklanmışsa toplama işlemi başlatılmadan reddedilir.
2. **Doğrulama / Erişim Engeli:** Captcha veya olağan dışı trafik uyarısı çıkarsa işlem durdurulur.
3. **Boş Tablo / Timeout:** Hedef sayfada canlı trend satırları alınamazsa boş veri hatası üretilir.

## Kullanılan Dosyalar ve Kaynaklar
- `src/ajan1_toplayici.py` — `robots_kontrol_et`, `_tarayici_baslat`, `google_trends_cek`
- `docs/oneri.md` — Onaylı senaryo ve kaynak ilkeleri
- `docs/mesaj-bicimi.md` — Ortak veri sözleşmesi

## Nasıl Çalıştırılır?
> `python src/ajan1_toplayici.py --kategori Moda --hedef_bolge TR-Marmara --limit 4 --bekleme 2.0`
