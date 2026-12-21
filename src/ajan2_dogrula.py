"""Ajan 2 - ALMA: Ajan 1'den gelen mesajı doğrular, sorun varsa standart red zarfı üretir.

Kurallar docs/mesaj-bicimi.md sözleşmesinden alınmıştır (zorunlu alanlar, 48 saat bayatlık sınırı, red zarfı).
"""
from datetime import datetime, timedelta, timezone

ZORUNLU_ALANLAR = ["reklam_id", "kaynak", "uretim_zamani", "kategori", "hedef_bolge", "reklam_baslik",
                   "reklam_metni", "reklam_formati", "trend_kelime", "trend_puani", "tahmini_rakip_cpa_tl"]
GECERLI_KAYNAKLAR = {"Meta Ad Library", "Google Trends", "Marka Sitesi"}  # Marka Sitesi: #118 perakende modu
GECERLI_FORMATLAR = {"Metin", "Gorsel", "Video"}
BAYATLIK_SAAT = 48
BOS = (None, "")

PERAKENDE_ALANLARI = ["hedef_perakendeci", "yerli_marka", "urun_tipi", "aktuel_fiyat_bandi_tl", "trend_gerekcesi"]

def zaman_oku(metin):
    """'2026-11-27T10:14:22Z' -> UTC datetime. Biçim bozuksa ValueError."""
    return datetime.strptime(metin, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def zaman_yaz(zaman):
    return zaman.strftime("%Y-%m-%dT%H:%M:%SZ")


def _sorun(kayit_id, alan, hata_turu, mesaj):
    return {"kayit_id": kayit_id, "alan": alan, "hata_turu": hata_turu, "mesaj": mesaj}


def _kayit_kontrol(kayit, simdi, bilinen_kategoriler, bilinen_bolgeler):
    kid = kayit.get("reklam_id") or "?"
    sorunlar = []
    for alan in ZORUNLU_ALANLAR:
        if kayit.get(alan) in BOS:
            sorunlar.append(_sorun(kid, alan, "eksik_alan", f"{alan} alanı boş veya null bırakılamaz."))
    if any(kayit.get(a) not in BOS for a in PERAKENDE_ALANLARI):  # perakende kaydıysa (#118) tüm perakende alanları dolu olmalı
        for alan in PERAKENDE_ALANLARI:
            if kayit.get(alan) in BOS:
                sorunlar.append(_sorun(kid, alan, "eksik_alan", f"{alan} alanı perakende kaydında boş veya null bırakılamaz."))
    if sorunlar:  # eksik varsa diğer kontroller anlamsız olur
        return sorunlar
    if kayit["kaynak"] not in GECERLI_KAYNAKLAR:
        sorunlar.append(_sorun(kid, "kaynak", "gecersiz_deger", f"kaynak şunlardan biri olmalı: {sorted(GECERLI_KAYNAKLAR)}."))
    if kayit["reklam_formati"] not in GECERLI_FORMATLAR:
        sorunlar.append(_sorun(kid, "reklam_formati", "gecersiz_deger", f"reklam_formati şunlardan biri olmalı: {sorted(GECERLI_FORMATLAR)}."))
    puan = kayit["trend_puani"]
    if isinstance(puan, bool) or not isinstance(puan, int) or not 0 <= puan <= 100:
        sorunlar.append(_sorun(kid, "trend_puani", "gecersiz_deger", "trend_puani 0 ile 100 arasında bir tam sayı olmalı."))
    cpa = kayit["tahmini_rakip_cpa_tl"]
    if isinstance(cpa, bool) or not isinstance(cpa, (int, float)) or cpa <= 0:
        sorunlar.append(_sorun(kid, "tahmini_rakip_cpa_tl", "gecersiz_deger", "tahmini_rakip_cpa_tl sıfırdan büyük bir sayı olmalı."))
    try:
        uretim = zaman_oku(kayit["uretim_zamani"])
    except (ValueError, TypeError):
        sorunlar.append(_sorun(kid, "uretim_zamani", "gecersiz_deger", "uretim_zamani 'YYYY-MM-DDTHH:MM:SSZ' biçiminde olmalı."))
    else:
        if uretim > simdi + timedelta(minutes=5):
            sorunlar.append(_sorun(kid, "uretim_zamani", "gelecek_zaman", "uretim_zamani gelecekte olamaz."))
        elif simdi - uretim > timedelta(hours=BAYATLIK_SAAT):
            sorunlar.append(_sorun(kid, "uretim_zamani", "bayat_veri", f"Veri uretim_zamani {BAYATLIK_SAAT} saatten daha eski olamaz."))
    if kayit["kategori"] not in bilinen_kategoriler:
        sorunlar.append(_sorun(kid, "kategori", "bilinmeyen_kategori", f"'{kayit['kategori']}' şirket verisinde yok; birleştirme yapılamaz."))
    if kayit["hedef_bolge"] not in bilinen_bolgeler:
        sorunlar.append(_sorun(kid, "hedef_bolge", "bilinmeyen_bolge", f"'{kayit['hedef_bolge']}' şirket verisinde yok; birleştirme yapılamaz."))
    return sorunlar


def dogrula(mesaj, simdi, bilinen_kategoriler, bilinen_bolgeler):
    """Mesajı kontrol eder, sorun listesini döndürür (boş liste = geçerli)."""
    if not isinstance(mesaj, dict):
        return [_sorun("-", "mesaj", "zarf_hatasi", "Mesaj bir JSON nesnesi olmalı.")]
    sorunlar = []
    beklenen = {"durum": "onay", "gonderen_ajan": "ajan1", "hedef_ajan": "ajan2"}
    for alan, deger in beklenen.items():
        if mesaj.get(alan) != deger:
            sorunlar.append(_sorun("-", alan, "zarf_hatasi", f"{alan} '{deger}' olmalı (gelen: {mesaj.get(alan)!r})."))
    veriler = mesaj.get("veriler")
    if not isinstance(veriler, list) or not veriler:
        sorunlar.append(_sorun("-", "veriler", "eksik_alan", "veriler boş olmayan bir liste olmalı."))
        return sorunlar
    if mesaj.get("toplam_kayit") != len(veriler):
        sorunlar.append(_sorun("-", "toplam_kayit", "kayit_sayisi_uyusmuyor",
                               f"toplam_kayit ({mesaj.get('toplam_kayit')}) gelen kayıt sayısıyla ({len(veriler)}) uyuşmuyor."))
    for kayit in veriler:
        sorunlar += _kayit_kontrol(kayit, simdi, bilinen_kategoriler, bilinen_bolgeler)
    kategoriler = {k.get("kategori") for k in veriler}
    if len(kategoriler) > 1:
        sorunlar.append(_sorun("-", "kategori", "karisik_kategori", f"Mesajdaki kayıtlar tek kategoride olmalı, gelen: {sorted(map(str, kategoriler))}."))
    return sorunlar


def red_zarfi(sorunlar, simdi):
    """docs/mesaj-bicimi.md §4 biçiminde red zarfı (Ajan 2 -> Ajan 1)."""
    turler = {s["hata_turu"] for s in sorunlar}
    parcalar = []
    if "eksik_alan" in turler:
        parcalar.append("zorunlu alanlar eksik")
    if "bayat_veri" in turler:
        parcalar.append("veri güncelliğini yitirmiş")
    if turler - {"eksik_alan", "bayat_veri"}:
        parcalar.append("geçersiz değer ya da zarf/şema hatası var")
    return {"durum": "red", "gonderen_ajan": "ajan2", "hedef_ajan": "ajan1", "zaman_damgasi": zaman_yaz(simdi),
            "gerekce": "Girdide " + " ve ".join(parcalar) + ".", "sorunlu_alanlar": sorunlar}
