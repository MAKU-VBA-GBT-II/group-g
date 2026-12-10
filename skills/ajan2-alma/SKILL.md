---
name: ajan2-alma
description: Ajan 1'den gelen web verisi mesajını (JSON) işleme almadan önce doğrular; eksik alan, bayat tarih, geçersiz değer ya da şirket verisiyle eşleşmeyen kategori varsa işi gerekçesiyle reddeder (standart red zarfı).
---

# ajan2-alma: Ajan 1 mesajını doğrulama ve gerekirse reddetme (Ajan 2)

## Amaç
Ajan 2'nin ilk adımı. Ajan 1'in mesajını `docs/mesaj-bicimi.md` §2 sözleşmesine göre kontrol eder. Sorun yoksa mesaj işlemeye (`ajan2-isleme`) geçer; sorun varsa işlenmez ve §4 biçiminde **red zarfı** üretilir.

## Ne zaman kullanılır?
Ajan 2'ye her yeni Ajan 1 mesajı (gerçek çıktı ya da `data/ornek-ajan1.json`) geldiğinde, işlemeden önce.

## Kullanılan dosyalar
| Dosya | Rol |
|---|---|
| `data/ajan1-cikti.json` | Girdi (Ajan 1 gerçek çıktısı; red testi için `data/ornek-ajan1-bozuk.json`) |
| `data/kampanya-simulasyon-g3.csv` | Geçerli kategori ve bölge listesi için |
| `src/ajan2_dogrula.py` | Doğrulama ve red zarfı kodu |
| `src/ajan2_calistir.py` | Çalıştırıcı |
| `data/ajan2-red.json` | Red çıktısı (sorun varsa) |

## Adım adım talimat
1. Girdi dosyasını JSON olarak oku. JSON bozuksa `zarf_hatasi` ile reddet.
2. Zarfı kontrol et: `durum = "onay"`, `gonderen_ajan = "ajan1"`, `hedef_ajan = "ajan2"`, `toplam_kayit` gelen kayıt sayısına eşit, `veriler` boş değil.
3. Her kayıtta 11 zorunlu alanın hepsi dolu olmalı: `reklam_id, kaynak, uretim_zamani, kategori, hedef_bolge, reklam_baslik, reklam_metni, reklam_formati, trend_kelime, trend_puani, tahmini_rakip_cpa_tl`.
4. Değerleri kontrol et: `kaynak` ∈ {Meta Ad Library, Google Trends}; `reklam_formati` ∈ {Metin, Gorsel, Video}; `trend_puani` 0–100 tam sayı; `tahmini_rakip_cpa_tl` > 0; `uretim_zamani` `YYYY-MM-DDTHH:MM:SSZ` biçiminde.
5. Güncelliği kontrol et: `uretim_zamani` 48 saatten eski olamaz, gelecekte de olamaz.
6. Eşleşmeyi kontrol et: `kategori` ve `hedef_bolge` şirket verisinde bulunmalı; mesajdaki tüm kayıtlar tek kategoride olmalı.
7. Tek bir sorun bile varsa mesajın tamamı reddedilir; tüm sorunlar `sorunlu_alanlar` listesine yazılır.

## Çalıştırma
Deponun kök klasöründe:
```bash
python src/ajan2_calistir.py --girdi data/ornek-ajan1-bozuk.json --simdi 2026-11-27T10:30:00Z
```
`--simdi` sadece örnek dosyaları test etmek içindir (örnek mesajlar 27 Kasım tarihli, gerçek kullanımda verilmez).

## Örnek giriş / çıktı
**Giriş:** `data/ornek-ajan1-bozuk.json` (2. kayıtta `trend_puani` null, 3. kayıtta `uretim_zamani` 7 gün eski)
**Çıktı (terminal):**
```
RED: Girdide zorunlu alanlar eksik ve veri güncelliğini yitirmiş. (2 sorun) -> data/ajan2-red.json
  - RAD-202611-002 | trend_puani | eksik_alan: trend_puani alanı boş veya null bırakılamaz.
  - RAD-202611-003 | uretim_zamani | bayat_veri: Veri uretim_zamani 48 saatten daha eski olamaz.
```
**Çıktı (dosya):** `durum: "red"`, `gonderen_ajan: "ajan2"`, `hedef_ajan: "ajan1"`, `gerekce`, `sorunlu_alanlar` (`kayit_id`, `alan`, `hata_turu`, `mesaj`). Örnek: `data/ornek-ajan2-red.json`.

## Reddetme durumları
`hata_turu` değerleri ve anlamları:
- `eksik_alan`: zorunlu alan boş ya da null
- `bayat_veri` / `gelecek_zaman`: `uretim_zamani` 48 saatten eski ya da gelecekte
- `gecersiz_deger`: kaynak, format, puan, CPA ya da zaman biçimi geçersiz
- `bilinmeyen_kategori` / `bilinmeyen_bolge`: şirket verisinde karşılığı yok
- `karisik_kategori`: mesajda birden fazla kategori var
- `kayit_sayisi_uyusmuyor`, `zarf_hatasi`: zarf alanları ya da JSON bozuk

Reddedilen mesaj düzeltilmeden işlenmez, Ajan 2 veriyi kendisi "tamir etmez".

## Üretim kaydı
`Üretim: ajan2-alma skill'i ile, Claude (claude.ai) — prompt özeti: mesaj-bicimi.md sözleşmesine göre Ajan 1 girdisini doğrulayan ve standart red zarfı üreten kod yazıldı; eksik alan ve bayat tarih içeren bozuk örnekle red testi yapıldı.`
