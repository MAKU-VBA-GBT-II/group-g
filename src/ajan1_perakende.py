"""PrimeBee Ajan 1 — Yerli perakendeci aktüel ürün modu (#118).

Ajan 1'in "yerli perakendeci (A101 / BİM / Şok / Migros) için yerli giyim–ayakkabı markalarından
aktüel ürün" verisi üretmesi için saf (tarayıcısız, test edilebilir) iş mantığı:

- Giyim–ayakkabı ürün tipi kataloğu (anahtar kelimeler + robots.txt izinli, elle doğrulanmış
  marka kategori sayfaları).
- Google Trends satırlarını kapsam/segment filtresinden geçirme: giyim–ayakkabı ürün tipine
  eşleşmeyen (spor/maç, haber) ve lüks marka içeren trendler elenir; sessizce Spor'a düşülmez.
- Marka kategori sayfasının görünür metninden ürün adı + güncel fiyat ayrıştırma, yerli marka
  tespiti, hedef aktüel fiyat bandı süzgeci.

Kaynakların erişim durumu (18.12.2026, robots.txt + canlı deneme):
- flo.com.tr (`/bot`, `/polar`, `/sneaker`, `/yelek`, `/esofman`) ve koton.com kategori sayfaları
  robots.txt ile izinli ve okunabilir.
- lcw.com ve a101.com.tr bot koruması (Cloudflare / "Bir dakika lütfen") gösteriyor; bu koruma
  aşılmaz, sayfa `erisim_engeli` olarak atlanır. defacto.com.tr ve penti.com robots.txt'i
  okunamadığı için hiç taranmaz.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

PERAKENDECILER = ("A101", "BİM", "Şok", "Migros")
VARSAYILAN_FIYAT_MIN_TL = 150.0
VARSAYILAN_FIYAT_MAX_TL = 750.0

# Google Trends "Şu anda trend olanlar" kategori numaraları (canlı sayfadaki etiketle doğrulandı, 18.12.2026)
TRENDS_KATEGORILERI: dict[str, tuple[int | None, str]] = {
    "GuzellikModa": (2, "Güzellik ve Moda"),
    "Alisveris": (16, "Alışveriş"),
    "Genel": (None, "Tüm trendler"),
}

YERLI_MARKALAR: tuple[str, ...] = (
    "LC Waikiki", "DeFacto", "Koton", "FLO", "Kinetix", "Polaris", "Penti",
    "Lumberjack", "Mavi", "Colin's", "Hotiç", "İnci", "Loft",
)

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

# ürün tipi -> anahtar kelimeler (kelime başı eşleşmesi) ve robots.txt izinli kategori sayfaları
URUN_TIPLERI: dict[str, dict[str, Any]] = {
    "Kışlık Bot": {
        "anahtar": ("bot", "botu", "botlar", "botları", "botlari", "çizme", "cizme"),
        "kaynaklar": ("https://www.flo.com.tr/bot",),
        "mevsim": ("kis", "sonbahar"),
    },
    "Polar Üst": {
        "anahtar": ("polar",),
        "kaynaklar": ("https://www.flo.com.tr/polar",),
        "mevsim": ("kis", "sonbahar"),
    },
    "Pijama Takımı": {
        "anahtar": ("pijama",),
        "kaynaklar": ("https://www.koton.com/kadin-pijama-takim/",),
        "mevsim": ("kis", "sonbahar", "ilkbahar", "yaz"),
    },
    "Kazak / Süveter": {
        "anahtar": ("kazak", "süveter", "suveter", "triko", "hırka", "hirka"),
        "kaynaklar": ("https://www.koton.com/kadin-kazak-suveter/", "https://www.koton.com/erkek-kazak-suveter/"),
        "mevsim": ("kis", "sonbahar"),
    },
    "Çorap": {
        "anahtar": ("çorap", "corap"),
        "kaynaklar": ("https://www.koton.com/kadin-corap/", "https://www.koton.com/erkek-corap/"),
        "mevsim": ("kis", "sonbahar", "ilkbahar", "yaz"),
    },
    "Şişme Yelek": {
        "anahtar": ("yelek",),
        "kaynaklar": ("https://www.flo.com.tr/yelek", "https://www.koton.com/kadin-yelek/"),
        "mevsim": ("kis", "sonbahar"),
    },
    "Sneaker": {
        "anahtar": ("sneaker", "spor ayakkabı", "spor ayakkabi"),
        "kaynaklar": ("https://www.flo.com.tr/sneaker",),
        "mevsim": ("ilkbahar", "yaz", "sonbahar"),
    },
    "Eşofman Takımı": {
        "anahtar": ("eşofman", "esofman"),
        "kaynaklar": ("https://www.koton.com/erkek-esofman-takimi/", "https://www.flo.com.tr/esofman"),
        "mevsim": ("kis", "sonbahar", "ilkbahar"),
    },
    "Termal İçlik": {
        "anahtar": ("termal", "içlik", "iclik"),
        "kaynaklar": (),  # doğrulanmış, robots.txt izinli kaynak yok -> fiyat toplanamaz, elenir
        "mevsim": ("kis",),
    },
}

ERISIM_ENGELI_BASLIKLARI = ("attention required", "bir dakika lütfen", "just a moment", "access denied")
# Para birimi zorunlu: "34" gibi beden numaraları fiyat sanılmasın
FIYAT_SATIRI_RE = re.compile(r"^(?:₺\s*(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?)|(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?)\s*(?:TL|₺))$")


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


def urun_tipi_bul(metin: str) -> str | None:
    """Serbest metni katalogdaki giyim–ayakkabı ürün tipine eşler."""
    for tip, bilgi in URUN_TIPLERI.items():
        if _kelime_var(metin, bilgi["anahtar"]):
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


def urun_tiplerini_sec(
    uygun_trendler: list[dict[str, Any]], adet: int, tarih: datetime | None = None
) -> list[dict[str, Any]]:
    """Önce canlı trendle desteklenen ürün tiplerini, sonra mevsime uygun tipleri seçer.

    Mevsimsel tipler açıkça `trend_kanit: "mevsimsel"` olarak işaretlenir; canlı trend gibi gösterilmez.
    """
    secim: list[dict[str, Any]] = []
    gorulen: set[str] = set()
    for t in uygun_trendler:
        tip = t["urun_tipi"]
        if tip in gorulen:
            continue
        gorulen.add(tip)
        secim.append({"urun_tipi": tip, "trend_kanit": "canli_trend", "trend": t})
    aktif_mevsim = mevsim(tarih)
    for tip, bilgi in URUN_TIPLERI.items():
        if len(secim) >= adet:
            break
        if tip in gorulen or aktif_mevsim not in bilgi["mevsim"] or not bilgi["kaynaklar"]:
            continue
        gorulen.add(tip)
        secim.append({"urun_tipi": tip, "trend_kanit": "mevsimsel", "trend": None})
    return secim[:adet]


def fiyat_cozumle(metin: str) -> float | None:
    """'1.299,99 TL' / '899,99 TL' / '₺85' gibi tek başına fiyat satırını sayıya çevirir."""
    m = FIYAT_SATIRI_RE.match(metin.strip().replace("\xa0", " "))
    if not m:
        return None
    sayi = m.group(1) or m.group(2)
    return float(sayi.replace(".", "").replace(",", "."))


def erisim_engeli_mi(baslik: str, govde: str) -> bool:
    kucuk = _kucuk(baslik)
    return any(b in kucuk for b in ERISIM_ENGELI_BASLIKLARI) or len(govde.strip()) < 400


def marka_tespit(urun_adi: str, varsayilan: str | None) -> str | None:
    """Ürün adının başındaki yerli markayı bulur (FLO kartları 'KinetixPolar ...' biçimindedir)."""
    for marka in YERLI_MARKALAR:
        if urun_adi.startswith(marka) or _kucuk(urun_adi).startswith(_kucuk(marka) + " "):
            return marka
    return varsayilan


def site_varsayilan_markasi(url: str) -> str | None:
    """Tek markalı sitelerde (koton.com) ürünlerin markası sitenin kendisidir; çok markalı FLO'da yoktur."""
    alan = urlparse(url).netloc.lower()
    return "Koton" if alan.endswith("koton.com") else None


