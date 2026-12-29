---
name: ajan2-teslim
description: Ajan 2'nin seçtiği ürün önerilerini docs/mesaj-bicimi.md'deki "Ajan 2 → Ajan 3" zarfı biçiminde (alan sırası, gerekçe, ürün bağlantısı) JSON olarak yazar ve Ajan 3'e teslim eder.
---

# ajan2-teslim: Çıktıyı sözleşmeye uygun yazma ve Ajan 3'e teslim (Ajan 2)

## Amaç
`ajan2-isleme` sonucunu `docs/mesaj-bicimi.md` §3 zarfına koyar ve `data/` altına yazar. Ajan 3 bu dosyayı Ajan 2'yi beklemeden okuyabilmelidir.

## Ne zaman kullanılır?
İşleme tamamlandığında; ayrıca Ajan 3 bir ürünü reddedip yerine başkasını istediğinde (yeniden teslim).

## Kullanılan dosyalar
| Dosya | Rol |
|---|---|
| `src/ajan2_isle.py` (`json_yaz`) | UTF-8 JSON yazar |
| `src/ajan2_calistir.py` | Çalıştırıcı |
| `data/ajan2-uretilen.json` | Teslim edilen çıktı (Ajan 3'ün girdisi) |
| `data/ajan2-red.json` | Red çıktısı (alma ya da işleme reddederse) |

## Çıktı biçim kuralları
- Üst alanlar: `durum: "onay"`, `gonderen_ajan: "ajan2"`, `hedef_ajan: "ajan3"`, `zaman_damgasi`, `oneri_id`, `kaynak`, `uretim_zamani`, `aktuel_fiyat_min_tl` ve `aktuel_fiyat_max_tl` (Ajan 1 zarfında varsa), `onerilen_urunler`.
- Her öneride şu 10 alan, bu sırayla: `sira, uretici, urun_adi, urun_tipi, fiyat_tl, urun_url, trend_kanit, trend_artis_yuzdesi, trend_tarihi, trend_gerekcesi`.
- `sira` 1'den başlar; en yüksek arama artışı en üstte. `trend_kanit` şu an daima `canli_trend`.
- `trend_artis_yuzdesi` Ajan 1'den geldiği gibi (1 ondalık) taşınır; `trend_gerekcesi` içinde gerçek yüzde ve tarih yazar.
- `urun_url` öneriyi tanımlayan anahtardır: Ajan 3 ürünü bu bağlantıyla reddeder, Ajan 2 reddedilen ürünü bu bağlantıyla dışarıda bırakır.
- Her mesajda `kaynak` ve `uretim_zamani` zorunludur; zaman damgası UTC, `YYYY-MM-DDTHH:MM:SSZ`.
- UTF-8, Türkçe karakterler olduğu gibi (kaçışsız) yazılır; `_` ile başlayan iç alanlar çıktıya girmez.

## Adım adım talimat
1. `ajan2-alma` ve `ajan2-isleme` başarıyla tamamlanmış olmalı.
2. `python src/ajan2_calistir.py` ile çıktıyı üret (varsayılan: `data/ajan2-uretilen.json`).
3. Çıktıyı kontrol et: alan sırası, her önerinin `urun_url` ve `trend_artis_yuzdesi` alanı dolu, sıra artışa göre azalan.
4. Dosyayı Ajan 3'ün okuyacağı yere (`data/`) bırak; mesajı değiştirme.
5. Ajan 3 bir ürünü reddederse: reddedilen ürünlerin `urun_url` değerlerini `--haric_urunler` ile ver ve yeniden teslim et.

## Örnek giriş / çıktı
**Giriş:** `ajan2-isleme` çıktısı (4 ürün)
**Çıktı (dosyadan kesit):**
```json
{
  "sira": 1,
  "uretici": "Vicco",
  "urun_adi": "Vicco Kadın Kışlık Bot",
  "urun_tipi": "Kadın Bot",
  "fiyat_tl": 1260.0,
  "urun_url": "https://www.vicco.com.tr/vicco-kadin-kislik-bot",
  "trend_kanit": "canli_trend",
  "trend_artis_yuzdesi": 51.9,
  "trend_tarihi": "2026-12-28",
  "trend_gerekcesi": "Kadın bot aramaları son 7 günde %52 arttı (2026-12-28 itibarıyla). Vicco kataloğunda 1260.00 TL, aktüel bandın (150–1500 TL) içinde."
}
```

## Reddetme durumları
- `ajan2-alma` ya da `ajan2-isleme` red verdiyse (red zarfı varsa) teslim yapılmaz; red zarfı Ajan 1'e döner.
- Önerilerden birinde `urun_url`, `trend_artis_yuzdesi` ya da `trend_tarihi` boşsa dosya Ajan 3'e verilmez.
- Çıktıya sözleşmede olmayan alan eklenmez; eklemek gerekirse önce `docs/mesaj-bicimi.md` ekiple güncellenir.

## Üretim kaydı
`Üretim: ajan2-teslim skill'i ile, Claude (claude.ai) — prompt özeti: Ajan 2 ürün önerilerini mesaj-bicimi.md §3 zarfına uygun, ürün bağlantısı ve gerçek trend gerekçesiyle JSON olarak yazan kod ve kontrol listesi hazırlandı; çıktı sözleşmeye göre otomatik doğrulandı.`
