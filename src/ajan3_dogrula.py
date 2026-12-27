"""Ajan 3 - ALMA: Ajan 2 JSON zarfının yapısını ve güncelliğini doğrular. Ürün alanlarını ajan3_bagimsiz denetler."""
from datetime import datetime, timedelta, timezone

ZORUNLU_UST = ["durum", "gonderen_ajan", "hedef_ajan", "zaman_damgasi", "oneri_id", "kaynak", "uretim_zamani", "onerilen_kampanyalar"]
METIN_UST = ("oneri_id", "kaynak")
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
        if not _metin_dolu(kampanya.get("kampanya_kodu")):
            sorunlar.append(_sorun(kid, "kampanya_kodu", "eksik_alan", "kampanya_kodu boş olmayan bir metin olmalı."))
        kod = kampanya.get("kampanya_kodu")
        if isinstance(kod, str) and kod:
            if kod in kodlar:
                sorunlar.append(_sorun(kid, "kampanya_kodu", "yinelenen_kayit", "kampanya_kodu benzersiz olmalı."))
            kodlar.add(kod)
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
