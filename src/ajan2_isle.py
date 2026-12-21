"""Ajan 2 - İŞLEME: Ajan 1 verisini şirketin geçmiş verisiyle birleştirir, reklam metni türetir,
TF-IDF + kosinüs benzerliğiyle rakip metinlere benzerliği ölçer ve Ajan 3'e gidecek zarfı hazırlar.

Metin türetme KURAL/ŞABLON tabanlıdır (kanala göre ton, şirket verisinde en iyi çalışan fırsat kelimesi,
Ajan 1'in trend kelimeleri). Benzerlik KELİME (sözcüksel) benzerliğidir, anlamsal değildir.
"""
import json
import math
import re
import unicodedata
from collections import Counter

import pandas as pd

GEREKLI_SUTUNLAR = ["kanal", "kategori", "hedef_bolge", "trend_kelime", "tiklama", "gosterim",
                    "donusum", "harcama_tl", "gelir_tl"]

KONU_SOZLUGU = {"kis-sezonu": "Kış Sezonu", "termal-iclik": "Termal İçlik", "kislik-bot": "Kışlık Bot"}
FIRSAT_SOZLUGU = {"indirim": "İndirim", "firsat": "Fırsat", "kampanya": "Kampanya",
                  "yeni-sezon": "Yeni Sezon", "trend-urun": "Trend Ürün"}
BASLIK_SABLONLARI = {
    "Meta Ads": "{konu} Zamanı: PrimeBee ile {firsat} Fırsatı",
    "Google Ads": "{konu} Ürünlerinde {firsat} — PrimeBee",
    "TikTok Ads": "Herkes {konu} Konuşuyor: PrimeBee {firsat}",
    "E-posta": "Size Özel {konu} {firsat} Duyurusu",
    "SEO": "{konu} Rehberi ve {firsat} Seçenekleri",
}
METIN_SABLONLARI = {
    "Meta Ads": "{konu} ürünlerini PrimeBee ile keşfedin. {firsat_k} fırsatını kaçırmadan sepetinizi oluşturun.",
    "Google Ads": "{konu} arayanlar için PrimeBee ile {firsat_k} fırsatı sizi bekliyor. Hemen inceleyin ve siparişinizi verin.",
    "TikTok Ads": "{konu} trendini kaçırma! PrimeBee ile {firsat_k} fırsatını şimdi gör.",
    "E-posta": "Sizin için seçtik: {konu} ürünlerinde PrimeBee {firsat_k} fırsatı. Bu avantajı kaçırmamak için bağlantıya tıklayın.",
    "SEO": "{konu} seçeneklerini karşılaştırın ve PrimeBee ile {firsat_k} fırsatlarını detaylı rehberimizde inceleyin.",
}
DURAK_KELIMELER = {"ve", "ile", "bir", "icin", "de", "da", "bu", "mi", "mu", "en", "cok"}
TR_ASCII = str.maketrans("çğıöşü", "cgiosu")


def tr_kucuk(metin):
    return metin.replace("İ", "i").replace("I", "ı").lower()


def ascii_katla(metin):
    """Türkçe harfleri ve aksanları (é, â ...) ASCII karşılığına indirger: Elazığspor ile Elazigspor aynı kelime olur."""
    metin = tr_kucuk(metin).translate(TR_ASCII)
    return "".join(c for c in unicodedata.normalize("NFKD", metin) if not unicodedata.combining(c))


def kelimeler(metin):
    return [k for k in re.findall(r"[a-z0-9]+", ascii_katla(metin)) if k not in DURAK_KELIMELER]


def tfidf_vektorleri(belgeler):
    """Her belge için L2-normlu TF-IDF vektörü (sözlük: kelime -> ağırlık)."""
    liste = [kelimeler(b) for b in belgeler]
    n = len(liste)
    df = Counter()
    for k in liste:
        df.update(set(k))
    idf = {t: math.log((1 + n) / (1 + d)) + 1 for t, d in df.items()}
    vektorler = []
    for k in liste:
        tf = Counter(k)
        v = {t: tf[t] * idf[t] for t in tf}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vektorler.append({t: x / norm for t, x in v.items()})
    return vektorler


