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

## 3. Ajan 2 ➔ Ajan 3 Mesaj Formatı (Zenginleştirilmiş Analiz ve Kampanya Önerisi)

Ajan 2 (İşleme ve Birleştirme), Ajan 1'den gelen piyasa verilerini şirketin sentetik geçmiş performans verisi (`data/kampanya-simulasyon-g3.csv`) ile birleştirir; Python/NLP ile yeni metin türetir ve TF-IDF Cosine Similarity ile benzerlik skorunu hesaplayarak Ajan 3'e teslim eder:

### 3.1. Şema Alanları

| Alan Adı | Tip | Zorunlu? | Açıklama |
|---|---|:---:|---|
| `oneri_id` | String | Evet | Öneri paket kimliği (Örn: `PROP-202611-01`) |
| `kaynak` | String | Evet | `PrimeBee Sentetik + Meta Ad Library NLP` |
| `uretim_zamani` | String | Evet | Analiz ve türetim zamanı (ISO 8601) |
| `kanal` | String | Evet | Önerilen kanal (`Meta Ads`, `Google Ads` vb.) |
| `kategori` | String | Evet | Kampanya sektörü |
| `hedef_bolge` | String | Evet | Hedef pazar |
| `uretilmis_baslik`| String | Evet | Yeni türetilen reklam başlığı |
| `uretilmis_metin` | String | Evet | Yeni türetilen reklam metni |
| `benzerlik_skoru` | Float | Evet | Rakip metinlere anlamsal benzerlik ($0.00 - 1.00$, tam 2 basamak) |
| `yerli_marka` | String | Koşullu | Perakende kaydında Ajan 1'in önerdiği yerli marka (Örn: `Koton`) |
| `urun_tipi` | String | Koşullu | Perakende kaydında moda/giyim-ayakkabı ürün tipi (Örn: `Çorap`) |
| `aktuel_fiyat_bandi_tl` | String | Koşullu | Aktüel fiyat bandı (Örn: `200–580 TL`) |
| `trend_gerekcesi` | String | Koşullu | Ajan 1'in trend gerekçesi; `mevsimsel` kayıtta "şu an trend" iddiası taşımaz |

> **Koşullu alanlar:** Dört kampanya alanı (`yerli_marka`, `urun_tipi`, `aktuel_fiyat_bandi_tl`, `trend_gerekcesi`) yalnızca Ajan 1 kaydı perakendeyse (`hedef_perakendeci`, `yerli_marka`, `urun_tipi`, `aktuel_fiyat_bandi_tl`, `trend_gerekcesi` dolu) kampanya satırına eklenir ve mevcut alanların sonuna gelir. Aynı durumda Ajan 2 üst zarfının sonuna `hedef_perakendeci` eklenir; Ajan 1 zarfında varsa `aktuel_fiyat_min_tl` ve `aktuel_fiyat_max_tl` de taşınır (Ajan 3 bağımsız denetimi için). Perakende olmayan kayıtlarda çıktı eskisi gibidir.

