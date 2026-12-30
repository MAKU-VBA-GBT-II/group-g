"""Ajan 2 - ALMA: Ajan 1'den gelen mesajı doğrular, sorun varsa standart red zarfı üretir.

Kurallar docs/mesaj-bicimi.md sözleşmesinden alınmıştır (zorunlu alanlar, 48 saat bayatlık sınırı, red zarfı).
Ürünler Ajan 1'in `katalog_urunleri` listesinden gelir (yerli üretici kataloğu, #135); trend alanları #136'dadır.
"""
from datetime import datetime, timedelta, timezone

ZORUNLU_URUN_ALANLARI = ["uretici", "urun_adi", "urun_tipi", "urun_url"]
BAYATLIK_SAAT = 48
BOS = (None, "")


def zaman_oku(metin):
    """'2026-11-27T10:14:22Z' -> UTC datetime. Biçim bozuksa ValueError."""
    return datetime.strptime(metin, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def zaman_yaz(zaman):
    return zaman.strftime("%Y-%m-%dT%H:%M:%SZ")


def sayi_mi(deger):
    return isinstance(deger, (int, float)) and not isinstance(deger, bool)


def urunleri_al(mesaj):
    """Adayları döndürür: önce `katalog_urunleri`, yoksa (geçiş dönemi için) `veriler`."""
    for anahtar in ("katalog_urunleri", "veriler"):
        liste = mesaj.get(anahtar)
        if isinstance(liste, list) and liste:
            return liste
    return []


def _sorun(kayit_id, alan, hata_turu, mesaj):
    return {"kayit_id": kayit_id, "alan": alan, "hata_turu": hata_turu, "mesaj": mesaj}


def _urun_kontrol(urun, simdi):
    kid = str(urun.get("urun_url") or urun.get("urun_adi") or "?")
    sorunlar = []
    for alan in ZORUNLU_URUN_ALANLARI:
        if urun.get(alan) in BOS:
            sorunlar.append(_sorun(kid, alan, "eksik_alan", f"{alan} alanı boş veya null bırakılamaz."))
    zaman_metni = urun.get("toplama_zamani") or urun.get("uretim_zamani")
    if zaman_metni in BOS:
        sorunlar.append(_sorun(kid, "toplama_zamani", "eksik_alan", "toplama_zamani alanı boş veya null bırakılamaz."))
    if sorunlar:  # eksik varsa diğer kontroller anlamsız olur
        return sorunlar

    fiyat = urun.get("fiyat_tl")
    if fiyat is None:
        if urun.get("fiyat_notu") in BOS:
            sorunlar.append(_sorun(kid, "fiyat_notu", "eksik_alan", "fiyat_tl boşsa fiyat_notu ('fiyat yok') yazılmalı."))
    elif not sayi_mi(fiyat) or fiyat <= 0:
        sorunlar.append(_sorun(kid, "fiyat_tl", "gecersiz_deger", "fiyat_tl sıfırdan büyük bir sayı ya da null olmalı."))

    artis = urun.get("trend_artis_yuzdesi")
    if artis is not None:
        if not sayi_mi(artis):
            sorunlar.append(_sorun(kid, "trend_artis_yuzdesi", "gecersiz_deger", "trend_artis_yuzdesi sayı ya da null olmalı."))
        elif urun.get("trend_tarihi") in BOS:
            sorunlar.append(_sorun(kid, "trend_tarihi", "eksik_alan", "trend_artis_yuzdesi varsa trend_tarihi de yazılmalı."))

    try:
        toplama = zaman_oku(zaman_metni)
    except (ValueError, TypeError):
        sorunlar.append(_sorun(kid, "toplama_zamani", "gecersiz_deger", "toplama_zamani 'YYYY-MM-DDTHH:MM:SSZ' biçiminde olmalı."))
    else:
        if toplama > simdi + timedelta(minutes=5):
            sorunlar.append(_sorun(kid, "toplama_zamani", "gelecek_zaman", "toplama_zamani gelecekte olamaz."))
        elif simdi - toplama > timedelta(hours=BAYATLIK_SAAT):
            sorunlar.append(_sorun(kid, "toplama_zamani", "bayat_veri", f"Veri toplama_zamani {BAYATLIK_SAAT} saatten daha eski olamaz."))
    return sorunlar


def dogrula(mesaj, simdi):
    """Mesajı kontrol eder, sorun listesini döndürür (boş liste = geçerli)."""
    if not isinstance(mesaj, dict):
        return [_sorun("-", "mesaj", "zarf_hatasi", "Mesaj bir JSON nesnesi olmalı.")]
    sorunlar = []
    beklenen = {"durum": "onay", "gonderen_ajan": "ajan1", "hedef_ajan": "ajan2"}
    for alan, deger in beklenen.items():
        if mesaj.get(alan) != deger:
            sorunlar.append(_sorun("-", alan, "zarf_hatasi", f"{alan} '{deger}' olmalı (gelen: {mesaj.get(alan)!r})."))
    urunler = urunleri_al(mesaj)
    if not urunler:
        sorunlar.append(_sorun("-", "katalog_urunleri", "eksik_alan", "katalog_urunleri boş olmayan bir liste olmalı."))
        return sorunlar
    bant = {a: mesaj.get(a) for a in ("aktuel_fiyat_min_tl", "aktuel_fiyat_max_tl")}
    for alan, deger in bant.items():
        if deger is not None and (not sayi_mi(deger) or deger < 0):
            sorunlar.append(_sorun("-", alan, "gecersiz_deger", f"{alan} negatif olmayan bir sayı olmalı."))
    if all(sayi_mi(d) for d in bant.values()) and bant["aktuel_fiyat_min_tl"] > bant["aktuel_fiyat_max_tl"]:
        sorunlar.append(_sorun("-", "aktuel_fiyat_min_tl", "gecersiz_deger", "aktuel_fiyat_min_tl, aktuel_fiyat_max_tl değerinden büyük olamaz."))
    for urun in urunler:
        if not isinstance(urun, dict):
            sorunlar.append(_sorun("-", "katalog_urunleri", "zarf_hatasi", "Her ürün bir JSON nesnesi olmalı."))
        else:
            sorunlar += _urun_kontrol(urun, simdi)
    return sorunlar


def red_zarfi(sorunlar, simdi):
    """docs/mesaj-bicimi.md §4 biçiminde red zarfı (Ajan 2 -> Ajan 1)."""
    turler = {s["hata_turu"] for s in sorunlar}
    parcalar = []
    if "eksik_alan" in turler:
        parcalar.append("zorunlu alanlar eksik")
    if "bayat_veri" in turler:
        parcalar.append("veri güncelliğini yitirmiş")
    if "trend_verisi_alinamadi" in turler:
        parcalar.append("trend verisi alınamadı")
    if turler == {"uygun_urun_yok"} and len(sorunlar) == 1 and "eşiğini geçen" in str(sorunlar[0].get("mesaj", "")):
        return {"durum": "red", "gonderen_ajan": "ajan2", "hedef_ajan": "ajan1", "zaman_damgasi": zaman_yaz(simdi),
                "gerekce": str(sorunlar[0]["mesaj"]), "sorunlu_alanlar": sorunlar}
    if "uygun_urun_yok" in turler:
        parcalar.append("fiyat bandına ve trende uyan ürün kalmadı")
    if turler - {"eksik_alan", "bayat_veri", "trend_verisi_alinamadi", "uygun_urun_yok"}:
        parcalar.append("geçersiz değer ya da zarf/şema hatası var")
    return {"durum": "red", "gonderen_ajan": "ajan2", "hedef_ajan": "ajan1", "zaman_damgasi": zaman_yaz(simdi),
            "gerekce": "Girdide " + " ve ".join(parcalar) + ".", "sorunlu_alanlar": sorunlar}
