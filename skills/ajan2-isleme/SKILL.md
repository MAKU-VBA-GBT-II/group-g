---
name: ajan2-isleme
description: Doğrulanmış Ajan 1 katalogundaki ürünleri son 7 günlük arama artışına göre sıralar, fiyat bandına uymayan ve trend kanıtı olmayan ürünleri eler, her öneriye gerçek sayıyla gerekçe yazar. Ajan 3 bir ürünü reddederse yerine başka ürün seçer.
---

# ajan2-isleme: Trende göre ürün seçimi ve sıralama (Ajan 2)

## Amaç
`ajan2-alma` kontrolünden geçen Ajan 1 mesajındaki yerli üretici katalog ürünlerini arama artışına göre sıralar ve Ajan 3'e gidecek ürün önerilerini hazırlar (#131, #135, #136, #138).

## Ne zaman kullanılır?
`ajan2-alma` mesajı kabul ettikten sonra; ya da Ajan 3 bir ürünü reddedip yerine başkasını istediğinde yeniden seçmek için.

## Kullanılan dosyalar
| Dosya | Rol |
|---|---|
| `data/ajan1-cikti.json` | Girdi: `katalog_urunleri` ve trend alanları |
| `src/ajan2_isle.py` | Eleme, sıralama, gerekçe |
| `src/ajan2_calistir.py` | Çalıştırıcı |

## Yöntem
1. **Adaylar:** Ajan 1'in `katalog_urunleri` listesindeki bütün ürünler.
2. **Eleme:** Şu ürünler önerilmez: `trend_artis_yuzdesi` boş olan; artışı sıfır ya da negatif olan (ya da `--min_artis` eşiğinin altında kalan); fiyatı bilinmeyen (`fiyat_tl` null); zarftaki aktüel fiyat bandının (`aktuel_fiyat_min_tl` – `aktuel_fiyat_max_tl`) dışında kalan; Ajan 3'ün reddettiği (`--haric_urunler`).
3. **Sıralama:** Ürün tipleri `trend_artis_yuzdesi` değerine göre büyükten küçüğe sıralanır. Her tipten tek ürün seçilir; aynı tipte birden fazla aday varsa henüz seçilmemiş bir üreticinin ürünü tercih edilir, sonra düşük fiyat. Tip sayısı `--oneri_sayisi` değerine yetmezse kalan en iyi ürünlerle tamamlanır.
4. **Gerekçe:** Her öneriye ürüne özel `trend_gerekcesi` yazılır; gerçek yüzde ve tarih içerir: "Kadın bot aramaları son 7 günde %52 arttı (2026-12-28 itibarıyla). Vicco kataloğunda 1260.00 TL, aktüel bandın (150–1500 TL) içinde." Yüzde en yakın tam sayıya yuvarlanır (51.9 → `%52`). Sayı uydurulmaz; artışı Ajan 2 hesaplamaz, Ajan 1'den gelen değeri kullanır, Ajan 3 bağımsız olarak yeniden hesaplar.
5. **Trend verisi yoksa:** Hiçbir üründe `trend_artis_yuzdesi` yoksa öneri onaylanmaz; `trend_verisi_alinamadi` gerekçeli red zarfı (Ajan 2 → Ajan 1) yazılır. Eleme sonrası uygun ürün kalmazsa `uygun_urun_yok` döner. Boş liste onaylanmaz.
6. **Ürün değiştirme:** Ajan 3 bir ürünü reddederse o ürünün `urun_url` bağlantısı `--haric_urunler` ile verilir; Ajan 2 yerine uygun başka bir ürün seçer.

## Parametreler (hepsi isteğe bağlı)
`--oneri_sayisi 5` · `--min_artis` (önerilecek ürünün en az artışı, %; verilmezse `config.json` / `config.example.json` içindeki `trend_min_artis_yuzdesi` = `10.0` okunur) · `--haric_urunler <urun_url> [<urun_url> ...]` (Ajan 3'ün reddettiği ürünler)

## Örnek giriş / çıktı
**Giriş:** Dört ürün; artışlar Kadın Bot %51,9, Polar %37,7, Pijama %20,0, Terlik %3,3; hepsi 150–1500 TL bandında.
**Komut:** `python src/ajan2_calistir.py --girdi data/ajan1-cikti.json`
**Çıktı (terminal):**
```
ONAY: 4 ürün önerisi -> data/ajan2-uretilen.json
  1. Vicco        Kadın Bot       1260.00 TL  artış +51.9% (2026-12-28)
  2. Dagi         Polar            900.00 TL  artış +37.7% (2026-12-28)
  3. Anıl         Pijama           880.00 TL  artış +20.0% (2026-12-28)
  4. Ceyo         Terlik           650.00 TL  artış +3.3% (2026-12-28)
```
Ajan 3 birinci ürünü reddederse `--haric_urunler` ile yeniden üretilir; liste Polar, Pijama ve Terlik ile devam eder.

## Sınırlamalar
- Trend artışı yalnızca Ajan 1'in verdiği sayıya dayanır; Ajan 1 trend alanlarını göndermemişse Ajan 2 öneri üretemez ve red döner.
- Artış ürün tipine aittir, ürüne değil: aynı tipteki bütün ürünler aynı artışı taşır. Aynı tipten tek ürün seçilmesinin sebebi budur.
- Fiyatı olmayan ürünler, fiyat bandına uygunluğu doğrulanamadığı için önerilmez.
- `--min_artis` verilmezse ayar dosyasındaki (`config.json` / `config.example.json`) `trend_min_artis_yuzdesi` (**%10**) değeri okunur; Ajan 2 ve Ajan 3 aynı değeri kullanır. Eşik altındaki ürünler listeyi doldurmak için eklenmez; eşiği geçen ürün kalmazsa sonuçta açıkça belirtilir.

## Reddetme / durma durumları
- `trend_verisi_alinamadi`: hiçbir üründe trend artışı yok.
- `uygun_urun_yok`: eleme sonrası ürün kalmadı (trendi olmayan, yükselmeyen, fiyatsız, bant dışı ya da reddedilmiş ürünler).
- Doğrulanmamış (`ajan2-alma`'dan geçmemiş) mesaj işlenmez.

## Üretim kaydı
`Üretim: ajan2-isleme skill'i ile, Claude (claude.ai) — prompt özeti: Ajan 1 katalog ürünlerini arama artışına göre sıralayan, fiyat bandı ve trend kanıtıyla eleyen, gerçek sayıyla gerekçe yazan ve reddedilen ürünün yerine başkasını seçen Python kodu yazıldı; #136 tablosundaki sayılarla (%52, %38, %3) test edildi.`
