"""Ajan 3 - İŞLEME: segment, katalog ve trend denetimlerini uygular; nihai rapor nesnesini üretir."""
from datetime import datetime, timezone

import ajan3_bagimsiz as bagimsiz

GEREKCE_PARCALARI = {
    bagimsiz.SEGMENT: "ürün, üretici veya fiyat bandı kurallarına uymuyor",
    bagimsiz.HAM_VERI: "ham veriyle uyuşmuyor",
    bagimsiz.TREND: "trend kanıtı taşımıyor",
    "eksik_alan": "zorunlu alanları eksik",
    "gecersiz_deger": "geçersiz değer içeriyor",
    "yinelenen_kayit": "aynı ürünü tekrarlıyor",
}


def gerekce_yaz(sorunlar):
    turler = list(dict.fromkeys(s["hata_turu"] for s in sorunlar))
    return "Ürün önerileri: " + ", ".join(GEREKCE_PARCALARI.get(t, t) for t in turler) + "."


def denetle(mesaj, simdi=None, ajan1=None, trend=None, min_artis=None):
    """Ajan 2 zarfını denetler.

    ajan1: Ajan 1 zarfı verilirse ürün, üretici ve fiyat ham kayıtlarla karşılaştırılır.
    trend: günlük trend satırları; verilmezse data/trend-gunluk.csv okunur.
    min_artis: en az trend artışı (%); verilmezse ayar dosyasından (trend_min_artis_yuzdesi) okunur.
    """
    simdi = simdi or datetime.now(timezone.utc).replace(microsecond=0)
    esik = bagimsiz.varsayilan_min_artis() if min_artis is None else float(min_artis)
    sorunlar = bagimsiz.segment_denetle(mesaj, ajan1)
    if ajan1 is not None:
        sorunlar += bagimsiz.katalog_denetle(mesaj, ajan1)
    sorunlar += bagimsiz.trend_denetle(mesaj, trend, min_artis=esik)

    if sorunlar:
        return {"durum": "red", "gonderen_ajan": "ajan3", "hedef_ajan": "ajan2",
                "zaman_damgasi": simdi.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "gerekce": gerekce_yaz(sorunlar),
                "sorunlu_alanlar": sorunlar}

    kabul_edilen = list(mesaj["onerilen_urunler"])
    rapor = {
        "toplam_urun": len(kabul_edilen),
        "onaylanan_urunler": kabul_edilen,
        "mevsimsel_urunler": [u["urun_url"] for u in kabul_edilen if u.get("trend_kanit") == bagimsiz.MEVSIMSEL],
        "denetimler": {
            "segment_uyumu": "gecti",
            "katalog_eslesmesi": "gecti" if ajan1 is not None else "calistirilmadi",
            "trend_kaniti": "gecti",
        },
    }
    ajan1_kayitlar = []
    if isinstance(ajan1, dict):
        ajan1_kayitlar = list(ajan1.get("katalog_urunleri") or []) + list(ajan1.get("veriler") or [])
    trend_kaynagi = mesaj.get("trend_kaynagi") or next(
        (k.get("trend_kaynagi") for k in ajan1_kayitlar if isinstance(k, dict) and k.get("trend_kaynagi")),
        None,
    )
    trend_cekim = mesaj.get("trend_cekim_tarihi") or next(
        (k.get("trend_cekim_tarihi") for k in ajan1_kayitlar if isinstance(k, dict) and k.get("trend_cekim_tarihi")),
        None,
    )
    if trend_kaynagi:
        rapor["trend_kaynagi"] = trend_kaynagi
    if trend_cekim:
        rapor["trend_cekim_tarihi"] = trend_cekim
    rapor["trend_min_artis_yuzdesi"] = esik
    return {
        "durum": "onay", "gonderen_ajan": "ajan3", "hedef_ajan": "kullanici",
        "zaman_damgasi": simdi.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "oneri_id": mesaj["oneri_id"], "kaynak": mesaj["kaynak"],
        "nihai_rapor": rapor,
    }
