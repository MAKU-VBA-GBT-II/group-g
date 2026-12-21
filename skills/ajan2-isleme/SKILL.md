---
name: ajan2-isleme
description: Doğrulanmış Ajan 1 verisini şirketin geçmiş kampanya verisiyle birleştirir, kanal bazlı CPA'dan bütçe ve dönüşüm tahmini çıkarır, kural tabanlı yeni reklam başlığı ve metni türetir ve rakip metinlere TF-IDF kosinüs benzerliğini hesaplar.
---

# ajan2-isleme: Birleştirme, metin türetme ve benzerlik skoru (Ajan 2)

## Amaç
`ajan2-alma` kontrolünden geçen Ajan 1 mesajını `data/kampanya-simulasyon-g3.csv` (şirket verisi) ile birleştirir ve Ajan 3'e gidecek kampanya önerilerini hesaplar.

## Ne zaman kullanılır?
`ajan2-alma` mesajı kabul ettikten sonra; ya da Ajan 3 bir öneriyi reddedip kanal elenmesini istediğinde yeniden hesaplamak için.

## Kullanılan dosyalar
| Dosya | Rol |
|---|---|
| `data/kampanya-simulasyon-g3.csv` | Şirket verisi (260 satır, 5 kanal × 52 hafta) |
| `src/ajan2_isle.py` | Birleştirme, metin türetme, benzerlik |
| `src/ajan2_calistir.py` | Çalıştırıcı |

## Yöntem
1. **Kanal geçmişi:** Şirket verisinde kanal bazında CPA = Σ `harcama_tl` / Σ `donusum`. Mesajdaki kategorinin kendi geçmiş kanalı `kategori`, diğer kanallar `kanal_geneli` olarak işaretlenir (şirket verisinde her kategori tek bir kanalda çalışmış).
2. **Kanal seçimi:** CPA'sı en düşük `kampanya_sayisi` (varsayılan 3) kanal önerilir.
3. **Fırsat kelimesi:** Şirket verisinde o kategorinin ROAS'ı en yüksek `trend_kelime`'si (örn. `indirim`). **Konu kelimesi:** Ajan 1'in `trend_puani` en yüksek kayıtlarından alınan `trend_kelime`.
4. **Metin türetme (kural/şablon tabanlı):** Kanala göre ton şablonu; konu ve fırsat kelimesi yerleştirilir. Dil modeliyle üretim yapılmaz.
5. **Benzerlik:** Üretilen başlık+metin ile her rakip reklam (başlık+metin) arasında TF-IDF kosinüs benzerliği; en yükseği `benzerlik_skoru` (0–1, 2 basamak). Bu skor **kelime benzerliğidir**, anlamsal benzerlik değildir.
6. **Bütçe:** `toplam_butce` (varsayılan 10.000 TL) kampanyalara eşit bölünür. `beklenen_donusum = max(1, ⌊planlanan_harcama / kanal CPA⌋)`, `simule_cpa_tl = planlanan_harcama / beklenen_donusum`.

7. **Perakende modu (#118):** Ajan 1 kaydı perakendeyse (`hedef_perakendeci`, `yerli_marka`, `urun_tipi`, `aktuel_fiyat_bandi_tl`, `trend_gerekcesi` dolu) her kampanya için sıradaki kayıt kullanılır (`kayıtlar[(i-1) % len]`). Başlık ve metin perakende şablonlarıyla üretilir; çıktının sonuna `yerli_marka`, `urun_tipi`, `aktuel_fiyat_bandi_tl`, `trend_gerekcesi` eklenir. `trend_kanit` `mevsimsel` ise metin "Mevsime uygun bir seçim." der, trend iddiası taşımaz; `canli_trend` ise "Arama ilgisi şu an yükselişte." denir. Perakende olmayan kayıtta davranış eskisi gibidir.
## Parametreler (hepsi isteğe bağlı)
`--toplam_butce 10000` · `--hedef_cpa_max 80` · `--kampanya_sayisi 3` · `--haric_kanallar "Google Ads"` (Ajan 3 reddinden sonra elenecek kanallar)

## Örnek giriş / çıktı
**Giriş:** `data/ornek-ajan1.json` (Moda, TR-Marmara, 3 rakip reklam)
**Komut:** `python src/ajan2_calistir.py --girdi data/ornek-ajan1.json --simdi 2026-11-27T10:30:00Z`
**Çıktı (terminal):**
```
ONAY: 3 kampanya önerisi -> data/ajan2-uretilen.json
  CMP-OPT-01 E-posta    CPA   11.04 TL (tavan 80.00) benzerlik 0.22 geçmiş: kanal_geneli
  CMP-OPT-02 SEO        CPA   29.76 TL (tavan 80.00) benzerlik 0.17 geçmiş: kanal_geneli
  CMP-OPT-03 Google Ads CPA  123.46 TL (tavan 80.00) benzerlik 0.31 geçmiş: kategori
```
Google Ads önerisinin CPA'sı tavanı aşıyor; Ajan 3'ün bunu reddetmesi beklenir. Ajan 3 reddederse `--haric_kanallar "Google Ads"` ile yeniden üretilir (üçüncü aday Meta Ads olur).

## Sınırlamalar
- `kanal_geneli` CPA'ları başka kategorilerin geçmişinden gelir; Moda'nın E-posta ve SEO geçmişi şirket verisinde yoktur.
- Bütçe artışının CPA'yı değiştirmediği varsayılır.
- Şablon metinler sınırlı çeşitlilikte; metin kalitesini Ajan 3 denetler.
- Perakende modunda `trend_kanit` şu an `mevsimsel`'dir (canlı trend verisi yok, `trend_puani` sabit 40); bu yüzden metinler trend iddiası taşımaz.
## Reddetme / durma durumları
- Şirket verisinde gerekli sütunlardan biri yoksa durur ve hata verir.
- `--haric_kanallar` sonrası önerilecek kanal kalmazsa durur.
- Doğrulanmamış (`ajan2-alma`'dan geçmemiş) mesaj işlenmez.

## Üretim kaydı
`Üretim: ajan2-isleme skill'i ile, Claude (claude.ai) — prompt özeti: Ajan 1 verisini şirket verisiyle birleştiren, kanal CPA'sından bütçe ve dönüşüm hesaplayan, kural tabanlı reklam metni türeten ve TF-IDF kosinüs benzerliği hesaplayan Python kodu yazıldı; örnek girdiyle çalıştırıldı.`
