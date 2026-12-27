"""Ajan 3 - BAĞIMSIZ DENETİM: segment uyumu (#118) ve ham veriden bağımsız yeniden hesaplama (#121).

İki denetim içerir; ikisi de Ajan 2'nin hesaplarına güvenmeden çalışır:

1. ``segment_denetle``: Kampanya; hedef yerli perakendeci (A101 / BİM / Şok / Migros), yerli marka ve
   aktüel fiyat bandıyla uyumlu mu? Lüks marka (Hermès vb.) veya spor/maç gündemi (Kocaelispor,
   "puan durumu" vb.) içeren kampanyalar ``segment_uyumsuzlugu`` ile reddedilir. Ham veri gerektirmez.
2. ``ham_veri_denetle``: Ajan 1 çıktısı ve şirket CSV'si verildiğinde ``beklenen_donusum``,
   ``benzerlik_skoru``, kategori/bölge ve yerli marka-ürün kaynak eşleşmesi ham veriden yeniden
   hesaplanır. Uyuşmazlık ``ham_veri_uyumsuzlugu`` ile reddedilir.

Bilinçli bağımsızlık: Marka/spor listeleri ve TF-IDF hesabı Ajan 1/Ajan 2 modüllerinden import
edilmez; Ajan 3 kendi kopyasını tutar. Böylece önceki ajanlardaki bir hata Ajan 3'e taşınmaz.
"""
from __future__ import annotations

import csv
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

PERAKENDECILER = ("A101", "BİM", "Şok", "Migros")
BEKLENEN_KATEGORI = "Moda"

URETICI_CSV = Path(__file__).resolve().parent.parent / "data" / "yerli-ureticiler.csv"


def _ureticileri_oku(yol: Path = URETICI_CSV) -> Tuple[str, ...]:
    """Yerli üretici adları; Ajan 1 ile aynı CSV, ama kendi okuyucusuyla (#135)."""
    with yol.open("r", encoding="utf-8", newline="") as f:
        return tuple(satir["uretici"] for satir in csv.DictReader(f))


# Üretici listesi + #118 döneminde toplanan markalar (eski runs/ kayıtlarının denetlenebilmesi için)
YERLI_MARKALAR = _ureticileri_oku() + (
    "LC Waikiki", "DeFacto", "Koton", "FLO", "Kinetix", "Polaris", "Penti",
    "Lumberjack", "Mavi", "Colin's", "Hotiç", "İnci", "Loft",
)

LUKS_MARKALAR = (
    "hermès", "gucci", "louis vuitton", "prada", "chanel", "dior", "balenciaga",
    "versace", "burberry", "fendi", "bottega veneta", "saint laurent", "moncler",
    "canada goose", "valentino", "givenchy", "celine", "loewe", "miu miu",
)

SPOR_GUNDEM_TERIMLERI = (
    "maç", "maçı", "puan durumu", "puan durumları", "süper lig", "fenerbahçe", "galatasaray",
    "beşiktaş", "kasımpaşa", "göztepe", "gençlerbirliği", "transfer", "şampiyonlar ligi",
    "uefa", "fifa", "nba", "canlı izle", "skor", "spor toto",
)
# "Kocaelispor", "Elazığspor", "Trabzonspor" gibi kulüp adları: kelime "spor" ile biter.
# "spor ayakkabı" (ayrı kelime) ve "sporcu" (spor ile bitmez) eşleşmez.
KULUP_ADI_RE = re.compile(r"(?<![a-z0-9])[a-z]{3,}spor(?![a-z0-9])")

TARANAN_METIN_ALANLARI = ("uretilmis_baslik", "uretilmis_metin", "yerli_marka", "urun_tipi", "trend_gerekcesi")
PERAKENDE_ALANLARI = ("yerli_marka", "urun_tipi", "aktuel_fiyat_bandi_tl", "trend_gerekcesi")

BENZERLIK_TOLERANSI = 0.05  # TF-IDF yeniden hesabında yuvarlama / belirteçleme farkı payı
DONUSUM_TOLERANSI = 1       # floor() yuvarlaması için ±1 dönüşüm payı
FIYAT_TOLERANSI_TL = 0.5

