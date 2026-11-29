---
name: ajan2-teslim
description: Ajan 2'nin hesapladığı kampanya önerilerini docs/mesaj-bicimi.md'deki "Ajan 2 → Ajan 3" zarfı biçiminde (alan sırası, 2 ondalık, tutarlılık kuralları) JSON olarak yazar ve Ajan 3'e teslim eder.
---

# ajan2-teslim: Çıktıyı sözleşmeye uygun yazma ve Ajan 3'e teslim (Ajan 2)

## Amaç
`ajan2-isleme` sonucunu `docs/mesaj-bicimi.md` §3 zarfına koyar, biçim kurallarını uygulayıp `data/` altına yazar. Ajan 3 bu dosyayı Ajan 2'yi beklemeden okuyabilmelidir.

## Ne zaman kullanılır?
İşleme tamamlandığında; ayrıca Ajan 3 bir öneriyi reddedip yeni öneri istediğinde (yeniden teslim).

## Kullanılan dosyalar
| Dosya | Rol |
|---|---|
| `src/ajan2_isle.py` (`json_yaz`) | Biçimli JSON yazar |
| `src/ajan2_calistir.py` | Çalıştırıcı |
| `data/ajan2-uretilen.json` | Teslim edilen çıktı (Ajan 3'ün girdisi) |
| `data/ornek-ajan2.json` | Ortak örnek (sözleşme referansı) |

## Çıktı biçim kuralları
- Üst alanlar: `durum: "onay"`, `gonderen_ajan: "ajan2"`, `hedef_ajan: "ajan3"`, `zaman_damgasi`, `oneri_id`, `kaynak`, `uretim_zamani`, `onerilen_kampanyalar`.
- Her kampanyada şu 11 alan, bu sırayla: `kampanya_kodu, kanal, kategori, hedef_bolge, uretilmis_baslik, uretilmis_metin, benzerlik_skoru, planlanan_harcama_tl, beklenen_donusum, simule_cpa_tl, hedef_cpa_max`.
- `benzerlik_skoru` 0–1 arası; `planlanan_harcama_tl`, `simule_cpa_tl`, `hedef_cpa_max`, `benzerlik_skoru` dosyada **tam 2 ondalık basamakla** yazılır (`80.00`, `0.22`).
- `beklenen_donusum` 0'dan büyük tam sayı; `simule_cpa_tl = planlanan_harcama_tl / beklenen_donusum` (2 basamak).
- Her mesajda `kaynak` ve `uretim_zamani` zorunludur; zaman damgası UTC, `YYYY-MM-DDTHH:MM:SSZ`.
- UTF-8, Türkçe karakterler olduğu gibi (kaçışsız) yazılır.

## Adım adım talimat
1. `ajan2-alma` ve `ajan2-isleme` başarıyla tamamlanmış olmalı.
2. `python src/ajan2_calistir.py` ile çıktıyı üret (varsayılan: `data/ajan2-uretilen.json`).
3. Çıktıyı kontrol et: alan sırası, 2 ondalık, `simule_cpa_tl = harcama / dönüşüm`, `benzerlik_skoru` 0–1.
4. Dosyayı Ajan 3'ün okuyacağı yere (`data/`) bırak; mesajı değiştirme.
5. Ajan 3 `simule_cpa_tl > hedef_cpa_max` diye reddederse: reddedilen kanalı `--haric_kanallar` ile ele ve yeniden teslim et.

## Örnek giriş / çıktı
**Giriş:** `ajan2-isleme` çıktısı (3 kampanya)
**Çıktı (dosyadan kesit):**
```json
{
  "kampanya_kodu": "CMP-OPT-01",
  "kanal": "E-posta",
  "kategori": "Moda",
  "hedef_bolge": "TR-Marmara",
  "uretilmis_baslik": "Size Özel Kışlık Bot İndirim Duyurusu",
  "uretilmis_metin": "Sizin için seçtik: Kışlık Bot ürünlerinde PrimeBee indirim fırsatı. Bu avantajı kaçırmamak için bağlantıya tıklayın.",
  "benzerlik_skoru": 0.22,
  "planlanan_harcama_tl": 3333.33,
  "beklenen_donusum": 302,
  "simule_cpa_tl": 11.04,
  "hedef_cpa_max": 80.00
}
```

## Reddetme durumları
- `ajan2-alma` reddettiyse (red zarfı varsa) teslim yapılmaz; red zarfı Ajan 1'e döner.
- Zorunlu alan eksikse ya da `simule_cpa_tl` ile `harcama/dönüşüm` uyuşmuyorsa dosya Ajan 3'e verilmez.
- Çıktıya sözleşmede olmayan alan eklenmez; eklemek gerekirse önce `docs/mesaj-bicimi.md` ekiple güncellenir.

## Üretim kaydı
`Üretim: ajan2-teslim skill'i ile, Claude (claude.ai) — prompt özeti: Ajan 2 çıktısını mesaj-bicimi.md §3 zarfına uygun, 2 ondalık ve tutarlılık kurallarıyla JSON olarak yazan kod ve kontrol listesi hazırlandı; çıktı sözleşmeye göre otomatik doğrulandı.`
