---
name: ajan3-isleme
description: Ajan 2 kampanya önerilerinde CPA tavanını, perakendeci–marka–fiyat segment uyumunu ve (isteğe bağlı) ham veriden bağımsız yeniden hesaplanan metrikleri denetler.
---

# Ajan 3 - İşleme

## Amaç
Her kampanya için `simule_cpa_tl > hedef_cpa_max` kuralını uygular. Eşiği aşan kampanyaları gerekçeli red kaydı olarak döndürür; aşmayanları nihai rapora dahil eder.

## Kural
- Karşılaştırma: `simule_cpa_tl <= hedef_cpa_max`
- Her sorun `kampanya_kodu`, `alan`, `hata_turu=esik_asimi`, mevcut değer, beklenen üst sınır ve Türkçe mesaj içerir.
- Bir kampanya eşiği aşarsa zarfın genel durumu `red` olur.
- Tüm kampanyalar eşik altında veya eşitse nihai rapor `onay` olur.

## Segment Uyumu Denetimi (#118, `src/ajan3_bagimsiz.py`)
Her modda: başlık, metin, marka, ürün ve trend gerekçesinde **lüks marka** (Hermès, Gucci vb.) veya **spor/maç gündemi** (Kocaelispor, "puan durumu", Süper Lig vb.) varsa `hata_turu=segment_uyumsuzlugu`. "Spor ayakkabı" ve "sneaker" giyim ürünüdür, elenmez.

Perakende modunda (zarfta `hedef_perakendeci` veya kampanyada `yerli_marka` / `urun_tipi` / `aktuel_fiyat_bandi_tl` / `trend_gerekcesi` varsa) ek olarak:
- `hedef_perakendeci` A101, BİM, Şok veya Migros olmalı.
- `yerli_marka` yerli giyim–ayakkabı marka listesinde olmalı (LC Waikiki, DeFacto, Koton, FLO, Kinetix, Polaris, Penti, Lumberjack, Mavi, Colin's, Hotiç, İnci, Loft).
- `kategori` `Moda` olmalı.
- Önerilen aktüel fiyat bandı, istenen bandın (`aktuel_fiyat_min_tl`–`aktuel_fiyat_max_tl`) içinde kalmalı.
- Dört perakende alanından biri boşsa `hata_turu=eksik_alan`.

## Ham Veriden Bağımsız Denetim (#121, isteğe bağlı girdiler)
Ajan 3, Ajan 2'nin hesaplarına güvenmeden ham veriden yeniden hesaplar. Uyuşmazlık `hata_turu=ham_veri_uyumsuzlugu` üretir.
- `--sirket data/kampanya-simulasyon-g3.csv`: Kanalın geçmiş CPA'sı (Σ harcama / Σ dönüşüm) tüm veri, kategori ve kategori+bölge alt kümelerinde hesaplanır. `beklenen_donusum` bu CPA aralığının desteklediği dönüşüm aralığında (±1) olmalı. Kanal şirket verisinde yoksa red.
- `--ajan1 <Ajan 1 çıktısı>`: `benzerlik_skoru` Ajan 1 rakip metinlerinden TF-IDF kosinüsle yeniden hesaplanır (±0.05). Kategori ve bölge Ajan 1 verisiyle eşleşmeli. Perakende önerisinde `yerli_marka` + `urun_tipi` Ajan 1 kayıtlarında bulunmalı ve önerilen bant Ajan 1'in gözlediği fiyatlarla örtüşmeli.

Marka/spor listeleri ve TF-IDF hesabı bilinçli olarak Ajan 1/Ajan 2 kodundan import edilmez; önceki ajandaki bir hata Ajan 3'e taşınmaz.

## Senaryolar
- Kırmızı: `CMP-OPT-03`, 123.46 TL > 80.00 TL
- Onay: `CMP-OPT-01` ve `CMP-OPT-02`, her ikisi de 80.00 TL tavanının altında
- Segment reddi: 13 Aralık koşusu (`runs/run-20261213-122027-957d98/tur4-ajan2-cikti.json`) "Kocaelispor Gençlerbirliği" ve "Elazığspor" kampanyalarını taşır; ikisi de `segment_uyumsuzlugu` ile reddedilir.

## Çıktı
İşleme sonucunda `src/ajan3_isle.py` kapsamında kampanya listesi filtrelenir ve nihai rapor nesnesi hazırlanır.
Onay zarfı `hedef_ajan=kullanici` ve `nihai_rapor` alanlarını taşır. Eşik aşımı varsa standart red zarfı `hedef_ajan=ajan2`, `gerekce` ve `sorunlu_alanlar` alanlarıyla üretilir.
Çekirdek/ACP çalıştırmasında girdi ve çıktı dosyaları depo köküne göre göreli yollarla belirtilir; Ajan 3 CLI sonucu JSON dosyasına yazar.
Python çalıştırmaları `.venv` içindeki platform-bağımsız yorumlayıcıyla yapılmalı; sabit Windows/macOS/Linux kullanıcı yolu veya OS'e özel komut varsayılmamalıdır.
