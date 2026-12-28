---
name: ajan1-teslim
description: "PrimeBee (Grup G) Ajan 1 çıktısını `docs/mesaj-bicimi.md` (Ajan 1 -> Ajan 2) JSON zarf şemasına göre doğrular ve geçerliyse `data/ajan1-cikti.json` dosyasına yazar; hata hâlinde standart red zarfı üretir."
---

# Ajan 1 — Sözleşme Doğrulama ve Teslim (ajan1-teslim)

## Amaç Cümlesi
Bu skill, `ajan1-isleme` aşamasından çıkan normalize edilmiş katalog ürünü ve trend verilerini `docs/mesaj-bicimi.md` (§2 Ajan 1 -> Ajan 2) sözleşmesine göre doğrulamak ve Ajan 2'nin doğrudan tüketebileceği geçerli JSON zarfını teslim etmektir.

## Ne İşe Yarar?
- Üst zarf alanlarını (`durum`, `gonderen_ajan="ajan1"`, `hedef_ajan="ajan2"`, `zaman_damgasi`, `kategori`, `toplam_kayit`, `veriler`) oluşturur.
- `veriler` ve `katalog_urunleri` kayıtlarını `docs/mesaj-bicimi.md` §2.1'deki ürün ve trend alanlarıyla yazar.
- Her kayda `kaynak` ve ISO 8601 UTC biçiminde (`YYYY-MM-DDTHH:MM:SSZ`) `uretim_zamani` yazar.
- Ürün bulunamazsa `docs/mesaj-bicimi.md` §4 biçiminde standart `durum: "red"` zarfı ve `sorunlu_alanlar` listesi üretir.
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

## Katalog Teslimi
- Zarf, `docs/mesaj-bicimi.md` §2.2'deki alanları taşır (`aktuel_fiyat_min_tl/max_tl`, `katalog_urunleri`, `eksik_kaynaklar`, `elenen_trendler`).
- Bant içinde üretici ürünü yoksa `segment_uyumsuzlugu` gerekçeli red zarfı yazılır.

## Reddetme Durumları
1. **Boş Veri Listesi:** `veriler` boşsa `durum: "red"`, `hata_turu: "bos_veri"` döner.
2. **Ağ Hatası:** Hiçbir katalog açılamadıysa `hata_turu: "ag_hatasi"` ile reddedilir.
3. **Bant Dışı:** Katalogda ürün var ama hiçbiri fiyat bandına uymuyorsa `hata_turu: "segment_uyumsuzlugu"` ile reddedilir.

## Kullanılan Dosyalar ve Kaynaklar
- `src/ajan1_toplayici.py` — `_perakende_zarfi_yaz`, `_zarf_yaz`, `_yol_coz`, `calistir` fonksiyonları
- `docs/mesaj-bicimi.md` — Ortak Mesaj Biçimi ve Sözleşmesi (v1.0)
- `data/ajan1-cikti.json` — Canlı tarayıcı çalıştırmasından üretilen varsayılan çıktı (`--cikti` ile göreceli `runs/<oturum-id>/...` yollarına da yazılabilir)

## Çalıştırma Ortamı (Windows · macOS · Linux)
- Kurulum tek komuttur: depo kökünde `baslat.py --sadece-kur` → izole `.venv`, `requirements.txt` (`playwright` dâhil) ve Playwright Chromium kurulur.
- Aşağıdaki komutlardaki `<PY>` = `.venv` Python'u: Windows'ta `.venv\Scripts\python.exe`, macOS/Linux'ta `.venv/bin/python`. Çekirdek üzerinden (ACP) çalışırken ajan promptundaki komut, çekirdeği çalıştıran yorumlayıcıyla (`sys.executable`) kurulur; sabit `python`/`python3` varsayımı yoktur.
- Betik tüm yolları depo köküne göre `pathlib` ile çözer; komutlardaki `/` ayracı her üç OS'te de geçerlidir. Makineye özel mutlak yol kullanılmaz.

## Nasıl Çalıştırılır?
> Varsayılan akış:
> `<PY> src/ajan1_toplayici.py --fiyat-min 150 --fiyat-max 750 --urun-sayisi 3 --cikti data/ajan1-cikti.json`
> Eski genel trend modu: `--mod genel` ekleyin.
> `<PY> src/ajan1_toplayici.py --kategori Moda --hedef_bolge TR-Marmara --limit 4 --cikti data/ajan1-cikti.json`
> Çekirdek orkestratörü uyumlu göreceli çıktı yoluyla:
> `<PY> src/ajan1_toplayici.py --kategori Moda --hedef_bolge TR-Marmara --limit 4 --cikti runs/ornek/tur1-ajan1-cikti.json`
