"""Ajan 3 - İŞLEME: CPA eşiklerini denetler ve nihai rapor nesnesini üretir."""
from datetime import datetime, timezone


def _ondalik(v):
    return round(float(v) + 0.0, 2)


def denetle(mesaj, simdi=None):
    simdi = simdi or datetime.now(timezone.utc).replace(microsecond=0)
    sorunlar = []
    kabul_edilen = []
    for kampanya in mesaj["onerilen_kampanyalar"]:
        cpa = kampanya["simule_cpa_tl"]
        tavan = kampanya["hedef_cpa_max"]
        if cpa > tavan:
            sorunlar.append({
                "kampanya_kodu": kampanya["kampanya_kodu"], "alan": "simule_cpa_tl",
                "hata_turu": "esik_asimi", "mevcut_deger": _ondalik(cpa),
                "beklenen_ust_sinir": _ondalik(tavan),
                "mesaj": f"Hesaplanan simule_cpa_tl ({cpa:.2f} TL) hedef tavan eşik olan {tavan:.2f} TL değerini aşıyor.",
            })
        else:
            kabul_edilen.append(kampanya)

    if sorunlar:
        return {"durum": "red", "gonderen_ajan": "ajan3", "hedef_ajan": "ajan2",
                "zaman_damgasi": simdi.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "gerekce": "Kampanya simülasyonu kabul edilebilir maliyet eşiğini (CPA Tavanı) aşıyor.",
                "sorunlu_alanlar": sorunlar}

    return {
        "durum": "onay", "gonderen_ajan": "ajan3", "hedef_ajan": "kullanici",
        "zaman_damgasi": simdi.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "oneri_id": mesaj["oneri_id"], "kaynak": mesaj["kaynak"],
        "nihai_rapor": {
            "toplam_kampanya": len(kabul_edilen),
            "onaylanan_kampanyalar": kabul_edilen,
            "reddedilen_kampanyalar": [],
        },
    }