SEGMENT = "segment_uyumsuzlugu"
HAM_VERI = "ham_veri_uyumsuzlugu"


# ---------------------------------------------------------------- metin yardımcıları

def sade(metin: Any) -> str:
    """Türkçe küçük harf + aksan katlama: 'BİM' -> 'bim', 'Hermès' -> 'hermes', 'Elazığspor' -> 'elazigspor'."""
    metin = str(metin or "").replace("İ", "i").replace("I", "ı").lower().replace("ı", "i")
    ayrik = unicodedata.normalize("NFKD", metin)
    return "".join(h for h in ayrik if not unicodedata.combining(h))


def _terim_bul(metin: str, terimler: Iterable[str]) -> Optional[str]:
    """Metinde tam kelime olarak geçen ilk terimi döndürür (aksan ve büyük/küçük harf duyarsız)."""
    s = sade(metin)
    for terim in terimler:
        if re.search(r"(?<![a-z0-9])" + re.escape(sade(terim)) + r"(?![a-z0-9])", s):
            return terim
    return None


def spor_gundem_bul(metin: str) -> Optional[str]:
    terim = _terim_bul(metin, SPOR_GUNDEM_TERIMLERI)
    if terim:
        return terim
    eslesme = KULUP_ADI_RE.search(sade(metin))
    return eslesme.group(0) if eslesme else None


def _sayi(deger: Any) -> Optional[float]:
    if isinstance(deger, bool) or not isinstance(deger, (int, float)):
        return None
    return float(deger) if math.isfinite(deger) else None


def _tl_oku(metin: str) -> float:
    """'1.800' -> 1800.0, '549,90' -> 549.9 (Türkçe binlik nokta, ondalık virgül)."""
    return float(metin.replace(".", "").replace(",", "."))


