# Veri Sözlüğü — Çok Ajanlı Şirket Programı Kampanya Simülasyonu

**Sürüm:** v2.0 (Duyuru 10 — Çok Ajanlı Şirket Programı)  
**Hazırlayan:** PrimeBee (Grup G)  
**Tarih:** 2026-11-21  
**Hedef Dosya:** `data/kampanya-simulasyon-g3.csv`  
**İlgili Duyuru:** [Duyuru 10 (2026-11-20)](https://github.com/MAKU-VBA-GBT-II/ders/blob/main/Duyuru-10_2026-11-20.md)  

---

## 1. Veri Kümesi Özeti ve Kapsamı

Bu doküman, PrimeBee (Grup G) dijital pazarlama şirketinin geliştirdiği ACP tabanlı çok ajanlı şirket programı için simülasyon veri modelini, dış piyasa (web) eşleme alanlarını, dinamik parametreleri ve veri kurallarını tanımlar.

* **Veri Türü:** Sentetik şirket verisi + dış web kaynaklarıyla (Meta Ad Library & Google Trends) eşleşen pazar alanları.
* **Kişisel Veri Kısıtı (KVKK/GDPR):** Veri kümesi hiçbir gerçek kişi, kurum veya kişisel kimlik bilgisi (isim, telefon, e-posta, T.C. kimlik no, profil bilgisi vb.) **içermez ve içeremez**.
* **Hedeflenen Boyut:** Varsayılan parametrelerle ($5 \text{ kanal} \times 52 \text{ hafta}$) **260 satır** + 1 başlık satırı.
* **Dosya Biçimi:** CSV (UTF-8 kodlaması, virgül `,` ayracı, ondalık ayracı nokta `.`, satır sonu `\n`).

---

## 2. Şema ve Alan Tanımları

| Alan | Tip | Kural / Değer Aralığı | Birim | Örnek | Açıklama |
|---|---|---|---|---|---|
| `kampanya_id` | Metin (String) | `K` + 3 haneli sıra numarası (`K001` - `K260`), benzersiz (Primary Key) | — | `K001` | Kampanya kayıt kimliği |
| `tarih` | Tarih (Date) | `YYYY-MM-DD` biçiminde, haftanın Pazartesi günü | Tarih | `2025-10-06` | Kampanya performans haftasının başlangıç tarihi |
| `kanal` | Metin (Kategorik) | 5 sabit değerden biri: `Google Ads`, `Meta Ads`, `TikTok Ads`, `E-posta`, `SEO` | — | `Google Ads` | Pazarlama kanalı adı |
| `kategori` | Metin (Kategorik) | Web reklam kütüphanesiyle eşleşen sektör/kategori: `Moda`, `Elektronik`, `Kozmetik`, `Ev-Yasam`, `Spor` (dışarıdan genişletilebilir) | — | `Moda` | Reklamı yapılan ürün/hizmet kategorisi |
| `hedef_bolge` | Metin (Kategorik) | Coğrafi pazar bölgesi: `TR-Marmara`, `TR-Ege`, `TR-Ic-Anadolu`, `TR-Akdeniz`, `TR-Genel` | — | `TR-Marmara` | Hedeflenen coğrafi pazar |
| `trend_kelime` | Metin (String) | Google Trends'ten toplanan yükselen arama anahtar kelimesi: `indirim`, `yeni-sezon`, `kampanya`, `firsat`, `trend-urun` | — | `yeni-sezon` | Reklam metni üretiminde temel alınan trend terimi |
| `gosterim` | Tam Sayı (Integer) | $5.000 \le \text{gosterim} \le 250.000$ | Adet | `64520` | Reklamın kullanıcılara gösterilme adedi |
| `tiklama` | Tam Sayı (Integer) | $1 \le \text{tiklama} \le \text{gosterim}$ | Adet | `1850` | Reklama tıklanma adedi |
| `donusum` | Tam Sayı (Integer) | $0 \le \text{donusum} \le \text{tiklama}$ | Adet | `42` | Satın alma / hedef tamamlama adedi |
| `harcama_tl` | Ondalık (Float) | $\text{harcama\_tl} > 0.00$, CSV'de tam **2 ondalık basamak** | TL | `5550.00` | Kanal için harcanan bütçe |
| `gelir_tl` | Ondalık (Float) | $\text{gelir\_tl} \ge 0.00$, CSV'de tam **2 ondalık basamak**; `donusum == 0` ise zorunlu `0.00` | TL | `27300.00` | Kampanyadan elde edilen brüt ciro |
| `rakip_cpa_tl` | Ondalık (Float) | Açık pazar referans edinme maliyeti ($35.00 - 110.00$), tam 2 ondalık basamak | TL | `62.50` | Rakiplerin sektördeki ortalama müşteri edinme maliyeti |
| `simule_cpa_tl` | Ondalık (Float) | Kampanyanın fiili edinme maliyeti ($\text{harcama\_tl} / \text{donusum}$), tam 2 ondalık basamak | TL | `71.20` | Yalnız bu CSV'nin geçmiş kampanya sütunudur; ajan çıktılarında yer almaz (#131) |

---

## 3. Dinamik Simülasyon Parametreleri (CLI Arayüzü)

Simülasyon betiği (`src/simulasyon.py`), Duyuru 10 gereksinimleri uyarınca dışarıdan liste ve sayısal aralık alabilmektedir:

| Parametre Adı | Tip | Varsayılan Değer | İzin Verilen Aralık / Örnek | Açıklama |
|---|---|---|---|---|
| `--tohum` | `int` | `42` | $\ge 0$ | Tekrarlanabilir rastgele sayı üreteci tohum değeri. |
| `--hafta_sayisi` | `int` | `52` | $1 - 104$ | Simülasyonun kaç hafta boyunca çalıştırılacağı. |
| `--kanallar` | `list[str]` | 5 kanalın tamamı | Örn: `--kanallar Google Ads Meta Ads` | Seçilen pazarlama kanalları listesi. |
| `--kategoriler` | `list[str]` | 5 ana kategori | Örn: `--kategoriler Moda Kozmetik` | Dışarıdan belirlenebilen hedef ürün/sektör listesi. |
| `--bolgeler` | `list[str]` | 5 bölge | Örn: `--bolgeler TR-Marmara TR-Ege` | Dışarıdan belirlenebilen coğrafi bölge listesi. |
| `--butce_araligi` | `float float` | Kanal sınırları | Örn: `--butce_araligi 1000 15000` | Simülasyon için asgari ve azami harcama aralığı. |
| `--hedef_cpa_max` | `float` | Sınırsız | Örn: `--hedef_cpa_max 90.00` | Yalnız simülasyon betiğinin eski parametresi; üretilen veriyi değiştirmez. Ajan zincirinde CPA tavanı yoktur (#131). |
| `--baslangic_tarihi` | `str` | `2025-10-06` | `YYYY-MM-DD` (Pazartesi) | Simülasyon başlangıç haftası tarihi. |
| `--cikti` | `Path` | `data/kampanya-simulasyon-g3.csv` | `.csv` dosya yolu | Çıktı dosyasının kaydedileceği konum. |

---

## 4. Google Trends Veri Kaynağı ve Yorumlama Sınırları (#119)

Ajan 1 (`src/ajan1_toplayici.py`), birincil canlı web kaynağı olarak `https://trends.google.com/trending?geo=TR` (ve kategori filtreli sürümlerini) kullanır. Bir veri bilimi projesinde bu kaynaktan gelen ham verinin **neyi ölçtüğü ve neyi ölçmediği** net biçimde bilinmelidir.

### 4.1. Google Trends Nedir ve Neyi Ölçer?

- **Göreli ilgi ve ani artış (trending) sinyalidir:** Google Trends; kesin satış adedi, ciro, stok talebi veya tam arama sayacı **değildir**. Belirli bir coğrafya (`geo=TR`) ve yakın zaman penceresi içinde hangi konuların **normal düzeyine göre ani biçimde daha sık arandığını** gösterir.
- **Örnekleme ve normalizasyon içerir:** Google, tüm aramaların anonimleştirilmiş bir örneklemi üzerinden normalize edilmiş göreli ilgi puanları üretir; dolayısıyla farklı günlerde veya farklı kategorilerde görülen değerler doğrudan "X bin ürün satıldı" şeklinde yorumlanamaz.

### 4.2. Çekilen Alanların Gerçek Anlamı

| Sayfa / Çıktı Alanı | Örnek Değer | Gerçek Anlamı |
|---|---|---|
| `arama_hacmi` *(Ajan 1 iç alanı)* | `500+`, `50 B+`, `100 B+` | Kesin arama adedi değil, Google Trends'in kaba **alt sınır eşiğidir** (`50 B+` = seçilen pencerede en az 50 bin civarı arama). Aradaki gerçek sayı 51 bin de olabilir, 95 bin de. Ajan 1 → Ajan 2 zarfında ayrı sayısal alan olarak değil, `reklam_metni` / `trend_gerekcesi` metni içinde taşınır. **Dolgu uyarısı:** Güncel ayrıştırıcı (`_google_trends_satir_ayristir`) hacim metnini sayfadan okuyamadığında hâlâ varsayılan `"500+"` değerini yazmaktadır; bu değer Google'dan gelen gerçek bir ölçüm değil, yer tutucudur. |
| `artis_orani` *(Ajan 1 iç alanı)* | `%100+`, `%1.000` | İlgili terimin önceki referans dönemine kıyasla arama sıklığındaki **göreli sıçrama** oranıdır. Küçük tabanlı bir terim (ör. 100 → 1.100 arama) `%1.000` artış gösterebilir; tek başına yüksek talep kanıtı değildir. Ajan 1 → Ajan 2 zarfında metin içinde taşınır. **Dolgu uyarısı:** Artış yüzdesi sayfada okunamazsa yazılan `"%100+"` ölçüm değil, varsayılan dolgu değeridir. |
| `category` parametresi (`2`, `16`, `17`, `18` / Genel) | `category=2` (Güzellik ve Moda), `category=16` (Alışveriş), `category=17` (Spor), `category=18` (Teknoloji) | Canlı Google Trends Türkiye sayfasının etiketleriyle doğrulanmış kategori numaralarıdır (18.12.2026): **`2` = Güzellik ve Moda**, **`16` = Alışveriş**, **`17` = Spor**, **`18` = Teknoloji**. *(Not: İlk sürümde `category=18` yanlışlıkla "Alışveriş" olarak kullanılmıştı; Ajan 1 PR #124 ile doğru kategori numaralarına çekilmiştir.)* Genel akış ve `category=17` (Spor), maç skoru ve gündem haberlerini içerdiğinden perakende modunda süzülür. |
| `iliskili_aramalar` *(Ajan 1 iç alanı)* | `["kışlık bot", "indirim"]` | Trend satırıyla birlikte en sık aranan bağlam ifadeleridir; terimin **ticari ürün arayışı mı yoksa haber/gündem/lüks marka gürültüsü mü** olduğunu ayırt etmede kullanılır (ör. `"çanta"` trendinin ilişkili aramasında `"hermes çanta fiyatları"` görülünce lüks marka olarak elenir). |
| `trend_kanit` *(perakende modu)* | `canli_trend` / `mevsimsel` | Kaydın o günkü canlı Google Trends eşleşmesiyle mi (`canli_trend`) yoksa canlı eşleşme bulunamadığı için mevsime uygun ürün kataloğundan mı (`mevsimsel`) seçildiğini açıkça belirtir (`docs/mesaj-bicimi.md` §2.3). |

### 4.3. Trend Olmak ≠ Ticari Satın Alma Talebi (Yorumlama Sınırları)

Bir anahtar kelimenin Google Trends'te yükselmesi **her zaman satın alma niyeti** anlamına gelmez:

- **Haber, kriz ve gündem gürültüsü:** Bir marka veya ürün adı; zam haberi, boykot, geri çağırma, magazin olayı veya lüks bir moda eviyle ilgili viral bir haber yüzünden trend olabilir (ör. indirim marketi **A101** hedef kitlesi için lüks moda evi **Hermès** önerilmesi gerçekçi bir perakende kararı değildir).
- **Kategori dışı düşüş (silent fallback) riski:** Alışveriş/Moda sekmesinde o an yeterli eşleşme bulunamadığında genel/spor trendlerine düşmek, Moda kampanyası isteyen bir kullanıcıya *futbol maçı* (`Kocaelispor Gençlerbirliği` vb.) temalı anlamsız reklam metni üretilmesine yol açar. Bu nedenle alakasız trendler ve hedef fiyat bandı dışındaki lüks markalar açık kapsam/segment filtresiyle elenmelidir.
- **Mevsimsellik ve kısa ömür:** Trending Now (ani yükseliş) listesi saatlik/günlük dalgalanır; aktüel ürün planlaması gibi tedarik gerektiren kararlarda tek başına değil, ürün tipi + perakendeci fiyat bandı + geçmiş kampanya performansıyla birlikte yorumlanmalıdır.

### 4.4. `hacim_puana_cevir()` (`trend_puani`) ile Google Trends 0–100 İndeksi Arasındaki Fark

Bu iki metrik **aynı şey değildir** ve sunum/analizlerde birbirine karıştırılmamalıdır:

| Özellik | Google Trends'in Kendi 0–100 İndeksi | PrimeBee `hacim_puana_cevir()` (`trend_puani`) |
|---|---|---|
| **Kaynak** | Google Trends zaman serisi grafiği ("Zaman içindeki ilgi") | `src/ajan1_toplayici.py` içinde kaba `arama_hacmi` metninden **bizim türettiğimiz** sıralama puanı (Ajan 1 → Ajan 2 zarfındaki tek sayısal trend alanı) |
| **Hesaplama mantığı** | Seçilen dönem ve bölgedeki en yüksek arama payı `100` kabul edilir; diğer noktalar buna oranlanır. | Kaba hacim basamağına sabit taban puan atanır (`<500`: 50, `500+`: 58, `5 B+`: 64, `10 B+`: 72, `50 B+`: 80, `100 B+`: 88, `500 B+`: 95) ve liste sırasına göre `min(sira_indeksi, 5)` düşülür. Hacim metninde sayı okunamazsa yalnızca sıraya bağlı `max(30, 90 − 8·sıra)` kullanılır; perakende modundaki `trend_kanit: "mevsimsel"` kayıtlarda ise sabit **`40`** atanır. |
| **Yorum** | Zaman içinde göreli zirve karşılaştırması | Ajan 1 → Ajan 2 sözleşmesinde (`0–100` tam sayı) kaba hacim eşiklerini veya mevsimsel önceliği sayısal olarak sıralamaya yarayan **türetilmiş öncelik skoru** (Google indeksi değildir) |

---

## 5. Yerli Üretici Listesi (#135)

`data/yerli-ureticiler.csv`: Ajan 1'in ürün topladığı, Ajan 3'ün de üreticiyi doğruladığı ortak liste (UTF-8, virgül ayraçlı).

| Alan | Açıklama |
|---|---|
| `uretici` | Üretici / marka adı (benzersiz) |
| `site` | Katalog sitesinin alan adı |
| `urun_grubu` | Ana ürün grubu |
| `kanit_url` | Üretici olduğunu anlatan sayfa |
| `kanit_notu` | O sayfada ne yazdığının kısa özeti (firmanın kendi beyanıdır) |
| `robots_durumu` | `robots.txt` durumu ve varsa yasak adres türü |
| `kontrol_tarihi` | Kanıtın ve `robots.txt` dosyasının kontrol edildiği tarih |
| `toplama` | `aktif` veya nedeniyle birlikte `pasif: …` |
| `katalog_sayfalari` | Okunacak katalog sayfaları, `\|` ile ayrılır |

---

## 6. Günlük Arama İlgisi (#136)

`data/trend-gunluk.csv`: Google Trends'in günlük sayıları (Türkiye, son 90 gün), SerpApi'nin ücretsiz planıyla alınır. Anahtar yalnız `SERPAPI_API_KEY` ortam değişkeninden okunur, depoya yazılmaz. Hesap `src/ajan1_trend.py` içindedir:

**Artış = son 7 günün ortalaması ÷ önceki 28 günün ortalaması − 1**

| Alan | Açıklama |
|---|---|
| `cekim_tarihi` | Verinin alındığı gün; aynı gün aynı ürün tipi ikinci kez eklenmez |
| `urun_tipi` | Katalogdaki ürün tipi |
| `arama` | Google Trends'te aranan kelime (bir sorguda en fazla 5) |
| `tarih` | Sayının ait olduğu gün (çekim günü bitmediği için alınmaz) |
| `ilgi` | 0–100 arası ilgi; `<1` değeri 0,5 yazılır. Farklı aramaların ham sayıları karşılaştırılmaz, artış yüzdeleri karşılaştırılır |

Az aranan kelimeler çok arananlarla aynı sorguda 0–1'e yuvarlandığı için sorgular arama hacmine göre gruplanır (`ARAMA_GRUPLARI`, 5 sorgu). 35 günün biri eksikse ya da önceki 28 günün ortalaması 5'in altındaysa artış hesaplanmaz, "trend verisi yetersiz" yazılır. O gün veri gelmezse tarihi belli son kayıt kullanılır; o da yoksa artış boş kalır ve "trend verisi alınamadı" yazılır.