def kosinus(a, b):
    return sum(x * b.get(t, 0.0) for t, x in a.items())


def benzerlik_skoru(uretilen, rakip_metinler):
    """Üretilen metnin rakip metinlerle en yüksek TF-IDF kosinüs benzerliği (0-1, 2 basamak)."""
    vek = tfidf_vektorleri([uretilen] + list(rakip_metinler))
    return round(max(kosinus(vek[0], v) for v in vek[1:]), 2)


def sirket_verisi_oku(yol):
    df = pd.read_csv(yol, encoding="utf-8")
    eksik = [c for c in GEREKLI_SUTUNLAR if c not in df.columns]
    if eksik:
        raise ValueError(f"Şirket verisinde eksik sütun(lar): {', '.join(eksik)}")
    return df


def kanal_gecmisi(df, kategori):
    """Kanal bazlı geçmiş: CPA = Σ harcama / Σ dönüşüm.
    Kanalın seçilen kategoride satırı varsa CPA yalnızca o satırlardan hesaplanır ('kategori');
    yoksa kanalın tüm geçmişinden ('kanal_geneli'). Sıralama bu CPA'ya göre yapılır."""
    def cpa_tablosu(alt):
        t = alt.groupby("kanal").agg(harcama=("harcama_tl", "sum"), donusum=("donusum", "sum")).reset_index()
        t["cpa"] = t["harcama"] / t["donusum"]
        return t

    kendi = cpa_tablosu(df[df["kategori"] == kategori])
    kendi["gecmis"] = "kategori"
    genel = cpa_tablosu(df[~df["kanal"].isin(kendi["kanal"])])
    genel["gecmis"] = "kanal_geneli"
    parcalar = [t for t in (kendi, genel) if not t.empty]
    return pd.concat(parcalar, ignore_index=True).sort_values("cpa").reset_index(drop=True)


def en_iyi_firsat_kelimesi(df, kategori):
    """Şirket verisinde kategorinin ROAS'ı en yüksek olan trend_kelime'si (yoksa tüm veride)."""
    alt = df[df["kategori"] == kategori]
    alt = alt if len(alt) else df
    g = alt.groupby("trend_kelime").agg(gelir=("gelir_tl", "sum"), harcama=("harcama_tl", "sum"))
    return (g["gelir"] / g["harcama"]).idxmax()


def baslik_yap(kelime, sozluk):
    return sozluk.get(kelime) or " ".join(p.capitalize() for p in kelime.split("-"))


def metin_uret(kanal, konu, firsat):
    kalip_b = BASLIK_SABLONLARI.get(kanal, BASLIK_SABLONLARI["Meta Ads"])
    kalip_m = METIN_SABLONLARI.get(kanal, METIN_SABLONLARI["Meta Ads"])
    return (kalip_b.format(konu=konu, firsat=firsat),
            kalip_m.format(konu=konu, firsat_k=tr_kucuk(firsat)))


