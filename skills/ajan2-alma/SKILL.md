---
name: ajan2-alma
description: Ajan 1'den gelen ürün katalogu mesajını (JSON) işleme almadan önce doğrular; eksik alan, bayat tarih ya da geçersiz değer varsa işi gerekçesiyle reddeder (standart red zarfı).
---

# ajan2-alma: Ajan 1 mesajını doğrulama ve gerekirse reddetme (Ajan 2)

## Amaç
Ajan 2'nin ilk adımı. Ajan 1'in mesajını `docs/mesaj-bicimi.md` §2 sözleşmesine göre kontrol eder. Sorun yoksa mesaj işlemeye (`ajan2-isleme`) geçer; sorun varsa işlenmez ve §4 biçiminde **red zarfı** üretilir.

## Ne zaman kullanılır?
Ajan 2'ye her yeni Ajan 1 mesajı (gerçek çıktı ya da örnek dosya) geldiğinde, işlemeden önce.

## Kullanılan dosyalar
| Dosya | Rol |
|---|---|
| `data/ajan1-cikti.json` | Girdi (Ajan 1 gerçek çıktısı) |
| `src/ajan2_dogrula.py` | Doğrulama ve red zarfı kodu |
| `src/ajan2_calistir.py` | Çalıştırıcı |
| `data/ajan2-red.json` | Red çıktısı (sorun varsa) |

## Adım adım talimat
1. Girdi dosyasını JSON olarak oku. JSON bozuksa `zarf_hatasi` ile reddet.
2. Zarfı kontrol et: `durum = "onay"`, `gonderen_ajan = "ajan1"`, `hedef_ajan = "ajan2"`, `katalog_urunleri` boş olmayan bir liste (geçiş döneminde `veriler` de kabul edilir).
3. Her üründe şu alanlar dolu olmalı: `uretici`, `urun_adi`, `urun_tipi`, `urun_url`, `toplama_zamani`.
4. Fiyatı kontrol et: `fiyat_tl` sıfırdan büyük bir sayı ya da `null` olmalı; `null` ise `fiyat_notu` (`fiyat yok`) yazılmalı. Fiyat uydurulmaz.
5. Trend alanlarını kontrol et: `trend_artis_yuzdesi` sayı ya da `null`; sayı varsa `trend_tarihi` de dolu olmalı. Trend alanlarının boş olması **bu adımda red sebebi değildir**: boş ürünler `ajan2-isleme` adımında elenir, hiçbirinde trend yoksa orada red verilir.
6. Güncelliği kontrol et: `toplama_zamani` 48 saatten eski olamaz, gelecekte de olamaz; biçim `YYYY-MM-DDTHH:MM:SSZ`.
7. Zarfta aktüel fiyat bandı varsa (`aktuel_fiyat_min_tl`, `aktuel_fiyat_max_tl`) sayı olmalı ve alt sınır üst sınırı geçmemeli.
8. Tek bir sorun bile varsa mesajın tamamı reddedilir; tüm sorunlar `sorunlu_alanlar` listesine yazılır.

## Çalıştırma
Deponun kök klasöründe:
```bash
python src/ajan2_calistir.py --girdi data/ajan1-cikti.json
```
`--simdi YYYY-MM-DDTHH:MM:SSZ` yalnızca eski tarihli örnek dosyaları test etmek içindir; gerçek kullanımda verilmez.

## Örnek giriş / çıktı
**Giriş:** Bir üründe `urun_url` boş, bir başkasında `toplama_zamani` sekiz gün eski.
**Çıktı (terminal):**
```
RED: Girdide zorunlu alanlar eksik ve veri güncelliğini yitirmiş. (2 sorun) -> data/ajan2-red.json
  - Vicco Kadın Kışlık Bot | urun_url | eksik_alan: urun_url alanı boş veya null bırakılamaz.
  - https://www.dagi.com.tr/dagi-polar-üst | toplama_zamani | bayat_veri: Veri toplama_zamani 48 saatten daha eski olamaz.
```
**Çıktı (dosya):** `durum: "red"`, `gonderen_ajan: "ajan2"`, `hedef_ajan: "ajan1"`, `gerekce`, `sorunlu_alanlar` (`kayit_id`, `alan`, `hata_turu`, `mesaj`).

## Reddetme durumları
`hata_turu` değerleri ve anlamları:
- `eksik_alan`: zorunlu alan boş ya da null
- `bayat_veri` / `gelecek_zaman`: `toplama_zamani` 48 saatten eski ya da gelecekte
- `gecersiz_deger`: fiyat, artış yüzdesi, fiyat bandı ya da zaman biçimi geçersiz
- `zarf_hatasi`: zarf alanları ya da JSON bozuk

Reddedilen mesaj düzeltilmeden işlenmez, Ajan 2 veriyi kendisi "tamir etmez".

## Üretim kaydı
`Üretim: ajan2-alma skill'i ile, Claude (claude.ai) — prompt özeti: Ajan 1 ürün katalogu girdisini mesaj-bicimi.md sözleşmesine göre doğrulayan ve standart red zarfı üreten kod yazıldı; eksik bağlantı ve bayat tarih içeren bozuk örnekle red testi yapıldı.`
