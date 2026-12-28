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

## 2. Ajan 1 ➔ Ajan 2 Mesaj Formatı (Web Verisi)

Ajan 1 (Web Veri Toplayıcı), açık reklam kütüphanesinden (Meta Ad Library) ve Google Trends'ten çektiği piyasa verilerini aşağıdaki şemayla Ajan 2'ye teslim eder:

### 2.1. Şema Alanları

| Alan Adı | Tip | Zorunlu? | Açıklama |
|---|---|:---:|---|
| `reklam_id` | String | Evet | Reklamın benzersiz kayıt kimliği (Örn: `RAD-202611-001`) |
| `kaynak` | String | Evet | Verinin çekildiği platform: `Meta Ad Library` veya `Google Trends` |
| `uretim_zamani` | String | Evet | Çekilme zamanı (ISO 8601: `2026-11-27T10:15:00Z`) |
| `kategori` | String | Evet | Sektör/ürün kategorisi (`Moda`, `Elektronik`, `Kozmetik` vb.) |
| `hedef_bolge` | String | Evet | Coğrafi pazar (`TR-Marmara`, `TR-Genel` vb.) |
| `reklam_baslik` | String | Evet | Rakipten çekilen reklam başlığı |
| `reklam_metni` | String | Evet | Rakipten çekilen reklam gövde metni |
| `reklam_formati` | String | Evet | Reklam türü: `Metin`, `Gorsel`, `Video` |
| `trend_kelime` | String | Evet | Google Trends'te yükselen anahtar kelime |
| `trend_puani` | Integer | Evet | Arama trend ilgi puanı ($0 - 100$) |

> **#131:** `tahmini_rakip_cpa_tl` alanı kaldırıldı. Değer web'den değil sentetik şirket verisinden geliyordu ve üründen bağımsızdı. Eski `runs/` kayıtlarında görülebilir; Ajan 2 bu alanı artık aramaz.

### 2.2. Örnek JSON Zarfı (`Ajan 1 ➔ Ajan 2`)

```json
{
  "durum": "onay",
  "gonderen_ajan": "ajan1",
  "hedef_ajan": "ajan2",
  "zaman_damgasi": "2026-11-27T10:15:30Z",
  "kategori": "Moda",
  "toplam_kayit": 2,
  "veriler": [
    {
      "reklam_id": "RAD-202611-001",
      "kaynak": "Meta Ad Library",
      "uretim_zamani": "2026-11-27T10:14:22Z",
      "kategori": "Moda",
      "hedef_bolge": "TR-Marmara",
      "reklam_baslik": "Kış Sezonu Mont ve Kabanlarda %40 İndirim",
      "reklam_metni": "Yeni sezon su geçirmez mont modellerinde kaçırılmayacak fırsatları hemen keşfedin. Ücretsiz kargo!",
      "reklam_formati": "Gorsel",
      "trend_kelime": "kis-sezonu",
      "trend_puani": 85
    },
    {
      "reklam_id": "RAD-202611-002",
      "kaynak": "Meta Ad Library",
      "uretim_zamani": "2026-11-27T10:14:45Z",
      "kategori": "Moda",
      "hedef_bolge": "TR-Marmara",
      "reklam_baslik": "Termal İçlik ve Polar Modelleri",
      "reklam_metni": "Soğuk havalara hazır mısınız? Termal giyimde 3 al 2 öde fırsatı sepetinizde sizi bekliyor.",
      "reklam_formati": "Metin",
      "trend_kelime": "termal-iclik",
      "trend_puani": 74
    }
  ]
}
```

---

### 2.3. Perakende Modu Ek Alanları (#118 — yerli perakendeci aktüel giyim–ayakkabı)

Ajan 1 varsayılan olarak `--mod perakende` ile çalışır. §2.1'deki zorunlu alanlar **aynen korunur** (Ajan 2 geriye uyumludur); her kayda ve zarfa aşağıdaki alanlar eklenir. Alan adları PR #123'teki ortak sözleşmeyle aynıdır.

