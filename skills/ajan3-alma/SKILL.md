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
- Komutlar depo kök dizininden çalıştırılır; `data/...` gibi göreli yollar depo köküne göre çözülür.
- Standart red çıktısı `data/ajan3-red.json` dosyasına yazılır.

## Kurallar
- Üst zarf `durum=onay`, `gonderen_ajan=ajan2`, `hedef_ajan=ajan3` olmalıdır.
- Zorunlu kampanya alanları boş olamaz.
- `uretim_zamani` ve `zaman_damgasi` ISO 8601 UTC biçiminde olmalı ve 48 saatten eski olmamalıdır.
- `beklenen_donusum > 0`; benzerlik 0–1 aralığında; TL değerleri pozitiftir.
- `simule_cpa_tl`, `planlanan_harcama_tl / beklenen_donusum` işleminden 0.01 TL toleransıyla hesaplanmalıdır.

## Örnek
```bash
"<.venv Python yorumlayıcısı>" src/ajan3_calistir.py --girdi data/ajan2-uretilen.json
```

Windows, macOS ve Linux'ta Python çağrısı işletim sistemine göre `.venv` içindeki yorumlayıcıyla yapılmalıdır. Sabit kullanıcı yolları, `python`/`python3` varsayımı veya Windows `\` ayracı kullanmayın.
`--simdi` yalnızca sabit saatli testlerde kullanılır; gerçek Ajan 2 çıktısının güncellik denetiminde bu seçeneği vermeyin.

## Reddetme
Eksik alan, bozuk zarf, bayat tarih, yinelenen kampanya kodu veya tutarsız CPA girdisi işleme alınmaz.
