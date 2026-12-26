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


def denetle(mesaj, simdi=None, ajan1=None, trend=None):
    """Ajan 2 zarfını denetler.

    ajan1: Ajan 1 zarfı verilirse ürün, üretici ve fiyat ham kayıtlarla karşılaştırılır.
    trend: günlük trend satırları; verilmezse data/trend-gunluk.csv okunur.
    """
    simdi = simdi or datetime.now(timezone.utc).replace(microsecond=0)
    sorunlar = bagimsiz.segment_denetle(mesaj, ajan1)
    if ajan1 is not None:
        sorunlar += bagimsiz.katalog_denetle(mesaj, ajan1)
    sorunlar += bagimsiz.trend_denetle(mesaj, trend)

    if sorunlar:
        return {"durum": "red", "gonderen_ajan": "ajan3", "hedef_ajan": "ajan2",
                "zaman_damgasi": simdi.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "gerekce": gerekce_yaz(sorunlar),
                "sorunlu_alanlar": sorunlar}

    kabul_edilen = list(mesaj["onerilen_kampanyalar"])
    return {
        "durum": "onay", "gonderen_ajan": "ajan3", "hedef_ajan": "kullanici",
        "zaman_damgasi": simdi.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "oneri_id": mesaj["oneri_id"], "kaynak": mesaj["kaynak"],
        "nihai_rapor": {
            "toplam_kampanya": len(kabul_edilen),
            "onaylanan_kampanyalar": kabul_edilen,
            "reddedilen_kampanyalar": [],
            "mevsimsel_urun_kodlari": [
                k["kampanya_kodu"] for k in kabul_edilen if k.get("trend_kanit") == bagimsiz.MEVSIMSEL
            ],
            "denetimler": {
                "segment_uyumu": "gecti",
                "katalog_eslesmesi": "gecti" if ajan1 is not None else "calistirilmadi",
                "trend_kaniti": "gecti" if bagimsiz.katalog_modu(mesaj) else "calistirilmadi",
            },
        },
    }