| Alan Adı | Düzey | Tip | Açıklama |
|---|---|---|---|
| `kaynak` | Kayıt | String | Canlı Google Trends yükselişiyle desteklenen üründe `Google Trends`; trend kanıtı olmayan, fiyatı marka sitesinden alınan üründe `Marka Sitesi` (yeni geçerli değer) |
| `kategori` | Kayıt | String | Perakende modunda daima `Moda`; Spor'a sessizce düşülmez |
| `hedef_perakendeci` | Zarf + Kayıt | String | `A101`, `BİM`, `Şok` veya `Migros` |
| `aktuel_fiyat_min_tl` / `aktuel_fiyat_max_tl` | Zarf | Float | İstenen aktüel fiyat bandı (varsayılan 150–750 TL) |
| `aktuel_fiyat_min_tl` / `aktuel_fiyat_max_tl` | Kayıt | Float | Ürünün katalog fiyatı (kayıt tek ürün olduğu için ikisi aynıdır) |
| `uretici` | Kayıt | String | Ürünün üreticisi; `data/yerli-ureticiler.csv` listesinden (#135). Ör. `Anıl`, `Bross`, `Twigy` |
| `urun_adi` | Kayıt | String | Katalogdaki ürün adı |
| `fiyat_tl` | Kayıt | Float / null | Katalogdaki güncel fiyat; yoksa `null`, uydurulmaz |
| `fiyat_notu` | Kayıt | String | `katalog fiyatı` veya `fiyat yok` |
| `urun_url` | Kayıt | String | Ürünün katalogdaki bağlantısı |
| `toplama_zamani` | Kayıt | String | Ürünün katalogdan okunduğu an (ISO 8601) |
| `trend_artis_yuzdesi` | Kayıt | Float / null | Ürün tipinin arama artışı, yüzde olarak (#136): `51.9` = %51,9; azalışta eksi. Veri yoksa `null` |
| `trend_tarihi` | Kayıt | String / null | Artış hesabındaki son günün tarihi (`YYYY-AA-GG`) |
| `trend_notu` | Kayıt | String | `güncel`, eski kayıt kullanıldıysa tarihi, veri yoksa `trend verisi alınamadı`, sayılar güvenilir değilse `trend verisi yetersiz (…)` |
| `trend_kaynagi` | Kayıt | String / null | `Google Trends (SerpApi üzerinden)`; veri yoksa `null` |
| `trend_cekim_tarihi` | Kayıt | String / null | Sayıların SerpApi'den alındığı gün (`YYYY-AA-GG`) |
| `yerli_marka` | Kayıt | String | `uretici` ile aynı değer; Ajan 2 ve Ajan 3 yeni alanlara geçene kadar korunur |
| `urun_tipi` | Kayıt | String | Katalogdaki ürün adından bulunur. Ör. `Bot`, `Pijama`, `Termal Giyim`, `Çorap` |
| `aktuel_fiyat_bandi_tl` | Kayıt | String | Okunabilir fiyat, ör. `350–350 TL` |
| `ornek_urunler` | Kayıt | List | Tek öğe: önerilen ürünün `{ad, fiyat_tl}` bilgisi |
| `trend_kanit` | Kayıt | String | `canli_trend` (Google Trends'te o gün yükselen eşleşme var) veya `mevsimsel` (yok; mevsime göre seçildi, trend kanıtı değildir) |
| `trend_gerekcesi` | Kayıt | String | Trend bağlantısının kısa, dürüst açıklaması |
| `trend_puani` | Kayıt | Integer | `canli_trend`'de `hacim_puana_cevir()` sonucu; `mevsimsel`'de sabit `40` (öncelik puanı, Google indeksi değil) |
| `elenen_trendler` | Zarf | List | `{trend, neden, detay}`; `neden`: `luks_marka` (ör. Hermès), `spor_gundem`, `kapsam_disi` |
| `katalog_urunleri` | Zarf | List | Kataloglardan okunan bütün ürünler: `{uretici, urun_adi, urun_tipi, fiyat_tl, fiyat_notu, urun_url, toplama_zamani, trend_artis_yuzdesi, trend_tarihi, trend_notu, trend_kaynagi, trend_cekim_tarihi}` (#135, #136) |
| `eksik_kaynaklar` | Zarf | List | `{uretici, neden}`: bu koşuda ürün alınamayan üreticiler; program diğerleriyle devam eder |

Kayıtlar farklı üreticilere dağıtılır ve her üreticiden en az bir uygun ürün eklenir; böylece bir ürün reddedilirse yerine başkası konabilir. Bant içinde hiç üretici ürünü bulunamazsa Ajan 1 `hata_turu: "segment_uyumsuzlugu"` gerekçeli red zarfı üretir.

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
