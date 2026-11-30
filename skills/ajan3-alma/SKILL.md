---
name: ajan3-alma
description: Ajan 2'den gelen kampanya öneri JSON zarfını docs/mesaj-bicimi.md sözleşmesine göre doğrular.
---

# Ajan 3 - Alma

## Amaç
Ajan 3 girdisini bağımsız ve deterministik biçimde alır; üst zarfı, zorunlu alanları, tarihleri ve kampanya sayısal değerlerini kontrol eder.

## Girdi ve çıktı
- Girdi: `data/ajan2-uretilen.json` veya `data/ornek-ajan2.json`
- Sözleşme: `docs/mesaj-bicimi.md` §3 ve §4
- Çıktı: Geçerli girdiler işleme geçer; hatalı girdiler standart red zarfı üretilir.

## Kurallar
- Üst zarf `durum=onay`, `gonderen_ajan=ajan2`, `hedef_ajan=ajan3` olmalıdır.
- Zorunlu kampanya alanları boş olamaz.
- `uretim_zamani` ve `zaman_damgasi` ISO 8601 UTC biçiminde olmalı ve 48 saatten eski olmamalıdır.
- `beklenen_donusum > 0`; benzerlik 0–1 aralığında; TL değerleri pozitiftir.
- `simule_cpa_tl`, `planlanan_harcama_tl / beklenen_donusum` işleminden 0.01 TL toleransıyla hesaplanmalıdır.

## Örnek
```bash
python src/ajan3_calistir.py --girdi data/ornek-ajan2.json --simdi 2026-11-27T10:30:00Z
```

## Reddetme
Eksik alan, bozuk zarf, bayat tarih, yinelenen kampanya kodu veya tutarsız CPA girdisi işleme alınmaz.
