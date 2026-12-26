"""PrimeBee Ajan 1 — Arama artışı hesabı (#136).

Artış = son 7 günün ortalaması ÷ önceki 28 günün ortalaması − 1

Günlük ilgi sayıları Google Trends Keşfet'ten (Türkiye, son 90 gün) alınan CSV dosyasından okunur ve çekim
tarihiyle `data/trend-gunluk.csv` içinde saklanır; Ajan 3 artışı aynı sayılardan yeniden hesaplayabilir.
Sayı yoksa uydurulmaz: artış null kalır, not "trend verisi alınamadı" olur.

Elle: python src/ajan1_trend.py --ekle multiTimeline.csv --cekim-tarihi 2026-12-26
"""

from __future__ import annotations

import argparse
import csv
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

TREND_CSV = Path(__file__).resolve().parent.parent / "data" / "trend-gunluk.csv"
ALANLAR = ("cekim_tarihi", "urun_tipi", "arama", "tarih", "ilgi")
SON_GUN, ONCEKI_GUN = 7, 28
VERI_YOK = "trend verisi alınamadı"

# Katalogdaki ürün tipi -> Keşfet'te aranacak kelime (tek aramada en fazla 5 kelime karşılaştırılır)
ARAMALAR: dict[str, str] = {
    "Termal Giyim": "termal içlik", "Ev Ayakkabısı": "ev ayakkabısı", "Bot": "kadın bot",
    "Spor Ayakkabı": "spor ayakkabı", "Terlik": "terlik", "Ayakkabı": "ayakkabı",
    "Külotlu Çorap": "külotlu çorap", "Çorap": "çorap", "Pijama": "pijama takımı", "Gecelik": "gecelik",
    "Korse": "korse", "Eşofman": "eşofman", "Polar": "polar", "Kazak / Hırka": "kazak", "Yelek": "yelek",
    "Sütyen": "sütyen", "Atlet": "atlet", "Külot": "külot",
}


def artis_hesapla(gunluk: dict[date, float]) -> tuple[float, date] | None:
    """(artış yüzdesi, son gün). 35 günün biri bile eksikse ya da önceki ortalama 0 ise None."""
    if not gunluk:
        return None
    son = max(gunluk)
    degerler = [gunluk.get(son - timedelta(days=i)) for i in range(SON_GUN + ONCEKI_GUN)]
    if any(d is None for d in degerler):
        return None
    onceki = sum(degerler[SON_GUN:]) / ONCEKI_GUN
    if onceki <= 0:
        return None
    return round((sum(degerler[:SON_GUN]) / SON_GUN / onceki - 1) * 100, 1), son


def kesfet_csv_coz(metin: str, cekim_tarihi: date) -> list[dict[str, Any]]:
    """Keşfet'ten indirilen CSV'yi günlük satırlara çevirir; çekim günü henüz bitmediği için alınmaz."""
    satirlar = [s for s in csv.reader(metin.lstrip("\ufeff").splitlines()) if len(s) >= 2]
    if not satirlar:
        return []  # grafik boş geldi
    tipler = {arama: tip for tip, arama in ARAMALAR.items()}
    aramalar = [re.sub(r":\s*\(.*\)$", "", s).strip() for s in satirlar[0][1:]]
    taninmayan = [a for a in aramalar if a not in tipler]
    if taninmayan:
        raise ValueError(f"Listede olmayan arama: {', '.join(taninmayan)}")
    sonuc = []
    for gun, *degerler in satirlar[1:]:
        try:
            tarih = date.fromisoformat(gun.strip())
        except ValueError as exc:
            raise ValueError(f"Günlük veri bekleniyordu, '{gun}' geldi; Keşfet'te son 90 günü seçin") from exc
        if tarih >= cekim_tarihi:
            continue
        for arama, deger in zip(aramalar, degerler):
            if not deger.strip():
                continue
            ilgi = 0.5 if deger.strip().startswith("<") else float(deger)  # Google 1'in altını "<1" yazar
            sonuc.append({"cekim_tarihi": cekim_tarihi, "urun_tipi": tipler[arama], "arama": arama,
                          "tarih": tarih, "ilgi": ilgi})
    return sonuc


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
    """Bugün henüz alınmamış aramalar, Keşfet'in sınırına göre 5'erli gruplar halinde."""
    alinan = {k["urun_tipi"] for k in kayitlar if k["cekim_tarihi"] == bugun}
    aramalar = [a for tip, a in ARAMALAR.items() if tip in urun_tipleri and tip not in alinan]
    return [aramalar[i:i + 5] for i in range(0, len(aramalar), 5)]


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
            return {"trend_artis_yuzdesi": sonuc[0], "trend_tarihi": sonuc[1].isoformat(), "trend_notu": notu}
    return {"trend_artis_yuzdesi": None, "trend_tarihi": None, "trend_notu": VERI_YOK}


def main() -> None:
    parser = argparse.ArgumentParser(description="Keşfet CSV'sini günlük trend kaydına ekler (#136)")
    parser.add_argument("--ekle", type=Path, required=True, help="Keşfet'ten indirilen CSV")
    parser.add_argument("--cekim-tarihi", type=date.fromisoformat, required=True, help="İndirme tarihi (YYYY-AA-GG)")
    args = parser.parse_args()
    yeni = kesfet_csv_coz(args.ekle.read_text(encoding="utf-8"), args.cekim_tarihi)
    print(f"{kayitlari_ekle(yeni)} satır eklendi" if yeni else VERI_YOK)
    kayitlar = kayitlari_oku()
    for tip in sorted({k["urun_tipi"] for k in yeni}, key=list(ARAMALAR).index):
        print(f"  {tip}: {trend_bilgisi(tip, kayitlar, args.cekim_tarihi)}")


if __name__ == "__main__":
    main()
