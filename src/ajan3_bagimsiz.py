"""Ajan 3 - BAĞIMSIZ DENETİM: ürün, üretici, fiyat ve trend sayısını ham veriyle karşılaştırır.

Red kararı dört şeye dayanır (#131, #135, #136, #137, #138):

1. ``segment_denetle``: lüks marka / maç gündemi yok, üretici yerli listede, fiyat istenen bantta.
2. ``katalog_denetle``: ürün Ajan 1'in topladığı katalogda gerçekten var; ad, fiyat ve bağlantı aynı.
3. ``trend_denetle``: artış yüzdesi saklanan günlük sayılardan yeniden hesaplanır; kanıtsız trend reddedilir.

CPA, bütçe, reklam kanalı, reklam metni benzerliği ve perakendeci adı denetlenmez.

Bilinçli bağımsızlık: hesaplar Ajan 1/Ajan 2 modüllerinden import edilmez; önceki ajandaki bir hata
Ajan 3'e taşınmaz. Yalnızca veri dosyaları ortaktır: data/yerli-ureticiler.csv ve data/trend-gunluk.csv.
"""
from __future__ import annotations

import csv
import math
import re
import unicodedata
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlparse

BEKLENEN_KATEGORI = "Moda"

KOK = Path(__file__).resolve().parent.parent
URETICI_CSV = KOK / "data" / "yerli-ureticiler.csv"
TREND_CSV = KOK / "data" / "trend-gunluk.csv"

