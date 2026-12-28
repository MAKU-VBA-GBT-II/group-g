"""PrimeBee Ajan 1 — Arama artışı hesabı (#136).

Artış = son 7 günün ortalaması ÷ önceki 28 günün ortalaması − 1

Günlük ilgi sayıları (Türkiye, son 90 gün) SerpApi üzerinden alınır ve çekim tarihiyle `data/trend-gunluk.csv`
içinde saklanır; Ajan 3 artışı aynı sayılardan yeniden hesaplar. Aynı gün aynı ürün tipi yeniden istenmez.
Anahtar yalnız `SERPAPI_API_KEY` ortam değişkeninden okunur; koda, kayda ya da komut satırına yazılmaz.
Sayı yoksa uydurulmaz: artış null kalır, not "trend verisi alınamadı" olur.

Elle: python src/ajan1_trend.py
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

TREND_CSV = Path(__file__).resolve().parent.parent / "data" / "trend-gunluk.csv"
ALANLAR = ("cekim_tarihi", "urun_tipi", "arama", "tarih", "ilgi")
SON_GUN, ONCEKI_GUN = 7, 28
VERI_YOK = "trend verisi alınamadı"
KAYNAK = "Google Trends (SerpApi üzerinden)"
SERPAPI_URL = "https://serpapi.com/search.json"
ANAHTAR_ADI = "SERPAPI_API_KEY"
TR_SAATI = timezone(timedelta(hours=3))  # günler Türkiye saatine göredir (sorguda tz=-180)

# Katalogdaki ürün tipi -> Google Trends'te aranacak kelime (tek aramada en fazla 5 kelime karşılaştırılır)
ARAMALAR: dict[str, str] = {
    "Termal Giyim": "termal içlik", "Ev Ayakkabısı": "ev ayakkabısı", "Bot": "kadın bot",
    "Spor Ayakkabı": "spor ayakkabı", "Terlik": "terlik", "Ayakkabı": "ayakkabı",
    "Külotlu Çorap": "külotlu çorap", "Çorap": "çorap", "Pijama": "pijama takımı", "Gecelik": "gecelik",
    "Korse": "korse", "Eşofman": "eşofman", "Polar": "polar", "Kazak / Hırka": "kazak", "Yelek": "yelek",
    "Sütyen": "sütyen", "Atlet": "atlet", "Külot": "külot",
}

# Aynı sorgudaki sayılar en çok aranana göre 0–100'e ölçeklenir. Az aranan kelime çok arananla sorulursa 0 ve 1'e
# yuvarlanır ve artış anlamsız çıkar; bu yüzden gruplar yakın arama hacmine göre kuruldu (28.12.2026 ölçümü).
ARAMA_GRUPLARI: tuple[tuple[str, ...], ...] = (
    ("ev ayakkabısı", "külotlu çorap"),
    ("gecelik", "pijama takımı", "termal içlik", "korse", "çorap"),
    ("kadın bot", "polar", "yelek", "eşofman", "atlet"),
    ("spor ayakkabı", "terlik", "ayakkabı", "kazak"),
    ("sütyen", "külot"),
)
EN_AZ_ORTALAMA = 5  # önceki 28 günün ortalaması bunun altındaysa yuvarlama hatası artıştan büyük olabilir
VERI_YETERSIZ = "trend verisi yetersiz (eksik gün ya da çok düşük arama sayısı)"


def artis_hesapla(gunluk: dict[date, float]) -> tuple[float, date] | None:
    """(artış yüzdesi, son gün). 35 günün biri bile eksikse ya da önceki ortalama çok düşükse None."""
    if not gunluk:
        return None
    son = max(gunluk)
    degerler = [gunluk.get(son - timedelta(days=i)) for i in range(SON_GUN + ONCEKI_GUN)]
    if any(d is None for d in degerler):
        return None
    onceki = sum(degerler[SON_GUN:]) / ONCEKI_GUN
    if onceki < EN_AZ_ORTALAMA:
        return None
    return round((sum(degerler[:SON_GUN]) / SON_GUN / onceki - 1) * 100, 1), son


def turkiye_bugun() -> date:
    return datetime.now(TR_SAATI).date()


def _satir(cekim: date, arama: str, tarih: date, deger: str) -> dict[str, Any]:
    tip = next(t for t, a in ARAMALAR.items() if a == arama)
    ilgi = 0.5 if deger.strip().startswith("<") else float(deger)  # Google 1'in altını "<1" yazar
    return {"cekim_tarihi": cekim, "urun_tipi": tip, "arama": arama, "tarih": tarih, "ilgi": ilgi}


def serpapi_yaniti_coz(yanit: dict[str, Any], grup: list[str], cekim_tarihi: date) -> list[dict[str, Any]]:
    """SerpApi yanıtını günlük satırlara çevirir; bitmemiş gün (çekim günü / partial_data) alınmaz."""
    sonuc = []
    for nokta in (yanit.get("interest_over_time") or {}).get("timeline_data") or []:
        tarih = datetime.fromtimestamp(int(nokta["timestamp"]), TR_SAATI).date()
        if tarih >= cekim_tarihi or nokta.get("partial_data"):
            continue
        for i, d in enumerate(nokta["values"]):
            # tek kelimelik sorguda yanıt "query" alanını taşımaz; sıra sorgudaki sıradır
            sonuc.append(_satir(cekim_tarihi, grup[d.get("query_index", i)], tarih, str(d["value"])))
    return sonuc


def _serpapi_iste(grup: list[str], anahtar: str) -> dict[str, Any]:
    sorgu = urlencode({
        "engine": "google_trends", "data_type": "TIMESERIES", "geo": "TR", "date": "today 3-m", "tz": "-180",
        "q": ",".join(grup), "api_key": anahtar,
    })
    with urllib.request.urlopen(f"{SERPAPI_URL}?{sorgu}", timeout=60) as yanit:
        return json.loads(yanit.read().decode("utf-8"))


def serpapi_topla(urun_tipleri: set[str], bugun: date, yol: Path) -> list[str]:
    """Bugün alınmamış ürün tiplerini SerpApi'den ister ve kaydeder; sorunların listesini döner.

    Hata programı durdurmaz. Hata metnine adres yazılmaz, çünkü adres anahtarı içerir.
    """
    gruplar = eksik_gruplar(urun_tipleri, kayitlari_oku(yol), bugun)
    if not gruplar:
        return []
    anahtar = os.environ.get(ANAHTAR_ADI, "").strip()
    if not anahtar:
        return [f"{ANAHTAR_ADI} ortam değişkeni tanımlı değil"]
    sorunlar = []
    for grup in gruplar:
        ad = ", ".join(grup)
        try:
            yanit = _serpapi_iste(grup, anahtar)
            satirlar = serpapi_yaniti_coz(yanit, grup, bugun)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403, 429):  # anahtar geçersiz ya da sorgu hakkı bitti: kalan gruplar da istenmez
                return [*sorunlar, f"SerpApi isteği kabul etmedi (HTTP {exc.code}): anahtar geçersiz ya da sorgu hakkı bitmiş"]
            sorunlar.append(f"{ad}: SerpApi HTTP {exc.code}")
            continue
        except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
            sorunlar.append(f"{ad}: SerpApi yanıtı alınamadı ({type(exc).__name__})")
            continue
        if satirlar:
            kayitlari_ekle(satirlar, yol)
        else:
            sorunlar.append(f"{ad}: SerpApi boş yanıt döndü")
    return sorunlar


def kayitlari_oku(yol: Path = TREND_CSV) -> list[dict[str, Any]]:
    if not yol.exists():
        return []
    with yol.open("r", encoding="utf-8", newline="") as f:
        return [{**s, "cekim_tarihi": date.fromisoformat(s["cekim_tarihi"]), "tarih": date.fromisoformat(s["tarih"]),
                 "ilgi": float(s["ilgi"])} for s in csv.DictReader(f)]


def kayitlari_ekle(yeni: list[dict[str, Any]], yol: Path = TREND_CSV) -> int:
    """Yeni satırları ekler; aynı gün aynı ürün tipi zaten alındıysa eskisi kalır. Eklenen satır sayısını döner."""
    eski = kayitlari_oku(yol)
    var = {(k["cekim_tarihi"], k["urun_tipi"]) for k in eski}
    eklenecek = [k for k in yeni if (k["cekim_tarihi"], k["urun_tipi"]) not in var]
    if eklenecek:
        yol.parent.mkdir(parents=True, exist_ok=True)
        with yol.open("w", encoding="utf-8", newline="") as f:
            yazici = csv.DictWriter(f, fieldnames=ALANLAR, lineterminator="\n")
            yazici.writeheader()
            yazici.writerows(eski + eklenecek)
    return len(eklenecek)


def eksik_gruplar(urun_tipleri: set[str], kayitlar: list[dict[str, Any]], bugun: date) -> list[list[str]]:
    """Bugün henüz alınmamış aramalar, ARAMA_GRUPLARI'na göre (sorgu başına en fazla 5)."""
    alinan = {k["urun_tipi"] for k in kayitlar if k["cekim_tarihi"] == bugun}
    istenen = {a for tip, a in ARAMALAR.items() if tip in urun_tipleri and tip not in alinan}
    gruplar = ([a for a in grup if a in istenen] for grup in ARAMA_GRUPLARI)
    return [g for g in gruplar if g]