def urunleri_ayristir(govde: str, urun_tipi: str, url: str, max_urun: int = 40) -> list[dict[str, Any]]:
    """Kategori sayfasının görünür metninden (ürün adı, güncel fiyat) çiftlerini çıkarır.

    Ad satırı ürün tipinin anahtar kelimesini içerir; ardından gelen (bir sonraki ad satırına kadar)
    tek başına fiyat satırlarının en düşüğü güncel/indirimli fiyat kabul edilir.
    """
    anahtar = URUN_TIPLERI[urun_tipi]["anahtar"]
    satirlar = [s.strip() for s in govde.splitlines() if s.strip()]
    varsayilan = site_varsayilan_markasi(url)

    def ad_mi(s: str) -> bool:
        # filtre/menü etiketlerini ("Kazak & Süveter") ürün adı sanmamak için en az 4 kelime, '&' yok
        return (
            8 <= len(s) <= 140
            and len(re.findall(r"[A-Za-zÇĞİÖŞÜçğıöşü]{2,}", s)) >= 4
            and "&" not in s
            and not re.search(r"\d+[.,]?\d*\s*(TL|₺)|%|kişi|yorum|değerlendirme", s, re.IGNORECASE)
            and _kelime_var(s, anahtar) is not None
        )

    urunler: list[dict[str, Any]] = []
    gorulen: set[tuple[str, float]] = set()
    for i, satir in enumerate(satirlar):
        if not ad_mi(satir):
            continue
        fiyatlar: list[float] = []
        for sonraki in satirlar[i + 1 : i + 17]:
            if ad_mi(sonraki):
                break
            f = fiyat_cozumle(sonraki)
            if f is not None and f >= 10:
                fiyatlar.append(f)
        if not fiyatlar:
            continue
        fiyat = min(fiyatlar)
        anahtar_cift = (satir, fiyat)
        if anahtar_cift in gorulen:
            continue
        gorulen.add(anahtar_cift)
        urunler.append({"ad": satir, "fiyat_tl": round(fiyat, 2), "marka": marka_tespit(satir, varsayilan)})
        if len(urunler) >= max_urun:
            break
    return urunler


