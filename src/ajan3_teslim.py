"""Ajan 3 - TESLİM: Onay/red JSON zarfını sözleşme biçiminde yazar."""
import json
import re
from pathlib import Path

ONDALIK_ALANLAR = {
    "benzerlik_skoru", "planlanan_harcama_tl", "simule_cpa_tl",
    "hedef_cpa_max", "mevcut_deger", "beklenen_ust_sinir", "yeniden_hesaplanan",
}


def hazirla(nesne):
    if isinstance(nesne, dict):
        sonuc = {}
        for anahtar, deger in nesne.items():
            if anahtar in ONDALIK_ALANLAR and isinstance(deger, (int, float)):
                sonuc[anahtar] = f"@@{float(deger):.2f}@"
            else:
                sonuc[anahtar] = hazirla(deger)
        return sonuc
    if isinstance(nesne, list):
        return [hazirla(deger) for deger in nesne]
    return nesne


def json_yaz(nesne, yol):
    yol = Path(yol)
    yol.parent.mkdir(parents=True, exist_ok=True)
    metin = json.dumps(hazirla(nesne), ensure_ascii=False, indent=2)
    metin = re.sub(r'"@@(-?\d+\.\d{2})@"', r'\1', metin)
    with open(yol, "w", encoding="utf-8", newline="\n") as dosya:
        dosya.write(metin + "\n")
