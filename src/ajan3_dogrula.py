"""Ajan 3 - ALMA: Ajan 2 JSON zarfını sözleşmeye göre doğrular."""
from datetime import datetime, timedelta, timezone
import math

ZORUNLU_UST = ["durum", "gonderen_ajan", "hedef_ajan", "zaman_damgasi", "oneri_id", "kaynak", "uretim_zamani", "onerilen_kampanyalar"]
ZORUNLU_KAMPANYA = ["kampanya_kodu", "kanal", "kategori", "hedef_bolge", "uretilmis_baslik", "uretilmis_metin", "benzerlik_skoru", "planlanan_harcama_tl", "beklenen_donusum", "simule_cpa_tl", "hedef_cpa_max"]
METIN_UST = ("oneri_id", "kaynak")
METIN_KAMPANYA = ("kampanya_kodu", "kanal", "kategori", "hedef_bolge", "uretilmis_baslik", "uretilmis_metin")
BAYATLIK_SAAT = 48


def zaman_oku(metin):
    if not isinstance(metin, str):
        raise ValueError("Tarih metin biçiminde olmalı.")
    return datetime.strptime(metin, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def zaman_yaz(zaman):
    return zaman.strftime("%Y-%m-%dT%H:%M:%SZ")


def _sorun(kayit_id, alan, hata_turu, mesaj, **ek):
    sonuc = {"kayit_id": kayit_id, "alan": alan, "hata_turu": hata_turu, "mesaj": mesaj}
    sonuc.update(ek)
    return sonuc


def _ondalik_deger(deger):
    if not isinstance(deger, (int, float)) or isinstance(deger, bool):
        return False
    try:
        return math.isfinite(deger)
    except OverflowError:
        return False


def _metin_dolu(deger):
    return isinstance(deger, str) and bool(deger.strip())


def dogrula(mesaj, simdi=None):
    simdi = simdi or datetime.now(timezone.utc).replace(microsecond=0)
    if not isinstance(mesaj, dict):
        return [_sorun("-", "mesaj", "zarf_hatasi", "Mesaj bir JSON nesnesi olmalı.")]

    sorunlar = []
    beklenen = {"durum": "onay", "gonderen_ajan": "ajan2", "hedef_ajan": "ajan3"}
    for alan, deger in beklenen.items():
        if mesaj.get(alan) != deger:
            sorunlar.append(_sorun("-", alan, "zarf_hatasi", f"{alan} '{deger}' olmalı (gelen: {mesaj.get(alan)!r})."))
    for alan in ZORUNLU_UST:
        if mesaj.get(alan) in (None, ""):
            sorunlar.append(_sorun("-", alan, "eksik_alan", f"{alan} alanı boş veya null bırakılamaz."))
        elif alan in METIN_UST and not _metin_dolu(mesaj[alan]):
            sorunlar.append(_sorun("-", alan, "gecersiz_deger", f"{alan} boş olmayan bir metin olmalı."))

    if sorunlar:
        return sorunlar

    for alan in ("uretim_zamani", "zaman_damgasi"):
        try:
            tarih = zaman_oku(mesaj[alan])
        except (ValueError, TypeError):
            sorunlar.append(_sorun("-", alan, "gecersiz_deger", f"{alan} 'YYYY-MM-DDTHH:MM:SSZ' biçiminde olmalı."))
            continue
        if tarih > simdi + timedelta(minutes=5):
            sorunlar.append(_sorun("-", alan, "gelecek_zaman", f"{alan} gelecekte olamaz."))
        elif simdi - tarih > timedelta(hours=BAYATLIK_SAAT):
            sorunlar.append(_sorun("-", alan, "bayat_veri", f"{alan} {BAYATLIK_SAAT} saatten eski olamaz."))

    kampanyalar = mesaj.get("onerilen_kampanyalar")
    if not isinstance(kampanyalar, list) or not kampanyalar:
        sorunlar.append(_sorun("-", "onerilen_kampanyalar", "eksik_alan", "onerilen_kampanyalar boş olmayan bir liste olmalı."))
        return sorunlar

    kodlar = set()
    for kampanya in kampanyalar:
        kid = kampanya.get("kampanya_kodu") or "?" if isinstance(kampanya, dict) else "?"
        if not isinstance(kampanya, dict):
            sorunlar.append(_sorun(kid, "kampanya", "zarf_hatasi", "Kampanya kaydı bir JSON nesnesi olmalı."))
            continue
        for alan in ZORUNLU_KAMPANYA:
            if kampanya.get(alan) in (None, ""):
                sorunlar.append(_sorun(kid, alan, "eksik_alan", f"{alan} alanı boş veya null bırakılamaz."))
            elif alan in METIN_KAMPANYA and not _metin_dolu(kampanya[alan]):
                sorunlar.append(_sorun(kid, alan, "gecersiz_deger", f"{alan} boş olmayan bir metin olmalı."))
        kod = kampanya.get("kampanya_kodu")
        if isinstance(kod, str) and kod:
            if kod in kodlar:
                sorunlar.append(_sorun(kid, "kampanya_kodu", "yinelenen_kayit", "kampanya_kodu benzersiz olmalı."))
            kodlar.add(kod)

        benzerlik = kampanya.get("benzerlik_skoru")
        if not _ondalik_deger(benzerlik) or not 0 <= benzerlik <= 1:
            sorunlar.append(_sorun(kid, "benzerlik_skoru", "gecersiz_deger", "benzerlik_skoru 0.00 ile 1.00 arasında olmalı."))
        donusum = kampanya.get("beklenen_donusum")
        if isinstance(donusum, bool) or not isinstance(donusum, int) or donusum <= 0:
            sorunlar.append(_sorun(kid, "beklenen_donusum", "gecersiz_deger", "beklenen_donusum sıfırdan büyük bir tam sayı olmalı."))
        for alan in ("planlanan_harcama_tl", "simule_cpa_tl", "hedef_cpa_max"):
            deger = kampanya.get(alan)
            if not _ondalik_deger(deger) or deger <= 0:
                sorunlar.append(_sorun(kid, alan, "gecersiz_deger", f"{alan} sıfırdan büyük bir sayı olmalı."))

        harcama = kampanya.get("planlanan_harcama_tl")
        if _ondalik_deger(harcama) and isinstance(donusum, int) and donusum > 0:
            hesaplanan = round(harcama / donusum, 2)
            belirtilen = kampanya.get("simule_cpa_tl")
            if _ondalik_deger(belirtilen) and abs(belirtilen - hesaplanan) > 0.011:
                sorunlar.append(_sorun(kid, "simule_cpa_tl", "hesaplama_hatasi", f"Hesaplanan CPA {hesaplanan:.2f} TL, belirtilen değer {belirtilen:.2f} TL olmalı."))
    return sorunlar


def red_zarfi(sorunlar, simdi=None):
    simdi = simdi or datetime.now(timezone.utc).replace(microsecond=0)
    turler = {s["hata_turu"] for s in sorunlar}
    parcalar = []
    if "eksik_alan" in turler:
        parcalar.append("zorunlu alanlar eksik")
    if "bayat_veri" in turler:
        parcalar.append("veri güncelliğini yitirmiş")
    if turler - {"eksik_alan", "bayat_veri"}:
        parcalar.append("geçersiz değer veya kural ihlali var")
    return {"durum": "red", "gonderen_ajan": "ajan3", "hedef_ajan": "ajan2", "zaman_damgasi": zaman_yaz(simdi), "gerekce": "Ajan 2 çıktısında " + " ve ".join(parcalar) + ".", "sorunlu_alanlar": sorunlar}