def fiyat_bandi(kampanya: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    """Kampanyanın aktüel fiyat bandı: önce sayısal min/max alanları, yoksa '399–549 TL' metni."""
    alt, ust = _sayi(kampanya.get("aktuel_fiyat_min_tl")), _sayi(kampanya.get("aktuel_fiyat_max_tl"))
    if alt is not None and ust is not None:
        return (min(alt, ust), max(alt, ust))
    sayilar = re.findall(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?", str(kampanya.get("aktuel_fiyat_bandi_tl") or ""))
    if not sayilar:
        return None
    degerler = [_tl_oku(s) for s in sayilar[:2]]
    return (min(degerler), max(degerler))


def _sorun(kampanya_kodu: str, alan: str, hata_turu: str, mesaj: str, **ek: Any) -> Dict[str, Any]:
    sonuc = {"kampanya_kodu": kampanya_kodu, "alan": alan, "hata_turu": hata_turu}
    sonuc.update(ek)
    sonuc["mesaj"] = mesaj
    return sonuc


def perakende_modu(mesaj: Dict[str, Any]) -> bool:
    """Zarf perakendeci bağlamı taşıyor ya da herhangi bir kampanyada perakende alanı var mı?"""
    if mesaj.get("hedef_perakendeci"):
        return True
    return any(
        isinstance(k, dict) and any(k.get(a) not in (None, "") for a in PERAKENDE_ALANLARI)
        for k in mesaj.get("onerilen_kampanyalar", [])
    )


def istenen_bant(mesaj: Dict[str, Any], ajan1: Optional[Dict[str, Any]] = None) -> Optional[Tuple[float, float]]:
    """Kullanıcının istediği aktüel fiyat bandı: Ajan 2 zarfı, yoksa Ajan 1 zarfı."""
    for kaynak in (mesaj, ajan1 or {}):
        alt, ust = _sayi(kaynak.get("aktuel_fiyat_min_tl")), _sayi(kaynak.get("aktuel_fiyat_max_tl"))
        if alt is not None and ust is not None:
            return (min(alt, ust), max(alt, ust))
    return None


# ---------------------------------------------------------------- 1. segment denetimi (#118)

def segment_denetle(mesaj: Dict[str, Any], ajan1: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Perakendeci–marka–fiyat segment uyumu. Lüks marka ve spor gündemi her modda denetlenir."""
    sorunlar: List[Dict[str, Any]] = []
    perakende = perakende_modu(mesaj)
    bant = istenen_bant(mesaj, ajan1)
    zarf_perakendeci = mesaj.get("hedef_perakendeci") or (ajan1 or {}).get("hedef_perakendeci")
    yerli_sade = {sade(m) for m in YERLI_MARKALAR}
    perakendeci_sade = {sade(p) for p in PERAKENDECILER}

    for kampanya in mesaj.get("onerilen_kampanyalar", []):
        kod = str(kampanya.get("kampanya_kodu") or "?")

        for alan in TARANAN_METIN_ALANLARI:
            metin = kampanya.get(alan)
            if not isinstance(metin, str) or not metin.strip():
                continue
            luks = _terim_bul(metin, LUKS_MARKALAR)
            if luks:
                sorunlar.append(_sorun(kod, alan, SEGMENT, f"'{luks}' lüks marka; yerli perakendeci aktüel ürününe uygun değil.", mevcut_metin=metin))
                break
            spor = spor_gundem_bul(metin)
            if spor:
                sorunlar.append(_sorun(kod, alan, SEGMENT, f"'{spor}' spor/maç gündemi; giyim–ayakkabı aktüel kampanyasıyla ilgisiz.", mevcut_metin=metin))
                break

        if not perakende:
            continue

        eksik = [a for a in PERAKENDE_ALANLARI if not str(kampanya.get(a) or "").strip()]
        for alan in eksik:
            sorunlar.append(_sorun(kod, alan, "eksik_alan", f"Perakende modunda {alan} alanı boş bırakılamaz."))

        perakendeci = kampanya.get("hedef_perakendeci") or zarf_perakendeci
        if sade(perakendeci) not in perakendeci_sade:
            sorunlar.append(_sorun(kod, "hedef_perakendeci", SEGMENT, f"Hedef perakendeci {perakendeci!r} desteklenmiyor; {', '.join(PERAKENDECILER)} olmalı."))

        marka = kampanya.get("yerli_marka")
        if "yerli_marka" not in eksik and sade(marka) not in yerli_sade:
            sorunlar.append(_sorun(kod, "yerli_marka", SEGMENT, f"{marka!r} yerli giyim–ayakkabı marka listesinde değil."))

        if kampanya.get("kategori") != BEKLENEN_KATEGORI:
            sorunlar.append(_sorun(kod, "kategori", SEGMENT, f"Perakende aktüel modunda kategori '{BEKLENEN_KATEGORI}' olmalı (gelen: {kampanya.get('kategori')!r})."))

        k_bant = fiyat_bandi(kampanya)
        if "aktuel_fiyat_bandi_tl" not in eksik and k_bant is None:
            sorunlar.append(_sorun(kod, "aktuel_fiyat_bandi_tl", "gecersiz_deger", "aktuel_fiyat_bandi_tl okunamadı (ör. '399–549 TL')."))
        elif k_bant and bant and (k_bant[0] < bant[0] - FIYAT_TOLERANSI_TL or k_bant[1] > bant[1] + FIYAT_TOLERANSI_TL):
            sorunlar.append(_sorun(
                kod, "aktuel_fiyat_bandi_tl", SEGMENT,
                f"Önerilen bant {k_bant[0]:.2f}–{k_bant[1]:.2f} TL, istenen aktüel bant {bant[0]:.2f}–{bant[1]:.2f} TL dışında.",
            ))
    return sorunlar


# ---------------------------------------------------------------- 2. ham veri denetimi (#121)

# Ajan 2'nin (PR #126) belirteçleme kuralıyla aynı: Türkçe harf ve aksanlar ASCII'ye katlanır
# (Elazığspor == Elazigspor), durak kelimeler ASCII yazılır. Kural farklı olursa ±0.05 tolerans aşılabilir.
DURAK_KELIMELER = {"ve", "ile", "bir", "icin", "de", "da", "bu", "mi", "mu", "en", "cok"}


def _kelimeler(metin: str) -> List[str]:
    return [k for k in re.findall(r"[a-z0-9]+", sade(metin)) if k not in DURAK_KELIMELER]


def tfidf_benzerlik(uretilen: str, rakip_metinler: List[str]) -> float:
    """Üretilen metnin rakip metinlere en yüksek TF-IDF kosinüs benzerliği (docs/mesaj-bicimi.md §3.1)."""
    belgeler = [_kelimeler(b) for b in [uretilen] + list(rakip_metinler)]
    n = len(belgeler)
    df = Counter()
    for b in belgeler:
        df.update(set(b))
    idf = {t: math.log((1 + n) / (1 + d)) + 1 for t, d in df.items()}
    vektorler = []
    for b in belgeler:
        tf = Counter(b)
        v = {t: tf[t] * idf[t] for t in tf}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vektorler.append({t: x / norm for t, x in v.items()})
    return round(max(sum(x * v.get(t, 0.0) for t, x in vektorler[0].items()) for v in vektorler[1:]), 2)


def sirket_csv_oku(yol: Path) -> List[Dict[str, Any]]:
    gerekli = {"kanal", "kategori", "hedef_bolge", "donusum", "harcama_tl"}
    with open(yol, encoding="utf-8", newline="") as f:
        okuyucu = csv.DictReader(f)
        eksik = gerekli - set(okuyucu.fieldnames or [])
        if eksik:
            raise ValueError(f"Şirket CSV'sinde eksik sütun(lar): {', '.join(sorted(eksik))}")
        return [
            {**satir, "donusum": float(satir["donusum"]), "harcama_tl": float(satir["harcama_tl"])}
            for satir in okuyucu
        ]


def kanal_cpa_araligi(satirlar: List[Dict[str, Any]], kanal: str, kategori: str, bolge: str) -> Optional[Tuple[float, float]]:
    """Kanalın geçmiş CPA'sı (Σ harcama / Σ dönüşüm) üç olası alt kümede: tüm veri, kategori, kategori+bölge.

    Ajan 2 kanal geçmişini hangi alt kümeden hesaplarsa hesaplasın (#118 sonrası kategori/segment
    filtresi dahil), meşru bir CPA bu aralıkta kalır. Aralık dışı dönüşüm ham veriyle desteklenmez.
    """
    altkumeler = [
        [s for s in satirlar if s["kanal"] == kanal],
        [s for s in satirlar if s["kanal"] == kanal and s["kategori"] == kategori],
        [s for s in satirlar if s["kanal"] == kanal and s["kategori"] == kategori and s["hedef_bolge"] == bolge],
    ]
    cpalar = []
    for alt in altkumeler:
        donusum = sum(s["donusum"] for s in alt)
        if donusum > 0:
            cpalar.append(sum(s["harcama_tl"] for s in alt) / donusum)
    return (min(cpalar), max(cpalar)) if cpalar else None


def ham_veri_denetle(
    mesaj: Dict[str, Any],
    ajan1: Optional[Dict[str, Any]] = None,
    sirket: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Ajan 2 metriklerini Ajan 1 çıktısı ve şirket CSV'sinden bağımsız yeniden hesaplar."""
    sorunlar: List[Dict[str, Any]] = []
    veriler = [v for v in (ajan1 or {}).get("veriler", []) if isinstance(v, dict)]
    rakip_metinler = [f"{v.get('reklam_baslik', '')} {v.get('reklam_metni', '')}".strip() for v in veriler]
    rakip_metinler = [m for m in rakip_metinler if m]
    ajan1_kategori = (ajan1 or {}).get("kategori")
    ajan1_bolgeler = {v.get("hedef_bolge") for v in veriler if v.get("hedef_bolge")}

    for kampanya in mesaj.get("onerilen_kampanyalar", []):
        kod = str(kampanya.get("kampanya_kodu") or "?")

        if sirket is not None:
            harcama = _sayi(kampanya.get("planlanan_harcama_tl"))
            donusum = kampanya.get("beklenen_donusum")
            aralik = kanal_cpa_araligi(sirket, kampanya.get("kanal"), kampanya.get("kategori"), kampanya.get("hedef_bolge"))
            if aralik is None:
                sorunlar.append(_sorun(kod, "kanal", HAM_VERI, f"{kampanya.get('kanal')!r} kanalı şirket verisinde (dönüşümlü) geçmiş kayıt içermiyor."))
            elif harcama and isinstance(donusum, int):
                alt = max(1, math.floor(harcama / aralik[1])) - DONUSUM_TOLERANSI
                ust = max(1, math.floor(harcama / aralik[0])) + DONUSUM_TOLERANSI
                if not alt <= donusum <= ust:
                    sorunlar.append(_sorun(
                        kod, "beklenen_donusum", HAM_VERI,
                        f"{harcama:.2f} TL harcamayla kanalın geçmiş CPA'sı ({aralik[0]:.2f}–{aralik[1]:.2f} TL) "
                        f"{alt}–{ust} dönüşüm destekliyor; belirtilen {donusum}.",
                        mevcut_donusum=donusum, beklenen_aralik=[alt, ust],
                    ))

        if ajan1 is None:
            continue

        uretilen = f"{kampanya.get('uretilmis_baslik', '')} {kampanya.get('uretilmis_metin', '')}"
        skor = _sayi(kampanya.get("benzerlik_skoru"))
        if rakip_metinler and skor is not None:
            yeniden = tfidf_benzerlik(uretilen, rakip_metinler)
            if abs(yeniden - skor) > BENZERLIK_TOLERANSI:
                sorunlar.append(_sorun(
                    kod, "benzerlik_skoru", HAM_VERI,
                    f"Ajan 1 rakip metinlerinden yeniden hesaplanan benzerlik {yeniden:.2f}, belirtilen {skor:.2f} (tolerans ±{BENZERLIK_TOLERANSI:.2f}).",
                    mevcut_deger=skor, yeniden_hesaplanan=yeniden,
                ))

        if ajan1_kategori and kampanya.get("kategori") != ajan1_kategori:
            sorunlar.append(_sorun(kod, "kategori", HAM_VERI, f"Kampanya kategorisi {kampanya.get('kategori')!r}, Ajan 1 verisi {ajan1_kategori!r}."))
        if ajan1_bolgeler and kampanya.get("hedef_bolge") not in ajan1_bolgeler:
            sorunlar.append(_sorun(kod, "hedef_bolge", HAM_VERI, f"{kampanya.get('hedef_bolge')!r} bölgesi Ajan 1 verisinde yok."))

        marka, urun = kampanya.get("yerli_marka"), kampanya.get("urun_tipi")
        if marka and urun:
            kayit = next((v for v in veriler if sade(v.get("yerli_marka")) == sade(marka) and sade(v.get("urun_tipi")) == sade(urun)), None)
            if kayit is None:
                sorunlar.append(_sorun(kod, "yerli_marka", HAM_VERI, f"'{marka} · {urun}' eşleşmesi Ajan 1 verisinde yok (kaynaksız öneri)."))
            else:
                k_bant, g_bant = fiyat_bandi(kampanya), fiyat_bandi(kayit)
                if k_bant and g_bant and (k_bant[1] < g_bant[0] - FIYAT_TOLERANSI_TL or k_bant[0] > g_bant[1] + FIYAT_TOLERANSI_TL):
                    sorunlar.append(_sorun(
                        kod, "aktuel_fiyat_bandi_tl", HAM_VERI,
                        f"Önerilen bant {k_bant[0]:.2f}–{k_bant[1]:.2f} TL, Ajan 1'in gözlediği {g_bant[0]:.2f}–{g_bant[1]:.2f} TL fiyatlarla örtüşmüyor.",
                    ))
    return sorunlar
