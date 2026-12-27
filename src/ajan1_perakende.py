"""PrimeBee Ajan 1 — Yerli perakendeci aktüel ürün modu (#118).

Ajan 1'in "yerli perakendeci (A101 / BİM / Şok / Migros) için yerli giyim–ayakkabı markalarından
aktüel ürün" verisi üretmesi için saf (tarayıcısız, test edilebilir) iş mantığı:

- Giyim–ayakkabı ürün tipleri (anahtar kelimeler ve satıldıkları mevsimler).
- Google Trends satırlarını kapsam/segment filtresinden geçirme: giyim–ayakkabı ürün tipine
  eşleşmeyen (spor/maç, haber) ve lüks marka içeren trendler elenir; sessizce Spor'a düşülmez.

Ürünlerin kendisi yerli üretici kataloglarından gelir: bkz. `ajan1_katalog.py` (#135).
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from typing import Any

PERAKENDECILER = ("A101", "BİM", "Şok", "Migros")
VARSAYILAN_FIYAT_MIN_TL = 150.0
VARSAYILAN_FIYAT_MAX_TL = 750.0

# Google Trends "Şu anda trend olanlar" kategori numaraları (canlı sayfadaki etiketle doğrulandı, 18.12.2026)
TRENDS_KATEGORILERI: dict[str, tuple[int | None, str]] = {
    "GuzellikModa": (2, "Güzellik ve Moda"),
    "Alisveris": (16, "Alışveriş"),
    "Genel": (None, "Tüm trendler"),
}

LUKS_MARKALAR: tuple[str, ...] = (
    "hermès", "hermes", "gucci", "louis vuitton", "prada", "chanel", "dior", "balenciaga",
    "versace", "burberry", "fendi", "bottega veneta", "saint laurent", "moncler",
    "canada goose", "valentino", "givenchy", "celine", "loewe", "miu miu",
)

SPOR_GUNDEM_KELIMELERI: tuple[str, ...] = (
    "maç", "maçı", "mac", "puan durumu", "süper lig", "super lig", "fenerbahçe", "fenerbahce",
    "galatasaray", "beşiktaş", "besiktas", "trabzonspor", "kasımpaşa", "göztepe", "transfer",
    "şampiyonlar ligi", "uefa", "fifa", "nba", "canlı izle", "skor", "spor toto",
)

_KIS, _SOGUK, _HER = ("kis", "sonbahar"), ("kis", "sonbahar", "ilkbahar"), ("kis", "sonbahar", "ilkbahar", "yaz")
# ürün tipi -> anahtar kelimeler ve satıldığı mevsimler. Tip, katalogdaki ürün adından bulunur (#135);
# sıra önemlidir: önce daha belirli olan eşleşir ("külotlu çorap" -> Külotlu Çorap, "termal çorap" -> Termal Giyim,
# "sneaker çorap" -> Çorap).
URUN_TIPLERI: dict[str, dict[str, Any]] = {
    "Termal Giyim": {"anahtar": ("termal", "içlik", "iclik"), "mevsim": _KIS},
    "Ev Ayakkabısı": {"anahtar": ("ev ayakkabı", "ev ayakkabi", "panduf", "ev botu"), "mevsim": _KIS},
    "Külotlu Çorap": {"anahtar": ("külotlu çorap", "kulotlu corap"), "mevsim": _SOGUK},
    "Çorap": {"anahtar": ("çorap", "corap", "çorabı", "corabi"), "mevsim": _HER},
    "Bot": {"anahtar": ("bot", "çizme", "cizme"), "mevsim": _KIS},
    "Spor Ayakkabı": {"anahtar": ("spor ayakkabı", "spor ayakkabi", "sneaker", "koşu ayakkabı", "outdoor ayakkabı",
                                  "outdoor ayakkabi", "trekking ayakkabı"), "mevsim": _HER},
    "Terlik": {"anahtar": ("terlik",), "mevsim": _HER},
    "Ayakkabı": {"anahtar": ("ayakkabı", "ayakkabi"), "mevsim": _HER},
    "Pijama": {"anahtar": ("pijama",), "mevsim": _HER},
    "Gecelik": {"anahtar": ("gecelik",), "mevsim": _HER},
    "Korse": {"anahtar": ("korse",), "mevsim": _HER},
    "Eşofman": {"anahtar": ("eşofman", "esofman"), "mevsim": _SOGUK},
    "Polar": {"anahtar": ("polar",), "mevsim": _KIS},
    "Kazak / Hırka": {"anahtar": ("kazak", "süveter", "suveter", "hırka", "hirka"), "mevsim": _KIS},
    "Yelek": {"anahtar": ("yelek",), "mevsim": _KIS},
    "Sütyen": {"anahtar": ("sütyen", "sutyen"), "mevsim": _HER},
    "Atlet": {"anahtar": ("atlet",), "mevsim": _HER},
    "Külot": {"anahtar": ("külot", "kulot", "slip", "boxer"), "mevsim": _HER},
}

ERISIM_ENGELI_BASLIKLARI = ("attention required", "bir dakika lütfen", "just a moment", "access denied")

def _kucuk(metin: str) -> str:
    return metin.replace("İ", "i").replace("I", "ı").lower()


def _kelime_var(metin: str, kelimeler: tuple[str, ...]) -> str | None:
    """Metinde kelime başında geçen ilk anahtar kelimeyi döndürür (ör. 'bot' 'robot'u eşlemez)."""
    kucuk = _kucuk(metin)
    for k in kelimeler:
        kk = _kucuk(k)
        # kısa kelimeler (bot) tam kelime olmalı: 'botoks', 'robot' eşleşmez; uzunlar ek alabilir (pijamalar)
        son = r"(?![0-9a-zçğıöşü])" if len(kk) <= 3 else ""
        if re.search(rf"(?<![0-9a-zçğıöşü]){re.escape(kk)}{son}", kucuk):
            return k
    return None


def mevsim(tarih: datetime | None = None) -> str:
    ay = (tarih or datetime.now(timezone.utc)).month
    return {12: "kis", 1: "kis", 2: "kis", 3: "ilkbahar", 4: "ilkbahar", 5: "ilkbahar",
            6: "yaz", 7: "yaz", 8: "yaz"}.get(ay, "sonbahar")


# "atlet" kelimesi "atletico"yu, "bot" "botoks"u eşlemesin diye yalnız bu ekler kabul edilir
_EK = r"(?:l[ae]r)?(?:s?[ıiuü])?"


def urun_tipi_bul(metin: str) -> str | None:
    """Ürün adını ya da trend başlığını giyim–ayakkabı ürün tipine eşler."""
    kucuk = _kucuk(metin)
    for tip, bilgi in URUN_TIPLERI.items():
        for k in bilgi["anahtar"]:
            if re.search(rf"(?<![0-9a-zçğıöşü]){re.escape(_kucuk(k))}{_EK}(?![0-9a-zçğıöşü])", kucuk):
                return tip
    return None


def luks_marka_bul(metin: str) -> str | None:
    return _kelime_var(metin, LUKS_MARKALAR)


def trendleri_suz(trendler: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Trendleri giyim–ayakkabı kapsamına göre ayırır.

    Dönen: (uygun_trendler, elenen_trendler). Uygun trendlere `urun_tipi` eklenir. Elenenler
    `neden` alanıyla döner: `luks_marka`, `spor_gundem` veya `kapsam_disi`.
    """
    uygun: list[dict[str, Any]] = []
    elenen: list[dict[str, Any]] = []
    for t in trendler:
        metin = " ".join([t.get("trend_baslik", "")] + [str(x) for x in t.get("iliskili_aramalar", [])])
        luks = luks_marka_bul(metin)
        tip = urun_tipi_bul(metin)
        if luks:
            elenen.append({"trend": t.get("trend_baslik", ""), "neden": "luks_marka",
                           "detay": f"Hedef fiyat bandı dışı lüks marka: {luks}"})
        elif tip:
            uygun.append({**t, "urun_tipi": tip})
        elif t.get("alt_kaynak") == "Spor" or _kelime_var(metin, SPOR_GUNDEM_KELIMELERI):
            elenen.append({"trend": t.get("trend_baslik", ""), "neden": "spor_gundem",
                           "detay": "Spor/maç gündemi; giyim–ayakkabı ürün talebi değil"})
        else:
            elenen.append({"trend": t.get("trend_baslik", ""), "neden": "kapsam_disi",
                           "detay": "Giyim–ayakkabı ürün tipine eşleşmedi"})
    return uygun, elenen


def erisim_engeli_mi(baslik: str, govde: str) -> bool:
    kucuk = _kucuk(baslik)
    return any(b in kucuk for b in ERISIM_ENGELI_BASLIKLARI) or len(govde.strip()) < 400


def trend_gerekcesi_yaz(secim: dict[str, Any], kategori_tarihi: str) -> str:
    """Trend bağlantısını gerçekçi ve dürüst biçimde yazar (canlı mı, mevsimsel varsayım mı)."""
    t = secim.get("trend")
    if secim["trend_kanit"] == "canli_trend" and t:
        return (
            f"Google Trends TR ({t.get('alt_kaynak')}, {kategori_tarihi}): '{t.get('trend_baslik')}' "
            f"{t.get('arama_hacmi')} arama, {t.get('artis_orani')} artış."
        )
    return (
        f"Bugün Google Trends'te bu ürün tipine ait canlı yükseliş yok; {kategori_tarihi} itibarıyla "
        "mevsime uygun ürün tipi olarak seçildi (mevsimsel varsayım, trend kanıtı değil)."
    )


def ascii_slug(metin: str) -> str:
    donusum = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    s = unicodedata.normalize("NFKD", metin.translate(donusum)).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "urun"
