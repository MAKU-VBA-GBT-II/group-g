---
name: ajan1-teslim
description: "PrimeBee (Grup G) Ajan 1 çıktısını `docs/mesaj-bicimi.md` (Ajan 1 -> Ajan 2) JSON zarf şemasına göre doğrular ve geçerliyse `data/ajan1-cikti.json` dosyasına yazar; hata hâlinde standart red zarfı üretir."
---

# Ajan 1 — Sözleşme Doğrulama ve Teslim (ajan1-teslim)

## Amaç Cümlesi
Bu skill, `ajan1-isleme` aşamasından çıkan normalize edilmiş piyasa ve reklam verilerini `docs/mesaj-bicimi.md` (§2 Ajan 1 -> Ajan 2) sözleşmesine göre doğrulamak ve Ajan 2'nin doğrudan tüketebileceği geçerli JSON zarfını teslim etmektir.

## Ne İşe Yarar?
- Üst zarf alanlarını (`durum`, `gonderen_ajan="ajan1"`, `hedef_ajan="ajan2"`, `zaman_damgasi`, `kategori`, `toplam_kayit`, `veriler`) oluşturur.
- `veriler` dizisindeki her kayıt için 11 zorunlu alanın (`reklam_id`, `kaynak`, `uretim_zamani`, `kategori`, `hedef_bolge`, `reklam_baslik`, `reklam_metni`, `reklam_formati`, `trend_kelime`, `trend_puani`, `tahmini_rakip_cpa_tl`) varlığını ve tipini denetler.
- Her kayıt için `kaynak` ve ISO 8601 UTC biçimindeki (`YYYY-MM-DDTHH:MM:SSZ`) `uretim_zamani` zorunluluğunu kontrol eder.
- Doğrulama başarısız olursa `docs/mesaj-bicimi.md` §4 biçiminde standart `durum: "red"` zarfı ve `sorunlu_alanlar` listesi üretir.
- Geçerli JSON çıktısını UTF-8 kodlamasıyla `data/ajan1-cikti.json` (veya `--cikti` ile verilen yol) konumuna kaydeder.

## Çıktı Formatı Kuralları
```json
{
  "durum": "onay",
  "gonderen_ajan": "ajan1",
  "hedef_ajan": "ajan2",
  "zaman_damgasi": "2026-11-29T12:15:00Z",
  "kategori": "Moda",
  "toplam_kayit": 4,
  "veriler": [ ... ]
}
```
- Dosya UTF-8, `ensure_ascii=False`, `indent=2` ile yazılır.
- `toplam_kayit` değeri `len(veriler)` ile birebir eşleşmelidir.

## Perakende Modu Teslim (#118)
- Zarf, `docs/mesaj-bicimi.md` §2.1 zorunlu alanlarına ek olarak §2.3'teki alanları taşır (`hedef_perakendeci`, `aktuel_fiyat_min_tl/max_tl`, `elenen_trendler`, `elenen_urun_tipleri`).
- Bant içinde yerli marka ürünü yoksa `segment_uyumsuzlugu` gerekçeli red zarfı yazılır.

## Reddetme Durumları
1. **Boş Veri Listesi:** `veriler` boşsa `durum: "red"`, `hata_turu: "bos_veri"` döner.
2. **Eksik Zorunlu Alan:** 11 zorunlu alandan biri `None` veya boş metinse `hata_turu: "eksik_alan"` ile reddedilir.
3. **Biçim / Aralık Hatası:** `uretim_zamani` UTC ISO 8601 değilse, `trend_puani` `[0, 100]` dışındaysa veya `tahmini_rakip_cpa_tl <= 0` ise `durum: "red"` zarfı üretilir.

## Kullanılan Dosyalar ve Kaynaklar
- `src/ajan1_toplayici.py` — `zarf_olustur_ve_dogrula`, `_zarf_yaz`, `_yol_coz`, `calistir` fonksiyonları
- `docs/mesaj-bicimi.md` — Ortak Mesaj Biçimi ve Sözleşmesi (v1.0)
- `data/ornek-ajan1.json` — Referans örnek Ajan 1 çıktısı
- `data/ajan1-cikti.json` — Canlı tarayıcı çalıştırmasından üretilen varsayılan çıktı (`--cikti` ile göreceli `runs/<oturum-id>/...` yollarına da yazılabilir)

## Çalıştırma Ortamı (Windows · macOS · Linux)
- Kurulum tek komuttur: depo kökünde `baslat.py --sadece-kur` → izole `.venv`, `requirements.txt` (`playwright` dâhil) ve Playwright Chromium kurulur.
- Aşağıdaki komutlardaki `<PY>` = `.venv` Python'u: Windows'ta `.venv\Scripts\python.exe`, macOS/Linux'ta `.venv/bin/python`. Çekirdek üzerinden (ACP) çalışırken ajan promptundaki komut, çekirdeği çalıştıran yorumlayıcıyla (`sys.executable`) kurulur; sabit `python`/`python3` varsayımı yoktur.
- Betik tüm yolları depo köküne göre `pathlib` ile çözer; komutlardaki `/` ayracı her üç OS'te de geçerlidir. Makineye özel mutlak yol kullanılmaz.

## Nasıl Çalıştırılır?
> Perakende modu (varsayılan, #118):
> `<PY> src/ajan1_toplayici.py --hedef-perakendeci A101 --fiyat-min 150 --fiyat-max 750 --urun-sayisi 3 --cikti data/ajan1-cikti.json`
> Eski genel trend modu: `--mod genel` ekleyin.
> `<PY> src/ajan1_toplayici.py --kategori Moda --hedef_bolge TR-Marmara --limit 4 --cikti data/ajan1-cikti.json`
> Çekirdek orkestratörü uyumlu göreceli çıktı yoluyla:
> `<PY> src/ajan1_toplayici.py --kategori Moda --hedef_bolge TR-Marmara --limit 4 --cikti runs/ornek/tur1-ajan1-cikti.json`
