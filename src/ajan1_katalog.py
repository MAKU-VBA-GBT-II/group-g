"""PrimeBee Ajan 1 — Yerli üretici katalogları (#135).

Ürünler mağazalardan değil, `data/yerli-ureticiler.csv` listesindeki üreticilerin kendi
kataloglarından gelir. Bu modül tarayıcısız test edilebilen iş mantığını tutar:

- üretici listesini okuma,
- sayfadan alınan ürün kartını (ad, bağlantı, metin) ürüne çevirme; ürün tipi katalogdaki addan bulunur,
- katalogdan fiyat bandına uygun, farklı üreticilere dağılan ürün seçme.

Fiyat yoksa uydurulmaz: `fiyat_tl` null kalır, `fiyat_notu` "fiyat yok" olur.
"""

from __future__ import annotations

import csv
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import ajan1_perakende as perakende

URETICI_CSV = Path(__file__).resolve().parent.parent / "data" / "yerli-ureticiler.csv"
SAYFA_BASINA_URUN = 30

# Sayfadaki ürün kartlarını toplar: aynı sitedeki bağlantıyı saran, fiyat içeren en küçük kutu.
# Hiçbir kartta fiyat yoksa görsel açıklaması / başlığı olan bağlantılar fiyatsız kart olarak döner.
KART_JS = r"""() => {
  const FIYAT = /\d\s*(?:TL|₺)|₺\s*\d/;
  const yol = a => { try { const u = new URL(a.href); return u.host === location.host ? u : null; } catch (e) { return null; } };
  const kartlar = new Map(), fiyatsiz = new Map();
  for (const a of document.querySelectorAll('a[href]')) {
    const u = yol(a);
    if (!u || u.pathname === '/' || u.pathname === location.pathname) continue;
    const url = u.origin + u.pathname;
    const img = a.querySelector('img[alt]');
    if (!fiyatsiz.has(url) && (a.title || (img && img.alt)))
      fiyatsiz.set(url, {url, baslik: a.title || '', alt: img ? img.alt : '', metin: ''});
    if (kartlar.has(url)) continue;
    let e = a;
    for (let i = 0; i < 7 && e; i++, e = e.parentElement) {
      const farkli = new Set([...e.querySelectorAll('a[href]')].map(yol).filter(Boolean).map(x => x.pathname));
      if (farkli.size > 4) break;
      if (FIYAT.test(e.innerText || '')) {
        const g = e.querySelector('img[alt]');
        kartlar.set(url, {url, baslik: a.title || '', alt: g ? g.alt : '', metin: e.innerText.slice(0, 600)});
        break;
      }
    }
  }
  return [...(kartlar.size ? kartlar : fiyatsiz).values()].slice(0, 200);
}"""

_SAYI = r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?"
FIYAT_RE = re.compile(rf"₺\s*({_SAYI})|(?<![\d.,])({_SAYI})\s*(?:TL|₺)")
# Bu satırlardaki tutarlar ürün fiyatı değil, kampanya / kargo / sepet koşuludur
KAMPANYA_RE = re.compile(r"üzeri|kargo|taksit|sepet|toplam|kupon|kazan|alışveriş", re.IGNORECASE)


def ureticileri_oku(yol: Path = URETICI_CSV) -> list[dict[str, Any]]:
    with yol.open("r", encoding="utf-8", newline="") as f:
        satirlar = list(csv.DictReader(f))
    for s in satirlar:
        s["katalog_sayfalari"] = [u for u in s["katalog_sayfalari"].split("|") if u]
        s["aktif"] = s["toplama"] == "aktif"
    return satirlar


def _sayiya_cevir(metin: str) -> float:
    """'1.299,90' -> 1299.9 · '1.500' -> 1500.0 · '349.89' -> 349.89"""
    if "," in metin or re.fullmatch(r"\d{1,3}(?:\.\d{3})+", metin):
        metin = metin.replace(".", "").replace(",", ".")
    return float(metin)


def fiyat_bul(metin: str) -> float | None:
    """Kart metnindeki güncel (en düşük) fiyat; kampanya satırları sayılmaz, fiyat yoksa None."""
    fiyatlar = [
        _sayiya_cevir(a or b)
        for satir in metin.replace("\xa0", " ").splitlines()
        if not KAMPANYA_RE.search(satir)
        for a, b in FIYAT_RE.findall(satir)
    ]
    fiyatlar = [f for f in fiyatlar if f >= 10]
    return round(min(fiyatlar), 2) if fiyatlar else None