def trend_bilgisi(urun_tipi: str, kayitlar: list[dict[str, Any]], bugun: date) -> dict[str, Any]:
    """Ürün tipinin artışı; bugünün verisi yoksa hesaplanabilen en yeni kayıt, tarihi belirtilerek kullanılır."""
    cekimler: dict[date, dict[date, float]] = {}
    for k in kayitlar:
        if k["urun_tipi"] == urun_tipi and k["cekim_tarihi"] <= bugun:
            cekimler.setdefault(k["cekim_tarihi"], {})[k["tarih"]] = k["ilgi"]
    for cekim in sorted(cekimler, reverse=True):
        sonuc = artis_hesapla(cekimler[cekim])
        if sonuc:
            notu = "güncel" if cekim == bugun else f"{VERI_YOK}; {cekim.isoformat()} tarihli son kayıt kullanıldı"
            return {"trend_artis_yuzdesi": sonuc[0], "trend_tarihi": sonuc[1].isoformat(), "trend_notu": notu,
                    "trend_kaynagi": KAYNAK, "trend_cekim_tarihi": cekim.isoformat()}
    return {"trend_artis_yuzdesi": None, "trend_tarihi": None,
            "trend_notu": VERI_YETERSIZ if cekimler else VERI_YOK,
            "trend_kaynagi": None, "trend_cekim_tarihi": None}


