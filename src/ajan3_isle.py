"""Ajan 3 - İŞLEME: CPA eşiği, segment uyumu ve ham veri denetimini uygular; nihai rapor nesnesini üretir."""
from datetime import datetime, timezone

import ajan3_bagimsiz as bagimsiz

CPA_GEREKCESI = "Kampanya simülasyonu kabul edilebilir maliyet eşiğini (CPA Tavanı) aşıyor."
GEREKCE_PARCALARI = {
    "esik_asimi": "CPA tavanını aşıyor",
    bagimsiz.SEGMENT: "perakendeci–marka–fiyat segmentiyle uyumsuz",
    bagimsiz.HAM_VERI: "ham veriden bağımsız yeniden hesaplamayla uyuşmuyor",
    "eksik_alan": "zorunlu perakende alanları eksik",
    "gecersiz_deger": "geçersiz değer içeriyor",
}


def _ondalik(v):
    return round(float(v) + 0.0, 2)


def cpa_denetle(mesaj):
    sorunlar = []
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
    return sorunlar


def gerekce_yaz(sorunlar):
    turler = []
    for s in sorunlar:
        if s["hata_turu"] not in turler:
            turler.append(s["hata_turu"])
    if turler == ["esik_asimi"]:
        return CPA_GEREKCESI  # docs/mesaj-bicimi.md §4.3 ile birebir aynı metin
    parcalar = [GEREKCE_PARCALARI.get(t, t) for t in turler]
    return "Kampanya önerileri " + ", ".join(parcalar) + "."


def denetle(mesaj, simdi=None, ajan1=None, sirket=None):
    """Ajan 2 zarfını denetler.

    ajan1: Ajan 1 zarfı (dict) verilirse benzerlik, kategori/bölge ve marka-ürün kaynak eşleşmesi
    ham veriden yeniden hesaplanır. sirket: şirket CSV satırları verilirse beklenen_donusum kanalın
    geçmiş CPA'sından yeniden hesaplanır. İkisi de verilmezse yalnızca CPA ve segment denetlenir.
    """
    simdi = simdi or datetime.now(timezone.utc).replace(microsecond=0)
    sorunlar = cpa_denetle(mesaj)
    sorunlar += bagimsiz.segment_denetle(mesaj, ajan1)
    ham_veri_calisti = ajan1 is not None or sirket is not None
    if ham_veri_calisti:
        sorunlar += bagimsiz.ham_veri_denetle(mesaj, ajan1, sirket)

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
            "denetimler": {
                "cpa_tavani": "gecti",
                "segment_uyumu": "gecti",
                "ham_veri_sirket_csv": "gecti" if sirket is not None else "calistirilmadi",
                "ham_veri_ajan1": "gecti" if ajan1 is not None else "calistirilmadi",
            },
        },
    }