def _ad_temizle(ad: str, uretici: str) -> str:
    ad = re.sub(r"\s+", " ", ad).strip()
    son = ad.rsplit(" - ", 1)  # "Kadın Atlet - Anil" gibi site eki
    return son[0] if len(son) == 2 and perakende.ascii_slug(son[1]) == perakende.ascii_slug(uretici) else ad


def _slug(url: str) -> str:
    return unquote(urlparse(url).path).rstrip("/").rsplit("/", 1)[-1]


def karti_coz(kart: dict[str, str], uretici: str) -> dict[str, Any] | None:
    """Bir ürün kartını {urun_adi, urun_tipi, fiyat_tl, fiyat_notu, urun_url} kaydına çevirir; ürün değilse None."""
    metin = kart.get("metin", "")
    satirlar = [s for s in metin.splitlines() if not FIYAT_RE.search(s) and not KAMPANYA_RE.search(s)]
    adaylar = [_ad_temizle(a, uretici) for a in (kart.get("alt", ""), kart.get("baslik", ""), *satirlar)]
    adaylar = [a for a in adaylar if 5 <= len(a) <= 160 and len(a.split()) >= 2]
    ad = next((a for a in adaylar if perakende.urun_tipi_bul(a)), None)
    tip = perakende.urun_tipi_bul(ad) if ad else None
    if tip is None and adaylar:  # "CEYO ASPEN (35-41)" gibi adlarda tip bağlantıdan okunur
        ad, tip = adaylar[0], perakende.urun_tipi_bul(_slug(kart["url"]).replace("-", " "))
    if not ad or not tip or perakende.luks_marka_bul(ad):
        return None
    if not metin and len(ad.split()) < 3:  # fiyatsız sayfada "Kadın Pijama" gibi menü görselleri ürün değildir
        return None
    fiyat = fiyat_bul(metin)
    return {
        "urun_adi": ad, "urun_tipi": tip, "fiyat_tl": fiyat,
        "fiyat_notu": "katalog fiyatı" if fiyat is not None else "fiyat yok", "urun_url": kart["url"],
    }


def kartlari_coz(kartlar: list[dict[str, str]], uretici: str) -> list[dict[str, Any]]:
    """Kartları çözer; aynı adlı renk kopyalarında bağlantısı ürün adına en çok benzeyen kalır."""
    secilen: dict[str, tuple[int, dict[str, Any]]] = {}
    for kart in kartlar:
        urun = karti_coz(kart, uretici)
        if urun is None:
            continue
        ortak = set(perakende.ascii_slug(urun["urun_adi"]).split("-")) & set(perakende.ascii_slug(_slug(kart["url"])).split("-"))
        eski = secilen.get(urun["urun_adi"])
        if eski is None or len(ortak) > eski[0]:
            secilen[urun["urun_adi"]] = (len(ortak), urun)
    return [u for _, u in secilen.values()][:SAYFA_BASINA_URUN]


def urunleri_sec(
    katalog: list[dict[str, Any]],
    uygun_trendler: list[dict[str, Any]],
    adet: int,
    fiyat_min: float,
    fiyat_max: float,
    tarih: datetime | None = None,
) -> list[dict[str, Any]]:
    """Katalogdan bant içi ürün seçer: önce canlı trende uyan, sonra mevsime uygun tipler.

    Üreticiler sırayla dolaşılır, böylece liste tek üreticide toplanmaz. Aynı üretici + ürün tipi bir kez alınır.
    Fiyatı olmayan ürünün banda uyduğu bilinemeyeceği için seçilmez; katalog listesinde kalır.
    """
    trend_tipleri = {t["urun_tipi"]: t for t in reversed(uygun_trendler)}
    aktif_mevsim = perakende.mevsim(tarih)
    gruplar: dict[str, list[dict[str, Any]]] = {}
    gorulen: set[tuple[str, str]] = set()
    for u in katalog:
        tip, anahtar = u["urun_tipi"], (u["uretici"], u["urun_tipi"])
        if u["fiyat_tl"] is None or not fiyat_min <= u["fiyat_tl"] <= fiyat_max or anahtar in gorulen:
            continue
        trend = trend_tipleri.get(tip)
        if trend is None and aktif_mevsim not in perakende.URUN_TIPLERI[tip]["mevsim"]:
            continue
        gorulen.add(anahtar)
        gruplar.setdefault(u["uretici"], []).append(
            {"urun": u, "trend": trend, "trend_kanit": "canli_trend" if trend else "mevsimsel"}
        )
    for g in gruplar.values():
        g.sort(key=lambda s: s["trend"] is None)
    sira = sorted(gruplar.values(), key=lambda g: g[0]["trend"] is None)
    turlar = max((len(g) for g in sira), default=0)
    return [g[i] for i in range(turlar) for g in sira if i < len(g)][:adet]
