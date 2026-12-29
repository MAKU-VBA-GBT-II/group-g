# Ortak Mesaj Biçimi ve Sözleşmesi (Data Contract)

**Şirket:** PrimeBee (Grup G)  
**Tarih:** 2026-11-27  
**Sürüm:** v1.0  
**İlgili Duyuru:** [Duyuru 11 — Çok Ajanlı Şirket Programı (İnşa Haftası 1)](https://github.com/MAKU-VBA-GBT-II/ders/blob/main/Duyuru-11_2026-11-26.md)  
**Hedef:** Ajanlar arası bağımsız çalışmayı sağlamak, girdi/çıktı formatlarını standartlaştırmak ve red döngüsünü belirlemek.

---

## 1. Genel İlkeler ve Sözleşme Kuralları

1. **Format Standardı:** Ajanlar arası veri aktarımı **JSON (UTF-8)** formatında gerçekleştirilir.
2. **Sıfır API / Bağımsızlık İlkesi:** Ajan 2, Ajan 1'in canlı çalışmasını beklemeden `data/ornek-ajan1.json` ile; Ajan 3 de Ajan 2'yi beklemeden `data/ornek-ajan2.json` ile geliştirilir ve test edilir.
3. **Zaman Damgası ve Kaynak Zorunluluğu:** Duyuru 11 gereğince aktarılan her sayısal/metrik veri bloğu için `kaynak` (hangi web sitesi veya dahili tablo) ve `uretim_zamani` (ISO 8601 formatında UTC zaman damgası) alanları **zorunludur**.
4. **Zarf Mimarisi:** Tüm mesajlar standart bir üst zarf (`envelope`) içinde iletilir:
   - `durum`: `"onay"` veya `"red"`
   - `gonderen_ajan`: `"ajan1"`, `"ajan2"` veya `"ajan3"`
   - `hedef_ajan`: `"ajan2"` veya `"ajan3"` (red durumunda tersi)
   - `zaman_damgasi`: ISO 8601 formatı (`YYYY-MM-DDTHH:MM:SSZ`)

---

## 2. Ajan 1 ➔ Ajan 2 Mesaj Formatı (Katalog Ürünleri ve Arama Artışı)

Ajan 1, yerli üreticilerin kataloglarından ürünleri (#135) ve ürün tiplerinin arama artışını (#136) toplayıp Ajan 2'ye teslim eder.

### 2.1. Ürün Alanları

Bu alanlar hem `katalog_urunleri` içindeki her üründe hem `veriler` kayıtlarında vardır. Ajan 2 önerilerini `katalog_urunleri` listesinden seçer.

| Alan Adı | Tip | Açıklama |
|---|---|---|
| `uretici` | String | Ürünün üreticisi; `data/yerli-ureticiler.csv` listesinden (#135). Ör. `Anıl`, `Bross`, `Twigy` |
| `urun_adi` | String | Katalogdaki ürün adı |
| `urun_tipi` | String | Katalogdaki ürün adından bulunur. Ör. `Bot`, `Pijama`, `Termal Giyim`, `Çorap` |
| `fiyat_tl` | Float / null | Katalogdaki güncel fiyat; yoksa `null`, uydurulmaz |
| `fiyat_notu` | String | `katalog fiyatı` veya `fiyat yok` |
| `urun_url` | String | Ürünün katalogdaki bağlantısı |
| `toplama_zamani` | String | Ürünün katalogdan okunduğu an (ISO 8601) |
| `trend_artis_yuzdesi` | Float / null | Ürün tipinin arama artışı, yüzde olarak (#136): `51.9` = %51,9; azalışta eksi. Veri yoksa `null` |
| `trend_tarihi` | String / null | Artış hesabındaki son günün tarihi (`YYYY-AA-GG`) |
| `trend_notu` | String | `güncel`, eski kayıt kullanıldıysa tarihi, veri yoksa `trend verisi alınamadı`, sayılar güvenilir değilse `trend verisi yetersiz (…)` |
| `trend_kaynagi` | String / null | `Google Trends (SerpApi üzerinden)`; veri yoksa `null` |
| `trend_cekim_tarihi` | String / null | Sayıların SerpApi'den alındığı gün (`YYYY-AA-GG`) |

`veriler` kayıtlarında ayrıca şunlar bulunur:

| Alan Adı | Tip | Açıklama |
|---|---|---|
| `kaynak` | String | `Marka Sitesi` |
| `uretim_zamani` | String | `toplama_zamani` ile aynı (ISO 8601 UTC) |
| `kategori` | String | Daima `Moda` |
| `hedef_bolge` | String | Coğrafi pazar (`TR-Marmara`, `TR-Genel` vb.) |
| `trend_kanit` | String | `canli_trend`: arama artışı sıfırdan büyük · `mevsimsel`: artış yok ya da veri alınamadı, trend kanıtı değildir |
| `trend_gerekcesi` | String | Artış yüzdesi ve tarihi ya da neden mevsimsel seçildiği |

### 2.2. Zarf Alanları

| Alan Adı | Tip | Açıklama |
|---|---|---|
| `aktuel_fiyat_min_tl` / `aktuel_fiyat_max_tl` | Float | İstenen aktüel fiyat bandı (varsayılan 150–750 TL) |
| `veriler` | List | Üreticilere dağıtılmış, bant içi seçilmiş ürünler |
| `katalog_urunleri` | List | Kataloglardan okunan bütün ürünler; reddedilen ürünün yerine buradan başkası seçilir |
| `eksik_kaynaklar` | List | `{uretici, neden}`: bu koşuda ürün alınamayan üreticiler; program diğerleriyle devam eder |
| `elenen_trendler` | List | Google Trends listesinden elenen başlıklar ve nedenleri |

Bant içinde hiç üretici ürünü bulunamazsa Ajan 1 `hata_turu: "segment_uyumsuzlugu"` gerekçeli red zarfı üretir.

> **Kaldırılan alanlar:** `tahmini_rakip_cpa_tl` (#131), `trend_puani` ve sabit 40 puanı (#136), `hedef_perakendeci` (#137), `reklam_id`, `reklam_baslik`, `reklam_metni`, `reklam_formati` (#138). `yerli_marka`, `aktuel_fiyat_bandi_tl` ve `ornek_urunler` yerine `uretici`, `fiyat_tl` ve `urun_adi` kullanılır. Eski `runs/` kayıtlarında görülebilirler.

### 2.3. Örnek JSON Zarfı (`Ajan 1 ➔ Ajan 2`)

```json
{
  "durum": "onay",
  "gonderen_ajan": "ajan1",
  "hedef_ajan": "ajan2",
  "zaman_damgasi": "2026-12-28T11:16:25Z",
  "kategori": "Moda",
  "toplam_kayit": 1,
  "veriler": [
    {
      "kaynak": "Marka Sitesi",
      "uretim_zamani": "2026-12-28T11:15:31Z",
      "kategori": "Moda",
      "hedef_bolge": "TR-Marmara",
      "uretici": "Anıl",
      "urun_adi": "Anıl Kadın Uzun Kol Sweatshirt Pijama Takımı 11579",
      "urun_tipi": "Pijama",
      "fiyat_tl": 1910.9,
      "fiyat_notu": "katalog fiyatı",
      "urun_url": "https://www.anil.com.tr/kadin-uzun-kol-t-shirt-ve-pantolon-takim-14174",
      "toplama_zamani": "2026-12-28T11:15:31Z",
      "trend_artis_yuzdesi": 14.1,
      "trend_tarihi": "2026-12-27",
      "trend_notu": "güncel",
      "trend_kaynagi": "Google Trends (SerpApi üzerinden)",
      "trend_cekim_tarihi": "2026-12-28",
      "trend_kanit": "canli_trend",
      "trend_gerekcesi": "Pijama aramaları son 7 günde %14,1 arttı (2026-12-27 itibarıyla)."
    }
  ],
  "mod": "perakende",
  "aktuel_fiyat_min_tl": 150.0,
  "aktuel_fiyat_max_tl": 1500.0,
  "katalog_urunleri": [
    {
      "uretici": "Anıl",
      "urun_adi": "Anıl Kadın Uzun Kol Sweatshirt Pijama Takımı 11579",
      "urun_tipi": "Pijama",
      "fiyat_tl": 1910.9,
      "fiyat_notu": "katalog fiyatı",
      "urun_url": "https://www.anil.com.tr/kadin-uzun-kol-t-shirt-ve-pantolon-takim-14174",
      "toplama_zamani": "2026-12-28T11:15:31Z",
      "trend_artis_yuzdesi": 14.1,
      "trend_tarihi": "2026-12-27",
      "trend_notu": "güncel",
      "trend_kaynagi": "Google Trends (SerpApi üzerinden)",
      "trend_cekim_tarihi": "2026-12-28"
    }
  ],
  "eksik_kaynaklar": [
    {
      "uretici": "Jump",
      "neden": "pasif: ürün listesi otomatik tarayıcıda boş geliyor"
    }
  ]
}
```

---

## 3. Ajan 2 ➔ Ajan 3 Mesaj Formatı (Trende Göre Ürün Önerisi)

Ajan 2 (İşleme ve Birleştirme), Ajan 1'in yerli üretici kataloglarından topladığı ürünleri (`katalog_urunleri`) arama artışına göre sıralar ve en güçlü trendli ürünleri, gerekçesiyle birlikte Ajan 3'e teslim eder. Öneri belli bir katalog ürünüdür: üretici, ürün adı, fiyat ve ürün bağlantısı yazar (#135, #136, #138).

### 3.1. Şema Alanları

**Üst zarf**

| Alan Adı | Tip | Zorunlu? | Açıklama |
|---|---|:---:|---|
| `oneri_id` | String | Evet | Öneri paket kimliği (Örn: `PROP-202612-01`) |
| `kaynak` | String | Evet | `Yerli Üretici Katalogları + Google Trends` |
| `uretim_zamani` | String | Evet | Önerinin üretildiği zaman (ISO 8601) |
| `aktuel_fiyat_min_tl` | Float | Koşullu | Ajan 1 zarfında varsa taşınır; istenen aktüel fiyat bandının alt sınırı |
| `aktuel_fiyat_max_tl` | Float | Koşullu | Ajan 1 zarfında varsa taşınır; istenen aktüel fiyat bandının üst sınırı |
| `onerilen_urunler` | List | Evet | Aşağıdaki alanlara sahip öneriler; `sira` 1'den başlar, en güçlü trend en üstte |

**Öneri (`onerilen_urunler` öğesi)**

| Alan Adı | Tip | Zorunlu? | Açıklama |
|---|---|:---:|---|
| `sira` | Integer | Evet | Trend artışına göre sıra (1 = en yüksek artış) |
| `uretici` | String | Evet | Ürünün üreticisi; `data/yerli-ureticiler.csv` listesinden |
| `urun_adi` | String | Evet | Katalogdaki ürün adı |
| `urun_tipi` | String | Evet | Ürün tipi (Örn: `Kadın Bot`, `Polar`) |
| `fiyat_tl` | Float | Evet | Katalogdaki güncel fiyat. Fiyatı olmayan ürün önerilmez |
| `urun_url` | String | Evet | Ürünün katalogdaki bağlantısı; öneriyi tanımlayan anahtardır |
| `trend_kanit` | String | Evet | Şu an daima `canli_trend` (arama artışı gerçek veriden gelir) |
| `trend_artis_yuzdesi` | Float | Evet | Son 7 günün ortalamasının önceki 28 güne göre artışı (%, 1 ondalık; Örn: `51.9`) |
| `trend_tarihi` | String | Evet | Artışın hesaplandığı gün |
| `trend_gerekcesi` | String | Evet | Ürüne özel gerekçe; gerçek yüzdeyi ve tarihi yazar |

> **Sayı uydurulmaz:** `trend_artis_yuzdesi` ve `trend_tarihi` Ajan 1'den gelir, Ajan 2 yeniden hesaplamaz. Ajan 3 artışı saklanan günlük sayılardan bağımsız hesaplar. Yüzde gerekçede en yakın tam sayıya yuvarlanır (51.9 → `%52`).

### 3.2. Örnek JSON Zarfı (`Ajan 2 ➔ Ajan 3`)

```json
{
  "durum": "onay",
  "gonderen_ajan": "ajan2",
  "hedef_ajan": "ajan3",
  "zaman_damgasi": "2026-12-28T10:00:00Z",
  "oneri_id": "PROP-202612-01",
  "kaynak": "Yerli Üretici Katalogları + Google Trends",
  "uretim_zamani": "2026-12-28T10:00:00Z",
  "aktuel_fiyat_min_tl": 150.0,
  "aktuel_fiyat_max_tl": 1500.0,
  "onerilen_urunler": [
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
    },
    {
      "sira": 2,
      "uretici": "Dagi",
      "urun_adi": "Dagi Polar Üst",
      "urun_tipi": "Polar",
      "fiyat_tl": 900.0,
      "urun_url": "https://www.dagi.com.tr/dagi-polar-ust",
      "trend_kanit": "canli_trend",
      "trend_artis_yuzdesi": 37.7,
      "trend_tarihi": "2026-12-28",
      "trend_gerekcesi": "Polar aramaları son 7 günde %38 arttı (2026-12-28 itibarıyla). Dagi kataloğunda 900.00 TL, aktüel bandın (150–1500 TL) içinde."
    }
  ]
}
```

### 3.3. Ürün Seçimi, Sıralama ve Ürün Değiştirme (#131, #136)

1. **Adaylar:** Ajan 1'in `katalog_urunleri` listesindeki bütün ürünler.
2. **Elenenler:** `trend_artis_yuzdesi` boş olan, artışı sıfır ya da negatif olan (ya da `--min_artis` eşiğinin altında kalan), fiyatı bilinmeyen ve aktüel fiyat bandının dışında kalan ürünler.
3. **Sıralama:** Ürün tipleri arama artışına göre sıralanır. Her tipten tek ürün seçilir ve farklı üreticiler tercih edilir; tip sayısı yetmezse kalan en iyi ürünlerle tamamlanır.
4. **Trend verisi yoksa:** Hiçbir üründe artış yüzdesi yoksa öneri onaylanmaz; `hata_turu: "trend_verisi_alinamadi"` gerekçeli red zarfı (Ajan 2 ➔ Ajan 1) döner. Fiyat bandına ve trende uyan ürün kalmazsa `uygun_urun_yok` döner. Boş liste onaylanmaz.
5. **Ürün değiştirme:** Ajan 3 bir ürünü reddederse Ajan 2 o ürünü (`urun_url` ile) dışarıda bırakır ve yerine uygun başka bir ürün seçer (`--haric_urunler`).

---

## 4. Standart Geri Gönderme (Red) Zarfı

Duyuru 11 uyarınca, Ajan 2 veya Ajan 3 gelen girdide eksik alan, geçersiz sayısal değer, bayat tarih veya kural ihlali tespit ettiğinde işi işleme almaz; aşağıdaki standart red zarfını döner.

### 4.1. Red Zarfı Şeması

| Alan Adı | Tip | Zorunlu? | Açıklama |
|---|---|:---:|---|
| `durum` | String | Evet | Sabit: `"red"` |
| `gonderen_ajan` | String | Evet | Reddeden ajan (`ajan2` veya `ajan3`) |
| `hedef_ajan` | String | Evet | Düzeltmesi gereken önceki ajan (`ajan1` veya `ajan2`) |
| `zaman_damgasi` | String | Evet | Reddin üretildiği ISO 8601 UTC zamanı |
| `gerekce` | String | Evet | Reddin insan ve ajan tarafından anlaşılır özeti |
| `sorunlu_alanlar`| List | Evet | Hataya sebep olan alanların detaylı listesi |

### 4.2. Örnek Red Zarfı (Ajan 2'nin Ajan 1'i Reddetmesi)

Ajan 2, Ajan 1'in mesajında zorunlu ürün alanı eksikse, veri 48 saatten eskiyse ya da biçim hatalıysa girdiyi işlemez. Üründe `urun_url` boşsa `kayit_id` yerine ürün adı yazılır.

```json
{
  "durum": "red",
  "gonderen_ajan": "ajan2",
  "hedef_ajan": "ajan1",
  "zaman_damgasi": "2026-12-28T10:00:00Z",
  "gerekce": "Girdide zorunlu alanlar eksik ve veri güncelliğini yitirmiş.",
  "sorunlu_alanlar": [
    {
      "kayit_id": "Vicco Kadın Kışlık Bot",
      "alan": "urun_url",
      "hata_turu": "eksik_alan",
      "mesaj": "urun_url alanı boş veya null bırakılamaz."
    },
    {
      "kayit_id": "https://www.dagi.com.tr/dagi-polar-ust",
      "alan": "toplama_zamani",
      "hata_turu": "bayat_veri",
      "mesaj": "Veri toplama_zamani 48 saatten daha eski olamaz."
    }
  ]
}
```

Ajan 2 girdiyi kabul ettikten sonra da öneri çıkaramazsa red verir (#136):

| `hata_turu` | Ne zaman |
|---|---|
| `trend_verisi_alinamadi` | Hiçbir üründe `trend_artis_yuzdesi` yok. Boş liste onaylanmaz |
| `uygun_urun_yok` | Eleme sonrası ürün kalmadı: trendi olmayan, artışı sıfır ya da negatif olan, fiyatı bilinmeyen, aktüel fiyat bandı dışında kalan ya da Ajan 3'ün reddettiği ürünler |

```json
{
  "kayit_id": "-",
  "alan": "trend_artis_yuzdesi",
  "hata_turu": "trend_verisi_alinamadi",
  "mesaj": "trend verisi alınamadı: hiçbir üründe trend_artis_yuzdesi yok."
}
```

### 4.3. Örnek Red Zarfı (Ajan 3'ün Ajan 2'yi Reddetmesi)

Ajan 3 ürünü `urun_url` ile tanır; her red kaydı `urun_url` ve `sira` taşır. Ajan 2, reddedilen ürünün bağlantısını `--haric_urunler` ile alıp o ürünün yerine uygun başka bir ürün seçer. Önerinin diğer ürünleri değişmez.

```json
{
  "durum": "red",
  "gonderen_ajan": "ajan3",
  "hedef_ajan": "ajan2",
  "zaman_damgasi": "2026-12-28T10:05:00Z",
  "gerekce": "Önerilen ürün istenen aktüel fiyat bandının dışında.",
  "sorunlu_alanlar": [
    {
      "urun_url": "https://www.dagi.com.tr/dagi-mont",
      "sira": 3,
      "alan": "fiyat_tl",
      "hata_turu": "segment_uyumsuzlugu",
      "mesaj": "Ürün fiyatı 2499.00 TL, istenen aktüel bant 150.00–1500.00 TL dışında."
    }
  ]
}
```

### 4.4. Ajan 3 Bağımsız Denetim Hata Türleri (#131, #135, #136, #138)

Ajan 3'ün red kararı trend kanıtına, fiyat bandına, ürünün yerli üretici kataloğunda bulunmasına ve ham veriyle tutarlılığa dayanır. Tüm ihlaller tek zarfta toplanır; `hedef_ajan` her zaman `ajan2`'dir. Ürün `urun_url` ile tanınır.

| `hata_turu` | Ne zaman |
|---|---|
| `segment_uyumsuzlugu` | Lüks marka ya da spor/maç gündemi içeren ürün; üretici `data/yerli-ureticiler.csv` listesinde yok; `Moda` dışı kategori; fiyat istenen aktüel bandın dışında |
| `ham_veri_uyumsuzlugu` | Ürün, üretici, fiyat ya da trend artışı Ajan 1'in ham verisiyle (katalog kaydı, günlük trend sayıları) uyuşmuyor; `urun_url` katalogda yok ya da üreticinin sitesine gitmiyor |
| `trend_kaniti_yok` | Ürünün trend artışı yok, saklanan günlük sayılardan yeniden hesaplanamıyor ya da arama artmamış; ürün trend diye önerilemez |
| `eksik_alan` | Öneride zorunlu ürün alanı (`uretici`, `urun_adi`, `urun_tipi`, `fiyat_tl`, `urun_url`) boş |

```json
{
  "urun_url": "https://www.cottonhill.com/ornek-urun",
  "sira": 2,
  "alan": "trend_kaniti",
  "hata_turu": "trend_kaniti_yok",
  "mesaj": "Ürün tipi için saklanan günlük sayılardan artış yeniden hesaplanamadı; ürün trend diye önerilemez."
}
```
