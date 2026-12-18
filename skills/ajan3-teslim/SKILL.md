---
name: ajan3-teslim
description: Ajan 3 nihai onay raporunu veya docs/mesaj-bicimi.md §4 biçimindeki red zarfını UTF-8 JSON olarak teslim eder.
---

# Ajan 3 - Teslim

## Amaç
Denetim sonucunu iki ondalık hassasiyetli, UTF-8 ve doğrulanabilir JSON dosyaları olarak repoya teslim eder.

## Çıktılar
- Onay: `data/ajan3-onay.json`
- Red: `data/ajan3-red.json`

## Çalıştırma
```bash
"<.venv Python yorumlayıcısı>" src/ajan3_calistir.py --girdi data/ajan2-uretilen.json
```

Windows, macOS ve Linux'ta `.venv` içindeki Python yorumlayıcısını kullanın; sabit kullanıcı yolu veya OS'e özgü ayırıcı/komut kullanmayın.
Komut depo kökünden çalıştırılır; göreli dosya yolları depo köküne göre çözülür. `--simdi` yalnızca sabit zamanlı testlerde kullanılır, canlı Ajan 2 çıktısı için kullanılmaz. İstenirse çıktı yolları açıkça verilebilir:
```bash
"<.venv Python yorumlayıcısı>" src/ajan3_calistir.py --girdi data/ajan2-uretilen.json --cikti data/ajan3-onay.json --red-cikti data/ajan3-red.json
```

## Teslim Kuralları
- JSON geçerli ve okunabilir olmalıdır.
- TL ve benzerlik alanları metinler/dosyalar üzerinde 2 ondalık basamak içerir.
- Red zarfı `durum`, `gonderen_ajan=ajan3`, `hedef_ajan=ajan2`, `zaman_damgasi`, `gerekce` ve `sorunlu_alanlar` alanlarını eksiksiz taşır.
- Gerçek kişi veya PII eklenmez.
- `hata_turu` değerleri: `esik_asimi`, `segment_uyumsuzlugu`, `ham_veri_uyumsuzlugu`, `eksik_alan`, `gecersiz_deger`. Tüm ihlaller tek red zarfında toplanır; yalnızca CPA ihlali varsa `gerekce` §4.3'teki metinle birebir aynıdır.
- Onay zarfında `nihai_rapor.denetimler` hangi denetimlerin çalıştığını gösterir: `cpa_tavani`, `segment_uyumu`, `ham_veri_sirket_csv`, `ham_veri_ajan1` (`gecti` veya girdi verilmediyse `calistirilmadi`).

## Örnek Girdi/Çıktı
Girdi `CMP-OPT-03` için 123.46/80.00 değerini taşırsa çıktı `durum:red` ve `hata_turu:esik_asimi` döner.
