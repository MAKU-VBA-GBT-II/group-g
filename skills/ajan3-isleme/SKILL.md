---
name: ajan3-isleme
description: Önerilen ürünün yerli üretici kataloğunda bulunduğunu, fiyatının istenen bantta olduğunu ve trend artışının günlük sayılarla doğrulandığını denetler; onay ya da red kararı verir.
---

# Ajan 3 - İşleme

## Amaç
Ajan 2'nin yazdığına güvenmeden her ürünü, üreticiyi, fiyatı ve trend sayısını ham veriyle karşılaştırır (`src/ajan3_bagimsiz.py`). Tek bir ihlal bile varsa zarf `red` olur; bütün ihlaller aynı zarfta listelenir.

## Zorunlu ürün alanları
`uretici`, `urun_adi`, `urun_tipi`, `fiyat_tl`, `urun_url`, `trend_kanit`, `trend_gerekcesi`. Katalogda fiyat yoksa `fiyat_tl` `null` olur.

## 1. Ürün ve fiyat bandı
- `uretici`, `data/yerli-ureticiler.csv` listesinde olmalı.
- `fiyat_tl`, istenen bandın (`aktuel_fiyat_min_tl`–`aktuel_fiyat_max_tl`) içinde olmalı.
- Lüks marka (Hermès, Gucci vb.) veya maç gündemi (Kocaelispor, "puan durumu" vb.) geçmemeli. "Spor ayakkabı" ve "sneaker" elenmez.
- Aynı ürün iki kez önerilemez.

## 2. Katalog eşleşmesi (#135, #138)
- `urun_url`, Ajan 1'in topladığı katalog kayıtlarında bulunmalı ve üreticinin kendi sitesine gitmeli.
- `uretici`, `urun_adi`, `urun_tipi` ve `fiyat_tl` o kayıtla aynı olmalı (fiyatta ±0,50 TL).
- Katalogda fiyat yoksa öneriye fiyat yazılamaz.

## 3. Trend kanıtı (#136)
**Artış = son 7 günün ortalaması ÷ önceki 28 günün ortalaması − 1**

- Artış `data/trend-gunluk.csv` içindeki günlük sayılardan yeniden hesaplanır. `trend_artis_yuzdesi` ±1 puan içinde, `trend_tarihi` verinin son günüyle aynı olmalı.
- Hesaplanabilen en yeni çekim kullanılır; 35 günün biri eksikse o çekim atlanır.
- Veri yoksa, sayı yazılmamışsa veya aramalar artmamışsa ürün trend diye önerilemez: `trend_kaniti_yok`.
- `trend_kanit=mevsimsel` olan ürün trend sayılmaz. Onaylanırsa kodu `nihai_rapor.mevsimsel_urun_kodlari` listesinde ayrıca verilir.

Sınırlar ve hesaplar Ajan 1 / Ajan 2 kodundan import edilmez; önceki ajandaki bir hata Ajan 3'e taşınmaz.

## Önceki biçim
Hiçbir öneride ürün bağlantısı, ürün adı veya üretici yoksa #118 alanları (`yerli_marka`, `urun_tipi`, `aktuel_fiyat_bandi_tl`, `trend_gerekcesi`) denetlenir ve `denetimler.trend_kaniti` değeri `calistirilmadi` olur. Ajan 2 katalog alanlarına geçince bu bölüm kaldırılacaktır.
