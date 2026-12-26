---
name: ajan3-alma
description: Ajan 2'den gelen ürün önerisi JSON zarfının yapısını ve güncelliğini denetler, ham veri dosyalarını okur.
---

# Ajan 3 - Alma

## Amaç
Ajan 2 zarfını ve karşılaştırmada kullanılacak ham verileri alır. Bozuk ya da eski girdi işlemeye geçmez.

## Girdiler
- `--girdi`: Ajan 2 çıktısı
- `--ajan1`: Ajan 1 çıktısı (`veriler` ve `katalog_urunleri`)
- `--trend`: günlük arama ilgisi; varsayılan `data/trend-gunluk.csv`. Dosya yoksa trend verisi yok sayılır.
- `data/yerli-ureticiler.csv`: yerli üretici listesi; Ajan 1 ile ortaktır ve her zaman okunur.

Okunamayan dosya açık bir `HATA:` mesajıyla durur; sessizce atlanmaz.

## Kurallar
- Üst zarf `durum=onay`, `gonderen_ajan=ajan2`, `hedef_ajan=ajan3` olmalıdır.
- `oneri_id`, `kaynak`, `uretim_zamani`, `zaman_damgasi` ve `onerilen_kampanyalar` boş olamaz.
- Zamanlar ISO 8601 UTC biçiminde olmalı, gelecekte ya da 48 saatten eski olmamalıdır.
- Her önerinin `kampanya_kodu` dolu ve benzersiz olmalıdır.

## Çalıştırma
```bash
"<.venv Python yorumlayıcısı>" src/ajan3_calistir.py --girdi <ajan2 çıktısı> --ajan1 <ajan1 çıktısı>
```

Windows, macOS ve Linux'ta `.venv` içindeki Python yorumlayıcısını kullanın; sabit kullanıcı yolu, `python`/`python3` varsayımı veya işletim sistemine özel ayraç kullanmayın. Komut depo kökünden çalıştırılır; göreli yollar depo köküne göre çözülür. `--simdi` yalnızca sabit saatli testler içindir.

## Reddetme
Bozuk zarf, eksik alan, eski tarih veya yinelenen kod standart red zarfı üretir (`hedef_ajan=ajan2`).