TREND_CUMLELERI = {
    "canli_trend": "Arama ilgisi şu an yükselişte.",
    "mevsimsel": "Mevsime uygun bir seçim.",
}
PERAKENDE_BASLIK = {
    "Meta Ads": "{perakendeci} Aktüel İçin {marka} {urun} ({bant})",
    "Google Ads": "{marka} {urun} — {perakendeci} Aktüel, {bant}",
    "TikTok Ads": "{perakendeci} Rafı İçin {marka} {urun}: {bant}",
    "E-posta": "{perakendeci} Aktüel Önerisi: {marka} {urun} ({bant})",
    "SEO": "{marka} {urun} Fiyat ve {perakendeci} Aktüel Seçeneği",
}
PERAKENDE_METIN = {
    "Meta Ads": "{perakendeci} aktüel rafı için {marka} {urun} ({bant}). {trend_cumle}{ornek}",
    "Google Ads": "{marka} {urun}, {bant} fiyat bandında {perakendeci} aktüel adayı. {trend_cumle}{ornek}",
    "TikTok Ads": "{perakendeci} için yerli marka {marka} {urun} ({bant}) önerisi. {trend_cumle}{ornek}",
    "E-posta": "Öne çıkan aktüel adayı: {marka} {urun} ({perakendeci}, {bant}). {trend_cumle}{ornek}",
    "SEO": "{perakendeci} aktüel kapsamında {marka} {urun} ürünleri {bant} bandında. {trend_cumle}{ornek}",
}
_PERAKENDE_ZORUNLU = ("hedef_perakendeci", "yerli_marka", "urun_tipi", "aktuel_fiyat_bandi_tl", "trend_gerekcesi")


def perakende_mi(kayit):
    """Kaydın Ajan 1 perakende modu alanlarını taşıyıp taşımadığını kontrol eder (#118)."""
    return all(kayit.get(a) not in (None, "") for a in _PERAKENDE_ZORUNLU)


def perakende_metin_uret(kanal, kayit):
    """Perakende kaydı için kanal tonunda başlık ve metin üretir; mevsimsel kayıtta yükseliş iddiası kurmaz."""
    kalip_b = PERAKENDE_BASLIK.get(kanal, PERAKENDE_BASLIK["Meta Ads"])
    kalip_m = PERAKENDE_METIN.get(kanal, PERAKENDE_METIN["Meta Ads"])
    ornekler = kayit.get("ornek_urunler") or []
    ornek = ""
    if ornekler and isinstance(ornekler[0], dict) and ornekler[0].get("ad"):
        ilk = ornekler[0]
        fiyat = ilk.get("fiyat_tl")
        if isinstance(fiyat, (int, float)) and not isinstance(fiyat, bool):
            ornek = f" Örnek: {ilk['ad']} ({fiyat:.2f} TL)."
        else:
            ornek = f" Örnek: {ilk['ad']}."
    alanlar = {
        "marka": kayit["yerli_marka"],
        "urun": kayit["urun_tipi"],
        "perakendeci": kayit["hedef_perakendeci"],
        "bant": kayit["aktuel_fiyat_bandi_tl"],
        "trend_cumle": TREND_CUMLELERI.get(kayit.get("trend_kanit"), ""),
        "ornek": ornek,
    }
    baslik = kalip_b.format(**alanlar)
    metin = re.sub(r"\s+", " ", kalip_m.format(**alanlar)).strip()
    return baslik, metin


def perakende_alanlari(kayit):
    """Perakende kaydından kampanya satırına eklenecek alanları döndürür (#118)."""
    if not perakende_mi(kayit):
        return {}
    return {
        "yerli_marka": kayit["yerli_marka"],
        "urun_tipi": kayit["urun_tipi"],
        "aktuel_fiyat_bandi_tl": kayit["aktuel_fiyat_bandi_tl"],
        "trend_gerekcesi": kayit["trend_gerekcesi"],
    }