# #118 döneminin markaları; yalnızca önceki biçimdeki (ürün bağlantısı olmayan) önerilerde geçerlidir.
ONCEKI_MARKALAR = (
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

TARANAN_METIN_ALANLARI = (
    "urun_adi", "uretici", "uretilmis_baslik", "uretilmis_metin", "yerli_marka", "urun_tipi", "trend_gerekcesi",
)
# Katalog ürünü biçimi (#135, #136, #138). fiyat_tl ayrıca denetlenir: katalogda fiyat yoksa null.
KATALOG_ALANLARI = ("uretici", "urun_adi", "urun_tipi", "urun_url", "trend_kanit", "trend_gerekcesi")
# Ajan 2 katalog biçimine geçene kadar kabul edilen önceki biçim (#118).
ONCEKI_ALANLAR = ("yerli_marka", "urun_tipi", "aktuel_fiyat_bandi_tl", "trend_gerekcesi")

FIYAT_TOLERANSI_TL = 0.5
TREND_TOLERANSI = 1.0  # yüzde puan; "%52" gibi yuvarlanmış yazım için
SON_GUN, ONCEKI_GUN = 7, 28
MEVSIMSEL = "mevsimsel"

SEGMENT = "segment_uyumsuzlugu"
HAM_VERI = "ham_veri_uyumsuzlugu"
TREND = "trend_kaniti_yok"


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


def katalog_kaydi_mi(kayit: Any) -> bool:
    return isinstance(kayit, dict) and any(kayit.get(a) not in (None, "") for a in ("urun_adi", "uretici", "urun_url"))


def katalog_modu(mesaj: Dict[str, Any]) -> bool:
    """Bir öneri bile katalog biçimindeyse bütün öneriler katalog kurallarıyla denetlenir."""
    return any(katalog_kaydi_mi(k) for k in mesaj.get("onerilen_kampanyalar", []))


def fiyat_yok_mu(deger: Any) -> bool:
    return deger is None or (isinstance(deger, str) and sade(deger).strip() in ("", "fiyat yok"))


def ureticileri_oku(yol: Path = URETICI_CSV) -> Dict[str, str]:
    """data/yerli-ureticiler.csv -> {sade üretici adı: site alan adı}."""
    with open(yol, encoding="utf-8-sig", newline="") as f:
        okuyucu = csv.DictReader(f)
        eksik = {"uretici", "site"} - set(okuyucu.fieldnames or [])
        if eksik:
            raise ValueError(f"Üretici listesinde eksik sütun(lar): {', '.join(sorted(eksik))}")
        return {sade(s["uretici"]).strip(): _alan_adi(s["site"]) for s in okuyucu if (s["uretici"] or "").strip()}


def trend_oku(yol: Path = TREND_CSV) -> List[Dict[str, Any]]:
    """data/trend-gunluk.csv satırları (cekim_tarihi, urun_tipi, tarih, ilgi). Dosya yoksa trend verisi yok demektir."""
    if not yol.exists():
        return []
    with open(yol, encoding="utf-8-sig", newline="") as f:
        okuyucu = csv.DictReader(f)
        eksik = {"cekim_tarihi", "urun_tipi", "tarih", "ilgi"} - set(okuyucu.fieldnames or [])
        if eksik:
            raise ValueError(f"Trend kaydında eksik sütun(lar): {', '.join(sorted(eksik))}")
        return [
            {"cekim_tarihi": date.fromisoformat(s["cekim_tarihi"]), "urun_tipi": s["urun_tipi"],
             "tarih": date.fromisoformat(s["tarih"]), "ilgi": float(s["ilgi"])}
            for s in okuyucu
        ]


def _alan_adi(adres: Any) -> str:
    adres = str(adres or "").strip()
    try:
        ad = urlparse(adres if "://" in adres else f"https://{adres}").hostname or ""
    except ValueError:
        return ""
    return ad[4:] if ad.startswith("www.") else ad


def istenen_bant(mesaj: Dict[str, Any], ajan1: Optional[Dict[str, Any]] = None) -> Optional[Tuple[float, float]]:
    """Kullanıcının istediği aktüel fiyat bandı: Ajan 2 zarfı, yoksa Ajan 1 zarfı."""
    for kaynak in (mesaj, ajan1 or {}):
        alt, ust = _sayi(kaynak.get("aktuel_fiyat_min_tl")), _sayi(kaynak.get("aktuel_fiyat_max_tl"))
        if alt is not None and ust is not None:
            return (min(alt, ust), max(alt, ust))
    return None


# ---------------------------------------------------------------- 1. segment denetimi

def segment_denetle(
    mesaj: Dict[str, Any],
    ajan1: Optional[Dict[str, Any]] = None,
    ureticiler: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Zorunlu alanlar, lüks marka / spor gündemi, yerli üretici listesi ve istenen fiyat bandı."""
    ureticiler = ureticileri_oku() if ureticiler is None else ureticiler
    sorunlar: List[Dict[str, Any]] = []
    katalog = katalog_modu(mesaj)
    bant = istenen_bant(mesaj, ajan1)
    uretici_alani = "uretici" if katalog else "yerli_marka"
    zorunlu = KATALOG_ALANLARI if katalog else ONCEKI_ALANLAR
    yerli = set(ureticiler) | (set() if katalog else {sade(m) for m in ONCEKI_MARKALAR})
    gorulen: set = set()

    for kampanya in mesaj.get("onerilen_kampanyalar", []):
        kod = str(kampanya.get("kampanya_kodu") or "?")

        for alan in TARANAN_METIN_ALANLARI:
            metin = kampanya.get(alan)
            if not isinstance(metin, str) or not metin.strip():
                continue
            luks = _terim_bul(metin, LUKS_MARKALAR)
            if luks:
                sorunlar.append(_sorun(kod, alan, SEGMENT, f"'{luks}' lüks marka; yerli üretici ürünü değil.", mevcut_metin=metin))
                break
            spor = spor_gundem_bul(metin)
            if spor:
                sorunlar.append(_sorun(kod, alan, SEGMENT, f"'{spor}' spor/maç gündemi; giyim–ayakkabı ürünüyle ilgisiz.", mevcut_metin=metin))
                break

        eksik = [a for a in zorunlu if not str(kampanya.get(a) or "").strip()]
        for alan in eksik:
            sorunlar.append(_sorun(kod, alan, "eksik_alan", f"{alan} alanı boş bırakılamaz."))

        uretici = kampanya.get(uretici_alani)
        if uretici_alani not in eksik and sade(uretici).strip() not in yerli:
            sorunlar.append(_sorun(kod, uretici_alani, SEGMENT, f"{uretici!r} yerli üretici listesinde değil."))

        if katalog:
            baglanti = str(kampanya.get("urun_url") or "").strip()
            if "urun_url" not in eksik:
                if baglanti in gorulen:
                    sorunlar.append(_sorun(kod, "urun_url", "yinelenen_kayit", "Aynı ürün birden fazla kez önerilmiş."))
                gorulen.add(baglanti)
            fiyat = _sayi(kampanya.get("fiyat_tl"))
            if "fiyat_tl" not in kampanya:
                sorunlar.append(_sorun(kod, "fiyat_tl", "eksik_alan", "fiyat_tl alanı yok; katalogda fiyat yoksa null olmalı."))
            elif not fiyat_yok_mu(kampanya["fiyat_tl"]) and (fiyat is None or fiyat <= 0):
                sorunlar.append(_sorun(kod, "fiyat_tl", "gecersiz_deger", "fiyat_tl sıfırdan büyük bir sayı ya da null olmalı."))
            k_bant, fiyat_alani = ((fiyat, fiyat) if fiyat is not None and fiyat > 0 else None), "fiyat_tl"
        else:
            k_bant, fiyat_alani = fiyat_bandi(kampanya), "aktuel_fiyat_bandi_tl"
            if fiyat_alani not in eksik and k_bant is None:
                sorunlar.append(_sorun(kod, fiyat_alani, "gecersiz_deger", "aktuel_fiyat_bandi_tl okunamadı (ör. '399–549 TL')."))

        if k_bant and bant and (k_bant[0] < bant[0] - FIYAT_TOLERANSI_TL or k_bant[1] > bant[1] + FIYAT_TOLERANSI_TL):
            onerilen = f"{k_bant[0]:.2f} TL" if k_bant[0] == k_bant[1] else f"{k_bant[0]:.2f}–{k_bant[1]:.2f} TL"
            sorunlar.append(_sorun(kod, fiyat_alani, SEGMENT, f"Önerilen fiyat {onerilen}, istenen bant {bant[0]:.2f}–{bant[1]:.2f} TL dışında."))
    return sorunlar


# ---------------------------------------------------------------- 2. katalog denetimi (#135, #138)

def katalog_denetle(
    mesaj: Dict[str, Any], ajan1: Dict[str, Any], ureticiler: Optional[Dict[str, str]] = None
) -> List[Dict[str, Any]]:
    """Önerilen ürünün üretici, ad, tip, fiyat ve bağlantısını Ajan 1'in ham kaydıyla karşılaştırır."""
    veriler = [v for v in ajan1.get("veriler", []) if isinstance(v, dict)]
    if not katalog_modu(mesaj):
        return _onceki_bicim_denetle(mesaj, veriler)
    ureticiler = ureticileri_oku() if ureticiler is None else ureticiler
    # Ajan 2, seçilen kayıtların dışındaki bir katalog ürününü de önerebilir (reddedilen ürünün yerine).
    veriler += [v for v in ajan1.get("katalog_urunleri") or [] if isinstance(v, dict)]

    sorunlar: List[Dict[str, Any]] = []
    for kampanya in mesaj.get("onerilen_kampanyalar", []):
        kod = str(kampanya.get("kampanya_kodu") or "?")
        baglanti = str(kampanya.get("urun_url") or "").strip()
        if not baglanti:
            continue  # segment_denetle eksik_alan verdi
        if not baglanti.startswith(("https://", "http://")) or not _alan_adi(baglanti):
            sorunlar.append(_sorun(kod, "urun_url", "gecersiz_deger", f"{baglanti!r} açılabilir bir ürün bağlantısı değil."))
            continue
        site = ureticiler.get(sade(kampanya.get("uretici")).strip())
        ad = _alan_adi(baglanti)
        if site and ad != site and not ad.endswith("." + site):
            sorunlar.append(_sorun(kod, "urun_url", HAM_VERI, f"Bağlantı {ad} adresine gidiyor; üreticinin sitesi {site}."))

        kayit = next((v for v in veriler if str(v.get("urun_url") or "").strip() == baglanti), None)
        if kayit is None:
            sorunlar.append(_sorun(kod, "urun_url", HAM_VERI, "Ürün Ajan 1'in topladığı katalog kayıtlarında yok (kaynaksız öneri)."))
            continue
        for alan in ("uretici", "urun_adi", "urun_tipi"):
            if kampanya.get(alan) and sade(kampanya[alan]).split() != sade(kayit.get(alan)).split():
                sorunlar.append(_sorun(kod, alan, HAM_VERI, f"Öneride {kampanya[alan]!r}, katalog kaydında {kayit.get(alan)!r}."))

        onerilen, gozlenen = kampanya.get("fiyat_tl"), _sayi(kayit.get("fiyat_tl"))
        if fiyat_yok_mu(onerilen):
            if gozlenen is not None:
                sorunlar.append(_sorun(kod, "fiyat_tl", HAM_VERI, f"Öneride fiyat yok, katalogda {gozlenen:.2f} TL."))
        elif _sayi(onerilen) is not None:
            if gozlenen is None:
                sorunlar.append(_sorun(kod, "fiyat_tl", HAM_VERI, f"Katalogda fiyat yok; önerideki {onerilen:.2f} TL uydurma."))
            elif abs(onerilen - gozlenen) > FIYAT_TOLERANSI_TL:
                sorunlar.append(_sorun(kod, "fiyat_tl", HAM_VERI, f"Öneride {onerilen:.2f} TL, katalogda {gozlenen:.2f} TL."))
    return sorunlar


def _onceki_bicim_denetle(mesaj: Dict[str, Any], veriler: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Önceki biçim: marka + ürün tipi Ajan 1 kaydında olmalı, bant gözlenen fiyatlarla örtüşmeli."""
    sorunlar: List[Dict[str, Any]] = []
    for kampanya in mesaj.get("onerilen_kampanyalar", []):
        kod = str(kampanya.get("kampanya_kodu") or "?")
        marka, urun = kampanya.get("yerli_marka"), kampanya.get("urun_tipi")
        if not marka or not urun:
            continue
        kayit = next((v for v in veriler if sade(v.get("yerli_marka")) == sade(marka) and sade(v.get("urun_tipi")) == sade(urun)), None)
        if kayit is None:
            sorunlar.append(_sorun(kod, "yerli_marka", HAM_VERI, f"'{marka} · {urun}' eşleşmesi Ajan 1 verisinde yok (kaynaksız öneri)."))
            continue
        k_bant, g_bant = fiyat_bandi(kampanya), fiyat_bandi(kayit)
        if k_bant and g_bant and (k_bant[1] < g_bant[0] - FIYAT_TOLERANSI_TL or k_bant[0] > g_bant[1] + FIYAT_TOLERANSI_TL):
            sorunlar.append(_sorun(
                kod, "aktuel_fiyat_bandi_tl", HAM_VERI,
                f"Önerilen bant {k_bant[0]:.2f}–{k_bant[1]:.2f} TL, Ajan 1'in gözlediği {g_bant[0]:.2f}–{g_bant[1]:.2f} TL fiyatlarla örtüşmüyor.",
            ))
    return sorunlar


# ---------------------------------------------------------------- 3. trend denetimi (#136)

def trend_artisi(urun_tipi: Any, kayitlar: List[Dict[str, Any]]) -> Optional[Tuple[float, str]]:
    """(artış yüzdesi, son gün): son 7 günün ortalaması ÷ önceki 28 günün ortalaması − 1.

    Hesaplanabilen en yeni çekim kullanılır. 35 günün biri eksikse o çekim atlanır; hiçbiri yetmezse
    None döner, sayı uydurulmaz. Farklı çekimler karıştırılmaz: her biri kendi içinde 0–100 ölçeklidir.
    """
    cekimler: Dict[date, Dict[date, float]] = {}
    for k in kayitlar:
        if sade(k["urun_tipi"]).strip() == sade(urun_tipi).strip():
            cekimler.setdefault(k["cekim_tarihi"], {})[k["tarih"]] = k["ilgi"]
    for cekim in sorted(cekimler, reverse=True):
        seri = cekimler[cekim]
        son = max(seri)
        degerler = [seri.get(son - timedelta(days=i)) for i in range(SON_GUN + ONCEKI_GUN)]
        if any(d is None for d in degerler):
            continue
        onceki = sum(degerler[SON_GUN:]) / ONCEKI_GUN
        if onceki > 0:
            return (sum(degerler[:SON_GUN]) / SON_GUN / onceki - 1) * 100, son.isoformat()
    return None


def trend_denetle(mesaj: Dict[str, Any], kayitlar: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Artış yüzdesini saklanan günlük sayılardan doğrular; sayısı olmayan ürün trend diye önerilemez.

    trend_kanit 'mevsimsel' ise ürün trend sayılmaz; yine de artış yazılmışsa sayının doğru olması gerekir.
    """
    sorunlar: List[Dict[str, Any]] = []
    if not katalog_modu(mesaj):
        return sorunlar
    kayitlar = trend_oku() if kayitlar is None else kayitlar
    for kampanya in mesaj.get("onerilen_kampanyalar", []):
        kod = str(kampanya.get("kampanya_kodu") or "?")
        kanit, yazilan = kampanya.get("trend_kanit"), kampanya.get("trend_artis_yuzdesi")
        trend_iddiasi = kanit != MEVSIMSEL
        if not kanit or (not trend_iddiasi and yazilan is None):
            continue  # boş trend_kanit için segment_denetle eksik_alan verdi

        hesap = trend_artisi(kampanya.get("urun_tipi"), kayitlar)
        if hesap is None:
            sorunlar.append(_sorun(kod, "trend_artis_yuzdesi", TREND, f"{kampanya.get('urun_tipi')!r} için yeterli günlük trend verisi yok; artış doğrulanamıyor."))
            continue
        artis, tarih = hesap
        if trend_iddiasi and artis <= 0:
            sorunlar.append(_sorun(kod, "trend_artis_yuzdesi", TREND, f"Aramalar artmamış (%{artis:.1f}); ürün trend diye önerilemez.", yeniden_hesaplanan=round(artis, 2)))
        sayi = _sayi(yazilan)
        if sayi is None:
            sorunlar.append(_sorun(kod, "trend_artis_yuzdesi", TREND, "Trend ürününde artış yüzdesi yazılmalı."))
            continue
        if abs(sayi - artis) > TREND_TOLERANSI:
            sorunlar.append(_sorun(kod, "trend_artis_yuzdesi", HAM_VERI, f"Öneride %{sayi:.1f}, günlük sayılardan hesaplanan %{artis:.1f}.", mevcut_deger=sayi, yeniden_hesaplanan=round(artis, 2)))
        if kampanya.get("trend_tarihi") != tarih:
            sorunlar.append(_sorun(kod, "trend_tarihi", HAM_VERI, f"Öneride {kampanya.get('trend_tarihi')!r}, trend verisinin son günü {tarih}."))
    return sorunlar