def kanit_yaz(urun: dict[str, Any]) -> dict[str, str]:
    """Artış varsa sayıyı gerekçe yapar; yoksa ürünün mevsime göre seçildiğini açıkça yazar (sabit puan yok)."""
    tip, artis, tarih = urun["urun_tipi"], urun["trend_artis_yuzdesi"], urun["trend_tarihi"]
    if artis is not None and artis > 0:
        sayi = f"{artis:.1f}".replace(".", ",")
        return {"trend_kanit": "canli_trend",
                "trend_gerekcesi": f"{tip} aramaları son 7 günde %{sayi} arttı ({tarih} itibarıyla)."}
    neden = urun["trend_notu"] if artis is None else f"arama artışı yok, {tarih} itibarıyla"
    return {"trend_kanit": "mevsimsel",
            "trend_gerekcesi": f"Mevsime uygun ürün tipi olarak seçildi ({neden}); trend kanıtı değildir."}


def main() -> None:
    parser = argparse.ArgumentParser(description=f"Günlük arama ilgisini SerpApi'den alıp kaydeder (#136); anahtar: {ANAHTAR_ADI}")
    parser.parse_args()
    bugun = turkiye_bugun()
    for sorun in serpapi_topla(set(ARAMALAR), bugun, TREND_CSV):
        print(f"[Uyarı] {VERI_YOK}: {sorun}")
    kayitlar = kayitlari_oku()
    for tip in ARAMALAR:
        bilgi = trend_bilgisi(tip, kayitlar, bugun)
        print(f"  {tip}: {bilgi['trend_artis_yuzdesi']} | {bilgi['trend_tarihi']} | {bilgi['trend_notu']}")


if __name__ == "__main__":
    main()