def uret(mesaj, df, simdi, toplam_butce=10000.0, hedef_cpa_max=80.0, kampanya_sayisi=3, haric_kanallar=()):
    """Doğrulanmış Ajan 1 mesajından 'Ajan 2 -> Ajan 3' zarfını (docs/mesaj-bicimi.md §3) üretir."""
    from ajan2_dogrula import zaman_yaz  # aynı klasör

    kayitlar = sorted(mesaj["veriler"], key=lambda k: -k["trend_puani"])
    kategori, bolge = mesaj["kategori"], kayitlar[0]["hedef_bolge"]
    rakip_metinler = [f"{k['reklam_baslik']} {k['reklam_metni']}" for k in kayitlar]
    firsat = baslik_yap(en_iyi_firsat_kelimesi(df, kategori), FIRSAT_SOZLUGU)
    adaylar = kanal_gecmisi(df, kategori)
    adaylar = adaylar[~adaylar["kanal"].isin(list(haric_kanallar))].head(kampanya_sayisi)  # Ajan 3 reddinden sonra elenen kanallar
    if adaylar.empty:
        raise ValueError("Önerilecek kanal kalmadı (haric_kanallar çok fazla).")
    harcama = round(toplam_butce / len(adaylar), 2)

    kampanyalar = []
    for i, aday in enumerate(adaylar.itertuples(index=False), start=1):
        kayit = kayitlar[(i - 1) % len(kayitlar)]
        if perakende_mi(kayit):
            baslik, metin = perakende_metin_uret(aday.kanal, kayit)
        else:
            konu = baslik_yap(kayit["trend_kelime"], KONU_SOZLUGU)
            baslik, metin = metin_uret(aday.kanal, konu, firsat)
        donusum = max(1, math.floor(harcama / aday.cpa))
        satir = {
            "kampanya_kodu": f"CMP-OPT-{i:02d}", "kanal": aday.kanal, "kategori": kategori, "hedef_bolge": bolge,
            "uretilmis_baslik": baslik, "uretilmis_metin": metin,
            "benzerlik_skoru": benzerlik_skoru(f"{baslik} {metin}", rakip_metinler),
            "planlanan_harcama_tl": harcama, "beklenen_donusum": donusum,
            "simule_cpa_tl": round(harcama / donusum, 2), "hedef_cpa_max": round(float(hedef_cpa_max), 2),
        }
        if perakende_mi(kayit):
            satir.update(perakende_alanlari(kayit))
        satir["_gecmis"] = aday.gecmis  # sadece ekran özeti için; çıktıdan atılır
        kampanyalar.append(satir)
    kaynaklar = sorted({k["kaynak"] for k in kayitlar})
    zarf = {"durum": "onay", "gonderen_ajan": "ajan2", "hedef_ajan": "ajan3", "zaman_damgasi": zaman_yaz(simdi),
            "oneri_id": f"PROP-{simdi:%Y%m}-01", "kaynak": "PrimeBee Sentetik + " + " + ".join(kaynaklar) + " NLP",
            "uretim_zamani": zaman_yaz(simdi), "onerilen_kampanyalar": kampanyalar}
    perakende_kayitlari = [k for k in kayitlar if perakende_mi(k)]
    if perakende_kayitlari:  # #118: Ajan 3 tek başına çalışınca da perakende modunu görsün
        ilk = perakende_kayitlari[0]
        zarf["hedef_perakendeci"] = mesaj.get("hedef_perakendeci") or ilk["hedef_perakendeci"]
        for alan in ("aktuel_fiyat_min_tl", "aktuel_fiyat_max_tl"):
            deger = mesaj.get(alan, ilk.get(alan))
            if deger is not None:
                zarf[alan] = deger
    return zarf


def json_yaz(nesne, yol):
    """JSON yazar; planlanan_harcama_tl, simule_cpa_tl, hedef_cpa_max ve benzerlik_skoru tam 2 ondalıkla çıkar (4500.00)."""
    ONDALIK = {"planlanan_harcama_tl", "simule_cpa_tl", "hedef_cpa_max", "benzerlik_skoru"}

    def hazirla(x):
        if isinstance(x, dict):
            return {k: (f"@@{v:.2f}@@" if k in ONDALIK else hazirla(v)) for k, v in x.items() if not k.startswith("_")}
        if isinstance(x, list):
            return [hazirla(i) for i in x]
        return x

    metin = json.dumps(hazirla(nesne), ensure_ascii=False, indent=2)
    metin = re.sub(r'"@@(-?\d+\.\d{2})@@"', r"\1", metin)
    with open(yol, "w", encoding="utf-8", newline="\n") as f:
        f.write(metin + "\n")
