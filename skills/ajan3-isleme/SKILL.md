---
name: ajan3-isleme
description: Ajan 2 kampanya önerilerinde simule_cpa_tl ile hedef_cpa_max eşiklerini karşılaştırır.
---

# Ajan 3 - İşleme

## Amaç
Her kampanya için `simule_cpa_tl > hedef_cpa_max` kuralını uygular. Eşiği aşan kampanyaları gerekçeli red kaydı olarak döndürür; aşmayanları nihai rapora dahil eder.

## Kural
- Karşılaştırma: `simule_cpa_tl <= hedef_cpa_max`
- Her sorun `kampanya_kodu`, `alan`, `hata_turu=esik_asimi`, mevcut değer, beklenen üst sınır ve Türkçe mesaj içerir.
- Bir kampanya eşiği aşarsa zarfın genel durumu `red` olur.
- Tüm kampanyalar eşik altında veya eşitse nihai rapor `onay` olur.

## Senaryolar
- Kırmızı: `CMP-OPT-03`, 123.46 TL > 80.00 TL
- Onay: `CMP-OPT-01` ve `CMP-OPT-02`, her ikisi de 80.00 TL tavanının altında

## Çıktı
İşleme sonucunda `src/ajan3_isle.py` kapsamında kampanya listesi filtrelenir ve nihai rapor nesnesi hazırlanır.
Onay zarfı `hedef_ajan=kullanici` ve `nihai_rapor` alanlarını taşır. Eşik aşımı varsa standart red zarfı `hedef_ajan=ajan2`, `gerekce` ve `sorunlu_alanlar` alanlarıyla üretilir.
Çekirdek/ACP çalıştırmasında girdi ve çıktı dosyaları depo köküne göre göreli yollarla belirtilir; Ajan 3 CLI sonucu JSON dosyasına yazar.
Python çalıştırmaları `.venv` içindeki platform-bağımsız yorumlayıcıyla yapılmalı; sabit Windows/macOS/Linux kullanıcı yolu veya OS'e özel komut varsayılmamalıdır.
