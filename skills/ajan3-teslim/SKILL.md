---
name: ajan3-teslim
description: Ajan 3 onay raporunu veya docs/mesaj-bicimi.md §4 biçimindeki red zarfını UTF-8 JSON olarak teslim eder.
---

# Ajan 3 - Teslim

## Çıktılar
- Onay: `--cikti` (varsayılan `data/ajan3-onay.json`), `hedef_ajan=kullanici`
- Red: `--red-cikti` (varsayılan `data/ajan3-red.json`), `hedef_ajan=ajan2`

## Çalıştırma
```bash
"<.venv Python yorumlayıcısı>" src/ajan3_calistir.py --girdi <ajan2 çıktısı> --ajan1 <ajan1 çıktısı> --cikti <onay dosyası> --red-cikti <red dosyası>
```

Windows, macOS ve Linux'ta `.venv` içindeki Python yorumlayıcısını kullanın; sabit kullanıcı yolu, `python`/`python3` varsayımı veya işletim sistemine özel ayraç kullanmayın. Komut depo kökünden çalıştırılır; göreli yollar depo köküne göre çözülür. `--simdi` yalnızca sabit saatli testler içindir.

## Teslim Kuralları
- Fiyat ve yüzde alanları 2 ondalık basamakla yazılır.
- Red zarfı `durum`, `gonderen_ajan`, `hedef_ajan`, `zaman_damgasi`, `gerekce` ve `sorunlu_alanlar` alanlarını eksiksiz taşır.
- Ürün denetimindeki `hata_turu` değerleri: `segment_uyumsuzlugu`, `ham_veri_uyumsuzlugu`, `trend_kaniti_yok`, `eksik_alan`, `gecersiz_deger`, `yinelenen_kayit`.
- Onayda `nihai_rapor` şu alanları taşır: `toplam_urun`, `onaylanan_urunler`, `mevsimsel_urunler`, `denetimler`.
- `denetimler` hangi denetimlerin çalıştığını gösterir: `segment_uyumu`, `katalog_eslesmesi`, `trend_kaniti` (`gecti`; `--ajan1` verilmediyse katalog için `calistirilmadi`).
- Gerçek kişi veya PII eklenmez.