> **Öneri seçimi ve sıralaması (#131):** CPA tavanı ve reklam bütçesi kaldırıldı; kampanya satırında maliyet, harcama veya dönüşüm alanı bulunmaz. Öneriler reklam kanalının maliyetine göre değil, trend kanıtının gücüne (`trend_kanit`, `trend_puani`) ve istenen aktüel fiyat bandına uygunluğa göre seçilir ve sıralanır. Ajan 3 bir ürünü reddederse Ajan 2 reklam kanalını değil, **o ürünü** uygun başka bir ürünle değiştirir.

### 3.2. Örnek JSON Zarfı (`Ajan 2 ➔ Ajan 3`)

```json
{
  "durum": "onay",
  "gonderen_ajan": "ajan2",
  "hedef_ajan": "ajan3",
  "zaman_damgasi": "2026-11-27T10:20:00Z",
  "oneri_id": "PROP-202611-01",
  "kaynak": "PrimeBee Sentetik + Meta Ad Library NLP",
  "uretim_zamani": "2026-11-27T10:19:45Z",
  "onerilen_kampanyalar": [
    {
      "kampanya_kodu": "CMP-OPT-01",
      "kanal": "Meta Ads",
      "kategori": "Moda",
      "hedef_bolge": "TR-Marmara",
      "uretilmis_baslik": "Kışa Özel Prime Koleksiyonu — %40 Avantajla",
      "uretilmis_metin": "Soğuk günlerde tarzınızdan ödün vermeyin. Yeni sezon su geçirmez montlarda lansmana özel avantajlar.",
      "benzerlik_skoru": 0.42
    },
    {
      "kampanya_kodu": "CMP-OPT-02",
      "kanal": "Google Ads",
      "kategori": "Moda",
      "hedef_bolge": "TR-Marmara",
      "uretilmis_baslik": "Termal Konfor Şimdi Kapınızda — 3 Al 2 Öde",
      "uretilmis_metin": "Kış soğuklarına karşı üstün koruma sağlayan termal giyim serisi sepette sürpriz hediyelerle sizi bekliyor.",
      "benzerlik_skoru": 0.38
    }
  ]
}
```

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

```json
{
  "durum": "red",
  "gonderen_ajan": "ajan2",
  "hedef_ajan": "ajan1",
  "zaman_damgasi": "2026-11-27T10:16:10Z",
  "gerekce": "Girdide zorunlu alanlar eksik veya veri güncelliğini yitirmiş.",
  "sorunlu_alanlar": [
    {
      "kayit_id": "RAD-202611-002",
      "alan": "trend_puani",
      "hata_turu": "eksik_alan",
      "mesaj": "trend_puani alanı boş veya null bırakılamaz."
    },
    {
      "kayit_id": "RAD-202611-002",
      "alan": "uretim_zamani",
      "hata_turu": "bayat_veri",
      "mesaj": "Veri uretim_zamani 48 saatten daha eski olamaz."
    }
  ]
}
```

### 4.3. Örnek Red Zarfı (Ajan 3'ün Ajan 2'yi Reddetmesi)

```json
{
  "durum": "red",
  "gonderen_ajan": "ajan3",
  "hedef_ajan": "ajan2",
  "zaman_damgasi": "2026-11-27T10:22:40Z",
  "gerekce": "Önerilen ürün istenen aktüel fiyat bandının dışında.",
  "sorunlu_alanlar": [
    {
      "kampanya_kodu": "CMP-OPT-03",
      "alan": "aktuel_fiyat_bandi_tl",
      "hata_turu": "segment_uyumsuzlugu",
      "mesaj": "Önerilen bant 1799.00–2499.00 TL, istenen aktüel bant 150.00–1500.00 TL dışında."
    }
  ]
}
```

### 4.4. Ajan 3 Bağımsız Denetim Hata Türleri (#118, #121, #131)

Ajan 3'ün red kararı trend gerekçesine, fiyat bandına, marka–perakendeci uyumuna ve ham veriyle tutarlılığa dayanır. CPA eşiği (`esik_asimi`) ve dönüşüm sayısı kontrolü #131 ile kaldırıldı. Tüm ihlaller tek zarfta toplanır; `hedef_ajan` her zaman `ajan2`'dir.

| `hata_turu` | Ne zaman | Ek alanlar |
|---|---|---|
| `segment_uyumsuzlugu` | Lüks marka veya spor/maç gündemi içeren kampanya; desteklenmeyen perakendeci; yerli listede olmayan marka; `Moda` dışı kategori; istenen aktüel bant dışında fiyat | `mevcut_metin` (metin taramasında) |
| `ham_veri_uyumsuzlugu` | `benzerlik_skoru` Ajan 1 metinlerinden yeniden hesaplananla ±0.05 içinde değil; kategori/bölge veya `yerli_marka`+`urun_tipi` Ajan 1 verisinde yok; bant Ajan 1'in gözlediği fiyatlarla örtüşmüyor | `mevcut_deger` + `yeniden_hesaplanan` |
| `eksik_alan` | Perakende modunda `yerli_marka`, `urun_tipi`, `aktuel_fiyat_bandi_tl` veya `trend_gerekcesi` boş | — |

```json
{
  "kampanya_kodu": "CMP-OPT-01",
  "alan": "uretilmis_baslik",
  "hata_turu": "segment_uyumsuzlugu",
  "mevcut_metin": "Size Özel Kocaelispor Genclerbirligi Kampanya Duyurusu",
  "mesaj": "'gençlerbirliği' spor/maç gündemi; giyim–ayakkabı aktüel kampanyasıyla ilgisiz."
}
```