def bant_icin_degerlendir(
    urunler: list[dict[str, Any]], fiyat_min: float, fiyat_max: float
) -> dict[str, Any]:
    """Ürünleri yerli/lüks/fiyat bandına göre süzer; en çok bant içi ürünü olan yerli markayı seçer."""
    yerli = [u for u in urunler if u.get("marka") and not luks_marka_bul(u["ad"])]
    bant_ici = [u for u in yerli if fiyat_min <= u["fiyat_tl"] <= fiyat_max]
    ozet: dict[str, Any] = {
        "toplam": len(urunler),
        "yerli": len(yerli),
        "bant_ici": len(bant_ici),
        "en_dusuk_fiyat": min((u["fiyat_tl"] for u in yerli), default=None),
    }
    if not bant_ici:
        return {"secim": None, "ozet": ozet}
    markalar: dict[str, list[dict[str, Any]]] = {}
    for u in bant_ici:
        markalar.setdefault(u["marka"], []).append(u)
    marka, liste = max(markalar.items(), key=lambda kv: (len(kv[1]), -min(x["fiyat_tl"] for x in kv[1])))
    liste = sorted(liste, key=lambda x: x["fiyat_tl"])
    alt, ust = liste[0]["fiyat_tl"], liste[-1]["fiyat_tl"]
    return {
        "secim": {
            "yerli_marka": marka,
            "aktuel_fiyat_min_tl": round(alt, 2),
            "aktuel_fiyat_max_tl": round(ust, 2),
            "aktuel_fiyat_bandi_tl": f"{alt:,.0f}–{ust:,.0f} TL".replace(",", "."),
            "ornek_urunler": [{"ad": x["ad"], "fiyat_tl": x["fiyat_tl"]} for x in liste[:3]],
            "bant_ici_urun_sayisi": len(liste),
        },
        "ozet": ozet,
    }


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
